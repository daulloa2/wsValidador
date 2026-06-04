"""
Implementacion del patron Circuit Breaker para servicios criticos y componentes ML.

Este modulo proporciona clases y utilidades para proteger operaciones mediante el patron Circuit Breaker.
"""

import time
import logging
import asyncio
from typing import Dict, Any, Optional, Callable, Union, List
from enum import Enum
from datetime import datetime, timedelta
from dataclasses import dataclass
from contextlib import asynccontextmanager
from collections import OrderedDict


class CircuitBreakerState(Enum):
    """
    Estados del Circuit Breaker.
    """
    CLOSED = "closed"      # Operación normal
    OPEN = "open"          # Fallando, bloqueando solicitudes
    HALF_OPEN = "half_open"  # Probando si el servicio se recuperó


@dataclass
class CircuitBreakerConfig:
    """
    Configuracion del Circuit Breaker.
    """
    failure_threshold: int = 5          # Fallos antes de abrir circuito
    recovery_timeout: float = 30.0      # Segundos antes de pasar a HALF_OPEN
    success_threshold: int = 3          # Éxitos en HALF_OPEN para cerrar
    timeout: float = 10.0               # Timeout por operación
    expected_exception: type = Exception # Tipo de excepción que cuenta como fallo


class CircuitBreakerOpenException(Exception):
    """
    Excepcion lanzada cuando el circuit breaker esta abierto.
    """

    def __init__(self, service_name: str, last_failure: str):
        """
        Inicializa la excepcion con detalles del servicio y ultimo fallo.

        Args:
            service_name (str): Nombre del servicio afectado.
            last_failure (str): Descripcion del ultimo fallo.
        """
        self.service_name = service_name
        self.last_failure = last_failure
        super().__init__(
            f"Circuit breaker OPEN for {service_name}. "
            f"Last failure: {last_failure}"
        )


