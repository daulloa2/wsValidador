from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Callable, Any, Dict, Optional, TypeVar, Awaitable
from datetime import datetime

T = TypeVar('T')

class ITelemetriaService(ABC):
    """Define el contrato para servicios de telemetria.

    Permite rastrear operaciones sin acoplar el dominio a implementaciones especificas.
    """

    @abstractmethod
    async def trace_async_operation(
        self, 
        span_name: str, 
        operation: Callable[[], Awaitable[T]],
        context: Optional[Dict[str, Any]] = None
    ) -> T:
        """Traza una operacion asincrona para observabilidad.

        Args:
            span_name (str): Nombre descriptivo del span de trazado.
            operation (Callable[[], Awaitable[T]]): Funcion asincrona a ejecutar y trazar.
            context (Dict[str, Any], opcional): Contexto adicional para el trazado.

        Returns:
            T: Resultado de la operacion ejecutada.
        """
        pass

    @abstractmethod
    def record_metric(
        self, 
        metric_name: str, 
        value: float, 
        tags: Optional[Dict[str, str]] = None
    ) -> None:
        """Registra una metrica numerica.

        Args:
            metric_name (str): Nombre de la metrica.
            value (float): Valor numerico a registrar.
            tags (Dict[str, str], opcional): Etiquetas adicionales para la metrica.
        """
        pass

    @abstractmethod
    def record_counter(
        self,
        counter_name: str,
        increment: int = 1,
        tags: Optional[Dict[str, str]] = None
    ) -> None:
        """Incrementa un contador.

        Args:
            counter_name (str): Nombre del contador.
            increment (int, opcional): Valor de incremento. Por defecto es 1.
            tags (Dict[str, str], opcional): Etiquetas adicionales.
        """
        pass

class ILoggingService(ABC):
    """Define el contrato para servicios de logging estructurado.

    Separa la logica de negocio de los detalles de logging.
    """

    @abstractmethod
    async def log_command_execution(
        self,
        command_name: str,
        transaction_id: str,
        context: Dict[str, Any],
        timestamp: Optional[datetime] = None
    ) -> None:
        """Registra la ejecucion de un comando.

        Args:
            command_name (str): Nombre del comando ejecutado.
            transaction_id (str): ID de transaccion.
            context (Dict[str, Any]): Contexto de ejecucion.
            timestamp (datetime, opcional): Marca temporal.
        """
        pass

    @abstractmethod
    async def log_command_result(
        self,
        command_name: str,
        transaction_id: str,
        success: bool,
        result_summary: Dict[str, Any],
        timestamp: Optional[datetime] = None
    ) -> None:
        """Registra el resultado de un comando.

        Args:
            command_name (str): Nombre del comando.
            transaction_id (str): ID de transaccion.
            success (bool): Indica si fue exitoso o no.
            result_summary (Dict[str, Any]): Resumen del resultado.
            timestamp (datetime, opcional): Marca temporal.
        """
        pass

    @abstractmethod
    async def log_error(
        self,
        command_name: str,
        transaction_id: str,
        error: Exception,
        context: Dict[str, Any],
        timestamp: Optional[datetime] = None
    ) -> None:
        """Registra un error durante la ejecucion.

        Args:
            command_name (str): Nombre del comando.
            transaction_id (str): ID de transaccion.
            error (Exception): Excepcion capturada.
            context (Dict[str, Any]): Contexto del error.
            timestamp (datetime, opcional): Marca temporal.
        """
        pass
