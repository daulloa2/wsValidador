from __future__ import annotations
from typing import Callable, Any, Dict, Optional, TypeVar, Awaitable
from datetime import datetime, timezone
import logging
from src.Domain.Ports.TelemetriaPort import ITelemetriaService, ILoggingService
from src.Infrastructure.Telemetry.Tracer import trace_async_function

T = TypeVar('T')

class TelemetriaAdapter(ITelemetriaService):
    """
    Adaptador para el servicio de telemetria basado en OpenTelemetry.

    Permite rastrear operaciones y registrar metricas sin acoplar la logica de negocio a los detalles de implementacion.
    """

    def __init__(self):
        """
        Inicializa el adaptador de telemetria.
        """
        self._logger = logging.getLogger(__name__)
    
    async def trace_async_operation(
        self, 
        str_span_name: str, 
        func_operation: Callable[[], Awaitable[T]],
        dic_context: Optional[Dict[str, Any]] = None
    ) -> T:
        """
        Traza una operacion asincrona para observabilidad.

        Args:
            str_span_name (str): Nombre descriptivo del span de trazado.
            func_operation (Callable[[], Awaitable[T]]): Funcion asincrona a ejecutar y trazar.
            dic_context (Dict[str, Any], opcional): Contexto adicional para el trazado.

        Returns:
            T: Resultado de la operacion ejecutada.
        """
        # Decorar dinámicamente la operación con el trace
        @trace_async_function(str_span_name=str_span_name)
        async def wrapped_operation():
            result = await func_operation()
            return result
        
        return await wrapped_operation()
    
    def record_metric(
        self, 
        str_metric_name: str, 
        flt_value: float, 
        dic_tags: Optional[Dict[str, str]] = None
    ) -> None:
        """
        Registra una metrica numerica.

        Args:
            str_metric_name (str): Nombre de la metrica.
            flt_value (float): Valor numerico a registrar.
            dic_tags (Dict[str, str], opcional): Etiquetas adicionales para la metrica.
        """
        try:
            self._logger.debug(
                f"Métrica registrada: {str_metric_name}={flt_value}",
                extra={"metric": str_metric_name, "value": flt_value, "tags": dic_tags}
            )
        except Exception as e:
            self._logger.warning(
                f"Error registrando métrica {str_metric_name}: {str(e)}",
                exc_info=True
            )
    
    def record_counter(
        self,
        str_counter_name: str,
        int_increment: int = 1,
        dic_tags: Optional[Dict[str, str]] = None
    ) -> None:
        """
        Incrementa un contador.

        Args:
            str_counter_name (str): Nombre del contador.
            int_increment (int, opcional): Valor de incremento (por defecto 1).
            dic_tags (Dict[str, str], opcional): Etiquetas adicionales.
        """
        try:
            self._logger.debug(
                f"Contador incrementado: {str_counter_name}+={int_increment}",
                extra={"counter": str_counter_name, "increment": int_increment, "tags": dic_tags}
            )
        except Exception as e:
            self._logger.warning(
                f"Error incrementando contador {str_counter_name}: {str(e)}",
                exc_info=True
            )


class LoggingAdapter(ILoggingService):
    """
    Adaptador para el servicio de logging estructurado.

    Proporciona abstraccion para registrar eventos y errores de manera estructurada, desacoplando la logica de negocio de los detalles de implementacion.
    """

    def __init__(self):
        """
        Inicializa el adaptador de logging.
        """
        self._logger = logging.getLogger(__name__)
    
    async def log_command_execution(
        self,
        str_command_name: str,
        str_transaction_id: str,
        dic_context: Dict[str, Any],
        dtt_timestamp: Optional[datetime] = None
    ) -> None:
        """
        Registra la ejecucion de un comando.

        Args:
            str_command_name (str): Nombre del comando ejecutado.
            str_transaction_id (str): ID de transaccion.
            dic_context (Dict[str, Any]): Contexto de ejecucion.
            dtt_timestamp (datetime, opcional): Marca temporal (por defecto, tiempo actual).
        """
        dtt_timestamp = dtt_timestamp or datetime.now(timezone.utc)
        
    
    async def log_command_result(
        self,
        str_command_name: str,
        str_transaction_id: str,
        bln_success: bool,
        dic_result_summary: Dict[str, Any],
        dtt_timestamp: Optional[datetime] = None
    ) -> None:
        """
        Registra el resultado de un comando.

        Args:
            str_command_name (str): Nombre del comando.
            str_transaction_id (str): ID de transaccion.
            bln_success (bool): Indica si el comando fue exitoso.
            dic_result_summary (Dict[str, Any]): Resumen del resultado.
            dtt_timestamp (datetime, opcional): Marca temporal (por defecto, tiempo actual).
        """
        dtt_timestamp = dtt_timestamp or datetime.now(timezone.utc)
        
        log_method = self._logger.info if bln_success else self._logger.warning
        
        log_method(
            f"Comando {'completado' if bln_success else 'falló'}: {str_command_name}",
            extra={
                "command_name": str_command_name,
                "transaction_id": str_transaction_id,
                "success": bln_success,
                "timestamp": dtt_timestamp.isoformat(),
                **dic_result_summary
            }
        )
    
    async def log_error(
        self,
        str_command_name: str,
        str_transaction_id: str,
        obj_error: Exception,
        dic_context: Dict[str, Any],
        dtt_timestamp: Optional[datetime] = None
    ) -> None:
        """
        Registra un error durante la ejecucion de un comando.

        Args:
            str_command_name (str): Nombre del comando.
            str_transaction_id (str): ID de transaccion.
            obj_error (Exception): Excepcion capturada.
            dic_context (Dict[str, Any]): Contexto del error.
            dtt_timestamp (datetime, opcional): Marca temporal (por defecto, tiempo actual).
        """
        dtt_timestamp = dtt_timestamp or datetime.now(timezone.utc)
        
        self._logger.error(
            f"Error en comando {str_command_name}: {str(obj_error)}",
            extra={
                "command_name": str_command_name,
                "transaction_id": str_transaction_id,
                "error_type": type(obj_error).__name__,
                "error_message": str(obj_error),
                "timestamp": dtt_timestamp.isoformat(),
                **dic_context
            },
            exc_info=True
        )