class CircuitBreaker:
    """
    Circuit Breaker robusto para servicios criticos.

    Soporta estados CLOSED/OPEN/HALF_OPEN, timeouts configurables, metricas de fallos/exitos, recuperacion automatica y es seguro para operaciones concurrentes.
    """

    def __init__(
        self, 
        name: str,
        config: Optional[CircuitBreakerConfig] = None
    ):
        """
        Inicializa el Circuit Breaker.

        Args:
            name (str): Nombre del servicio o componente.
            config (CircuitBreakerConfig, opcional): Configuracion personalizada.
        """
        self.name = name
        self.config = config or CircuitBreakerConfig()
        
        # Estado del circuit breaker
        self.state = CircuitBreakerState.CLOSED
        self.failure_count = 0
        self.success_count = 0
        self.last_failure_time: Optional[float] = None
        self.last_failure_exception: Optional[str] = None
        
        # Lock para thread safety
        self._lock = asyncio.Lock()
        
        # MEMORY LEAK FIX: Usar OrderedDict con límite de tamaño
        # para _call_history y _failure_counts
        self._call_history: OrderedDict[str, List[float]] = OrderedDict()
        self._failure_counts: OrderedDict[str, int] = OrderedDict()
        self._max_history_size = 1000  # Límite de entradas
        
        # Logging
        self._logger = logging.getLogger(f"{__name__}.{name}")
        
        self._logger.info(
            f"Circuit Breaker '{name}' inicializado",
            extra={
                "service_name": name,
                "failure_threshold": self.config.failure_threshold,
                "recovery_timeout": self.config.recovery_timeout,
                "timeout": self.config.timeout
            }
        )
    
    def _add_to_bounded_dict(self, d: OrderedDict, key: str, value: Any) -> None:
        """
        Agrega entrada a diccionario con limite de tamano.

        Args:
            d (OrderedDict): Diccionario con limite de tamano.
            key (str): Clave de la entrada.
            value (Any): Valor de la entrada.
        """
        if key not in d and len(d) >= self._max_history_size:
            d.popitem(last=False)  # Remover entrada más vieja
        d[key] = value
        d.move_to_end(key)  # Mover al final (más reciente)
    
    async def call(self, func: Callable, *args, **kwargs) -> Any:
        """
        Ejecuta una funcion con proteccion de Circuit Breaker.

        Args:
            func (Callable): Funcion a ejecutar (sync o async).
            *args: Argumentos posicionales para la funcion.
            **kwargs: Argumentos nombrados para la funcion.

        Returns:
            Any: Resultado de la funcion.

        Raises:
            CircuitBreakerOpenException: Si el circuito esta abierto.
            asyncio.TimeoutError: Si la operacion excede el timeout.
            Exception: Excepcion original de la funcion.
        """
        async with self._lock:
            # Verificar estado del circuit breaker
            self._update_state()  # Ya no es async
            
            if self.state == CircuitBreakerState.OPEN:
                raise CircuitBreakerOpenException(
                    self.name, 
                    self.last_failure_exception or "Unknown error"
                )
        
        # Ejecutar función con timeout
        try:
            if asyncio.iscoroutinefunction(func):
                result = await asyncio.wait_for(
                    func(*args, **kwargs), 
                    timeout=self.config.timeout
                )
            else:
                # Para funciones síncronas, ejecutar en thread pool
                result = await asyncio.wait_for(
                    asyncio.get_event_loop().run_in_executor(
                        None, func, *args, **kwargs
                    ),
                    timeout=self.config.timeout
                )
            
            # Registrar éxito
            await self._on_success()
            return result
            
        except Exception as e:
            # Verificar si es una excepción que cuenta como fallo
            if isinstance(e, self.config.expected_exception) or isinstance(e, asyncio.TimeoutError):
                await self._on_failure(e)
            raise
    
    @asynccontextmanager
    async def protect(self):
        """
        Context manager para proteger bloques de codigo.

        Ejemplo:
            async with circuit_breaker.protect():
                result = await some_operation()
        """
        async with self._lock:
            self._update_state()  # No es async
            
            if self.state == CircuitBreakerState.OPEN:
                raise CircuitBreakerOpenException(
                    self.name,
                    self.last_failure_exception or "Unknown error"
                )
        
        try:
            yield
            await self._on_success()
        except Exception as e:
            if isinstance(e, self.config.expected_exception) or isinstance(e, asyncio.TimeoutError):
                await self._on_failure(e)
            raise
    
    def _update_state(self):
        """
        Actualiza el estado del circuit breaker basado en el tiempo.
        """
        if self.state == CircuitBreakerState.OPEN and self.last_failure_time and (
            time.time() - self.last_failure_time > self.config.recovery_timeout
        ):
            self.state = CircuitBreakerState.HALF_OPEN
            self.success_count = 0
            
            self._logger.info(
                f"Circuit Breaker '{self.name}' transitioning to HALF_OPEN",
                extra={
                    "service_name": self.name,
                    "state": self.state.value,
                    "recovery_attempt": True
                }
            )
    
    async def _on_success(self):
        """
        Maneja un exito de operacion.
        """
        async with self._lock:
            if self.state == CircuitBreakerState.HALF_OPEN:
                self.success_count += 1
                
                if self.success_count >= self.config.success_threshold:
                    self.state = CircuitBreakerState.CLOSED
                    self.failure_count = 0
                    self.success_count = 0
                    
                    self._logger.info(
                        f"Circuit Breaker '{self.name}' RECOVERED - state: CLOSED",
                        extra={
                            "service_name": self.name,
                            "state": self.state.value,
                            "recovery_successful": True
                        }
                    )
            
            elif self.state == CircuitBreakerState.CLOSED:
                # Reset failure count on success in normal operation
                self.failure_count = max(0, self.failure_count - 1)
    
    async def _on_failure(self, exception: Exception):
        """
        Maneja un fallo de operacion.

        Args:
            exception (Exception): Excepcion que causo el fallo.
        """
        async with self._lock:
            self.failure_count += 1
            self.last_failure_time = time.time()
            self.last_failure_exception = str(exception)
            
            if self.state == CircuitBreakerState.HALF_OPEN:
                # En HALF_OPEN, cualquier fallo vuelve a OPEN
                self.state = CircuitBreakerState.OPEN
                self.success_count = 0
                
                self._logger.warning(
                    f"Circuit Breaker '{self.name}' failed during recovery - back to OPEN",
                    extra={
                        "service_name": self.name,
                        "state": self.state.value,
                        "failure_count": self.failure_count,
                        "exception": str(exception)
                    }
                )
            
            elif (self.state == CircuitBreakerState.CLOSED and 
                  self.failure_count >= self.config.failure_threshold):
                # Abrir circuit breaker
                self.state = CircuitBreakerState.OPEN
                
                self._logger.error(
                    f"Circuit Breaker '{self.name}' OPENED due to failures",
                    extra={
                        "service_name": self.name,
                        "state": self.state.value,
                        "failure_count": self.failure_count,
                        "failure_threshold": self.config.failure_threshold,
                        "last_exception": str(exception)
                    }
                )
    
    def get_state(self) -> Dict[str, Any]:
        """
        Obtiene el estado actual del Circuit Breaker.

        Returns:
            Dict[str, Any]: Informacion detallada del estado actual.
        """
        return {
            "service_name": self.name,
            "state": self.state.value,
            "failure_count": self.failure_count,
            "success_count": self.success_count,
            "last_failure_time": self.last_failure_time,
            "last_failure_exception": self.last_failure_exception,
            "config": {
                "failure_threshold": self.config.failure_threshold,
                "recovery_timeout": self.config.recovery_timeout,
                "success_threshold": self.config.success_threshold,
                "timeout": self.config.timeout
            }
        }
    
    async def reset(self):
        """
        Reinicia el Circuit Breaker al estado CLOSED.
        """
        async with self._lock:
            self.state = CircuitBreakerState.CLOSED
            self.failure_count = 0
            self.success_count = 0
            self.last_failure_time = None
            self.last_failure_exception = None
            
            self._logger.info(
                f"Circuit Breaker '{self.name}' manually reset to CLOSED",
                extra={
                    "service_name": self.name,
                    "state": self.state.value,
                    "manual_reset": True
                }
            )


class MLCircuitBreakers:
    """
    Gestiona Circuit Breakers especificos para componentes ML.
    """

    def __init__(self):
        """
        Inicializa circuit breakers para componentes ML.
        """
        
        # Circuit Breaker para detector YOLO
        self.yolo_detector = CircuitBreaker(
            "yolo_detector",
            CircuitBreakerConfig(
                failure_threshold=3,        # ML models fail faster
                recovery_timeout=60.0,      # Longer recovery for model loading
                success_threshold=2,        # Quick recovery verification
                timeout=30.0,              # Generous timeout for inference
                expected_exception=Exception
            )
        )
        
        # Circuit Breaker para procesador de documentos
        self.document_processor = CircuitBreaker(
            "document_processor", 
            CircuitBreakerConfig(
                failure_threshold=5,
                recovery_timeout=30.0,
                success_threshold=3,
                timeout=15.0,
                expected_exception=Exception
            )
        )
        
        # Circuit Breaker para Redis Cache
        self.redis_cache = CircuitBreaker(
            "redis_cache",
            CircuitBreakerConfig(
                failure_threshold=10,       # Cache can tolerate more failures
                recovery_timeout=15.0,      # Quick recovery for cache
                success_threshold=2,
                timeout=5.0,               # Short timeout for cache ops
                expected_exception=Exception
            )
        )
        
        # Registry de todos los circuit breakers
        self.breakers = {
            "yolo_detector": self.yolo_detector,
            "document_processor": self.document_processor,
            "redis_cache": self.redis_cache
        }
        
        self._logger = logging.getLogger(__name__)
        self._logger.info("ML Circuit Breakers initialized")
    
    def get_breaker(self, name: str) -> Optional[CircuitBreaker]:
        """
        Obtiene un circuit breaker por nombre.

        Args:
            name (str): Nombre del circuit breaker.

        Returns:
            Optional[CircuitBreaker]: Circuit breaker correspondiente o None.
        """
        return self.breakers.get(name)
    
    def get_all_states(self) -> Dict[str, Dict[str, Any]]:
        """
        Obtiene el estado de todos los circuit breakers.

        Returns:
            Dict[str, Dict[str, Any]]: Estados de todos los circuit breakers.
        """
        return {
            name: breaker.get_state() 
            for name, breaker in self.breakers.items()
        }
    
    async def reset_all(self):
        """
        Reinicia todos los circuit breakers.
        """
        for breaker in self.breakers.values():
            await breaker.reset()
        
        self._logger.info("All circuit breakers reset")


# Instancia global de circuit breakers ML
_ml_circuit_breakers: Optional[MLCircuitBreakers] = None


def get_ml_circuit_breakers() -> MLCircuitBreakers:
    """
    Obtiene la instancia singleton de ML Circuit Breakers.

    Returns:
        MLCircuitBreakers: Instancia de MLCircuitBreakers.
    """
    global _ml_circuit_breakers
    if _ml_circuit_breakers is None:
        _ml_circuit_breakers = MLCircuitBreakers()
    return _ml_circuit_breakers


def circuit_breaker(service_name: str, config: Optional[CircuitBreakerConfig] = None):
    """
    Decorador que aplica circuit breaker a una funcion.

    Args:
        service_name (str): Nombre del servicio para logging.
        config (CircuitBreakerConfig, opcional): Configuracion personalizada del circuit breaker.

    Returns:
        Callable: Funcion decorada con proteccion de circuit breaker.
    """
    def decorator(func):
        breaker = CircuitBreaker(service_name, config)
        
        if asyncio.iscoroutinefunction(func):
            async def async_wrapper(*args, **kwargs):
                return await breaker.call(func, *args, **kwargs)
            return async_wrapper
        else:
            def sync_wrapper(*args, **kwargs):
                return asyncio.run(breaker.call(func, *args, **kwargs))
            return sync_wrapper
    
    return decorator
