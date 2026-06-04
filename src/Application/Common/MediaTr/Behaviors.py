import logging
import time
import traceback
import uuid
from typing import TypeVar, Any
from datetime import datetime
from .Interfaces import IRequest, IResponse
from .Mediator import IPipelineBehavior, RequestHandlerDelegate
from src.Domain.Exceptions import ErrorDominio
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode


def _get_tracer(name: str) -> trace.Tracer:
    """Obtiene un tracer de OpenTelemetry"""
    return trace.get_tracer(name)


def _get_trace_id() -> str | None:
    """Obtiene el trace ID del span actual."""
    span = trace.get_current_span()
    if span and span.get_span_context().is_valid:
        return format(span.get_span_context().trace_id, '032x')
    return None


def _get_span_id() -> str | None:
    """Obtiene el span ID del span actual."""
    span = trace.get_current_span()
    if span and span.get_span_context().is_valid:
        return format(span.get_span_context().span_id, '016x')
    return None

Logger = logging.getLogger(__name__)

TRequest = TypeVar('TRequest', bound=IRequest)
TResponse = TypeVar('TResponse', bound=IResponse)

# Constantes para atributos de OpenTelemetry
ATTR_DURATION_SECONDS = "MediaTr.duration_seconds"
ATTR_SUCCESS = "MediaTr.success"
ATTR_ERROR_TYPE = "MediaTr.error_type"
ATTR_ERROR_MESSAGE = "MediaTr.error_message"

def _get_request_id(request: Any) -> str:
    """
    Obtiene el identificador del request de manera consistente.

    Args:
        request (Any): Objeto request del cual obtener el ID.

    Returns:
        str: Identificador del request o None si no existe.
    """
    return getattr(request, 'str_id_transaccion', None) or getattr(request, 'request_id', None)

class LoggingBehavior(IPipelineBehavior[TRequest, TResponse]):
    """
    Comportamiento para registrar logs de requests y responses.

    Permite consultar y registrar informacion de entrada, salida y errores.
    """

    def __init__(self):
        self._logger = logging.getLogger("MediaTr.Logging")

    async def add_handle(self, obj_request: TRequest, fnc_next_handler: RequestHandlerDelegate[TResponse]) -> TResponse:
        """
        Procesa el request y registra logs de entrada, salida y errores.

        Args:
            obj_request (TRequest): Request a procesar.
            fnc_next_handler (RequestHandlerDelegate[TResponse]): Siguiente handler en el pipeline.

        Returns:
            TResponse: Respuesta del handler.

        Raises:
            Exception: Si ocurre un error durante el procesamiento.
        """
        str_request_name = obj_request.__class__.__name__

        self._logger.debug(
            f"Iniciando procesamiento: {str_request_name}",
            extra={
                "str_request_id": getattr(obj_request, "request_id", None),
                "str_correlation_id": getattr(obj_request, "correlation_id", None),
                "str_user_id": getattr(obj_request, "user_id", None),
                "str_request_type": str_request_name,
                "dtt_timestamp": getattr(obj_request, "timestamp", datetime.now()).isoformat()
            }
        )

        try:
            obj_response = await fnc_next_handler()

            self._logger.info(
                f"Procesamiento exitoso: {str_request_name}",
                extra={
                    "str_request_id": getattr(obj_request, "request_id", None),
                    "str_correlation_id": getattr(obj_request, "correlation_id", None),
                    "str_response_id": getattr(obj_response, "response_id", None),
                    "bln_success": True
                }
            )

            return obj_response

        except ErrorDominio as exc_dominio:
            # Excepcion de negocio esperada - se loguea como INFO, no como ERROR
            self._logger.info(
                f"Validación de negocio: {str_request_name} - {str(exc_dominio)}",
                extra={
                    "str_request_id": getattr(obj_request, "request_id", None),
                    "str_correlation_id": getattr(obj_request, "correlation_id", None),
                    "str_business_error": str(exc_dominio),
                    "str_error_code": getattr(exc_dominio, "str_codigo_error", None),
                    "bln_success": False,
                    "str_error_type": "BUSINESS_VALIDATION"
                }
            )
            raise

        except Exception as obj_exc:
            # Excepcion tecnica - se loguea como ERROR
            self._logger.error(
                f"Error en procesamiento: {str_request_name} - {str(obj_exc)}",
                extra={
                    "str_request_id": getattr(obj_request, "request_id", None),
                    "str_correlation_id": getattr(obj_request, "correlation_id", None),
                    "str_error": str(obj_exc),
                    "str_traceback": traceback.format_exc(),
                    "bln_success": False
                },
                exc_info=True
            )
            raise

class TracingBehavior(IPipelineBehavior[TRequest, TResponse]):
    """
    Comportamiento para trazabilidad distribuida con OpenTelemetry.

    Crea spans automaticamente para cada comando o consulta del Mediator.
    """

    def __init__(self):
        self._logger = logging.getLogger("MediaTr.tracing")
        self._tracer = _get_tracer(__name__)

    async def add_handle(self, obj_request: TRequest, fnc_next_handler: RequestHandlerDelegate[TResponse]) -> TResponse:
        """
        Ejecuta el handler dentro de un span de OpenTelemetry.

        Args:
            obj_request (TRequest): Request a procesar.
            fnc_next_handler (RequestHandlerDelegate[TResponse]): Siguiente handler en el pipeline.

        Returns:
            TResponse: Respuesta del handler.

        Raises:
            Exception: Si ocurre un error durante el procesamiento.
        """
        str_span_name = f"MediaTr.{obj_request.__class__.__name__}"
        
        with self._tracer.start_as_current_span(str_span_name) as span:
            try:
                current_trace_id = _get_trace_id()
                current_span_id = _get_span_id()

                if hasattr(obj_request, "str_trace_id") and current_trace_id:
                    obj_request.str_trace_id = current_trace_id

                span.set_attribute("MediaTr.request_type", obj_request.__class__.__name__)
                span.set_attribute("MediaTr.request_module", obj_request.__class__.__module__)

                if hasattr(obj_request, "str_request_id"):
                    span.set_attribute("MediaTr.request_id", obj_request.str_request_id)

                if hasattr(obj_request, "str_id_transaccion"):
                    span.set_attribute("MediaTr.transaction_id", obj_request.str_id_transaccion)

                if hasattr(obj_request, "str_user_id") and obj_request.str_user_id:
                    span.set_attribute("MediaTr.user_id", obj_request.str_user_id)

                self._logger.debug(
                    f"Iniciando span: {str_span_name}",
                    extra={
                        "str_trace_id": current_trace_id,
                        "str_span_id": current_span_id,
                        "str_span_name": str_span_name,
                        "str_request_type": obj_request.__class__.__name__,
                        "str_request_id": getattr(obj_request, "str_request_id", None)
                    }
                )

                flt_start_time = time.time()

                obj_response = await fnc_next_handler()
                
                flt_duration = time.time() - flt_start_time

                span.set_attribute(ATTR_DURATION_SECONDS, flt_duration)
                span.set_attribute(ATTR_SUCCESS, True)
                span.set_status(Status(StatusCode.OK))

                self._logger.debug(
                    f"Span completado: {str_span_name} ({flt_duration:.3f}s)",
                    extra={
                        "str_trace_id": current_trace_id,
                        "str_span_id": current_span_id,
                        "str_span_name": str_span_name,
                        "flt_duration_seconds": flt_duration,
                        "bln_success": True
                    }
                )

                return obj_response

            except ErrorDominio as exc_dominio:
                # Excepcion de negocio esperada - se loguea como INFO y span como OK
                flt_duration = time.time() - flt_start_time

                span.set_attribute(ATTR_DURATION_SECONDS, flt_duration)
                span.set_attribute("MediaTr.business_validation", True)
                span.set_attribute("MediaTr.validation_type", exc_dominio.__class__.__name__)
                span.set_attribute("MediaTr.validation_message", str(exc_dominio))
                
                # Span exitoso - la validacion de negocio es comportamiento esperado
                span.set_status(Status(StatusCode.OK))

                self._logger.info(
                    f"Validación de negocio: {str_span_name} ({flt_duration:.3f}s) - {str(exc_dominio)}",
                    extra={
                        "str_trace_id": current_trace_id,
                        "str_span_id": current_span_id,
                        "str_span_name": str_span_name,
                        "flt_duration_seconds": flt_duration,
                        "str_validation_type": exc_dominio.__class__.__name__,
                        "str_validation_message": str(exc_dominio),
                        "bln_success": True,
                        "str_flow_type": "BUSINESS_VALIDATION"
                    }
                )

                raise

            except Exception as obj_exc:
                # Excepcion tecnica - se marca span como ERROR y se loguea
                flt_duration = time.time() - flt_start_time

                span.set_attribute(ATTR_DURATION_SECONDS, flt_duration)
                span.set_attribute(ATTR_SUCCESS, False)
                span.set_attribute(ATTR_ERROR_TYPE, obj_exc.__class__.__name__)
                span.set_attribute(ATTR_ERROR_MESSAGE, str(obj_exc))

                span.record_exception(obj_exc)
                span.set_status(Status(StatusCode.ERROR, str(obj_exc)))

                self._logger.error(
                    f"Span fallido: {str_span_name} ({flt_duration:.3f}s) - {str(obj_exc)}",
                    extra={
                        "str_trace_id": current_trace_id,
                        "str_span_id": current_span_id,
                        "str_span_name": str_span_name,
                        "flt_duration_seconds": flt_duration,
                        "str_error_type": obj_exc.__class__.__name__,
                        "str_error_message": str(obj_exc),
                        "bln_success": False
                    },
                    exc_info=True
                )

                raise

class ValidationBehavior(IPipelineBehavior[TRequest, TResponse]):
    """
    Comportamiento para validacion de requests.

    Valida que el request tenga la estructura correcta antes de procesarlo.
    """

    def __init__(self):
        self._logger = logging.getLogger("MediaTr.Validation")

    async def add_handle(self, request: TRequest, next_handler: RequestHandlerDelegate[TResponse]) -> TResponse:
        """
        Ejecuta validacion del request.

        Args:
            request (TRequest): Request a validar.
            next_handler (RequestHandlerDelegate[TResponse]): Siguiente handler en el pipeline.

        Returns:
            TResponse: Respuesta del handler.

        Raises:
            ValueError: Si el request no es valido.
        """
        request_id = getattr(request, 'str_id_transaccion', None) or getattr(request, 'request_id', None)

        if request_id and not str(request_id).strip():
            request_id = None

        if not request_id:
            request_id = str(uuid.uuid4())[:16]
            setattr(request, 'str_id_transaccion', request_id)
            self._logger.warning(f"Request sin ID, generando temporal: {request_id}")

        if hasattr(request, 'timestamp') and request.timestamp is None:
            self._logger.warning(f"Request sin timestamp: {request.__class__.__name__}")

        if hasattr(request, 'model_validate'):
            try:
                request.model_validate(request.__dict__)
            except Exception as e:
                self._logger.error(
                    f"Validacion fallida para {request.__class__.__name__}: {str(e)}",
                    extra={
                        "str_request_id": request_id,
                        "str_validation_error": str(e)
                    }
                )
                raise ValueError(f"Request invalido: {str(e)}")

        self._logger.debug(
            f"Validacion exitosa para {request.__class__.__name__}",
            extra={"str_request_id": request_id}
        )

        return await next_handler()

class PerformanceBehavior(IPipelineBehavior[TRequest, TResponse]):
    """
    Comportamiento para monitoreo de performance.

    Mide tiempo de ejecucion y genera alertas si supera umbrales.
    """

    def __init__(self, warning_threshold_seconds: float = 5.0, error_threshold_seconds: float = 30.0):
        self._logger = logging.getLogger("MediaTr.performance")
        self._warning_threshold = warning_threshold_seconds
        self._error_threshold = error_threshold_seconds

    async def add_handle(self, request: TRequest, next_handler: RequestHandlerDelegate[TResponse]) -> TResponse:
        """
        Ejecuta monitoreo de performance.

        Args:
            request (TRequest): Request a procesar.
            next_handler (RequestHandlerDelegate[TResponse]): Siguiente handler en el pipeline.

        Returns:
            TResponse: Respuesta del handler.
        """
        start_time = time.time()
        str_request_name = request.__class__.__name__

        try:
            response = await next_handler()
            duration = time.time() - start_time

            if duration >= self._error_threshold:
                self._logger.error(
                    f"Performance critica: {str_request_name} tardo {duration:.3f}s",
                    extra={
                        "str_request_id": getattr(request, "request_id", None),
                        "flt_duration_seconds": duration,
                        "str_threshold_exceeded": "ERROR",
                        "flt_warning_threshold": self._warning_threshold,
                        "flt_error_threshold": self._error_threshold
                    }
                )
            elif duration >= self._warning_threshold:
                self._logger.warning(
                    f"Performance lenta: {str_request_name} tardo {duration:.3f}s",
                    extra={
                        "str_request_id": getattr(request, "request_id", None),
                        "flt_duration_seconds": duration,
                        "str_threshold_exceeded": "WARNING",
                        "flt_warning_threshold": self._warning_threshold
                    }
                )
            else:
                self._logger.debug(
                    f"Performance normal: {str_request_name} tardo {duration:.3f}s",
                    extra={
                        "str_request_id": getattr(request, "request_id", None),
                        "flt_duration_seconds": duration
                    }
                )

            return response

        except ErrorDominio as exc_dominio:
            # Excepcion de negocio esperada - se loguea como INFO
            duration = time.time() - start_time

            self._logger.info(
                f"Validación de negocio: {str_request_name} ({duration:.3f}s) - {str(exc_dominio)}",
                extra={
                    "str_request_id": getattr(request, "request_id", None),
                    "flt_duration_seconds": duration,
                    "str_validation_message": str(exc_dominio),
                    "str_flow_type": "BUSINESS_VALIDATION"
                }
            )

            raise

        except Exception as e:
            # Excepcion tecnica - se loguea como ERROR
            duration = time.time() - start_time

            self._logger.error(
                f"Request fallo despues de {duration:.3f}s: {str_request_name} - {str(e)}",
                extra={
                    "str_request_id": getattr(request, "request_id", None),
                    "flt_duration_seconds": duration,
                    "str_error": str(e)
                }
            )

            raise

class SecurityBehavior(IPipelineBehavior[TRequest, TResponse]):
    """
    Comportamiento para validaciones de seguridad.

    Valida autorizacion y audita requests sensibles.
    """

    def __init__(self):
        self._logger = logging.getLogger("MediaTr.Security")

    async def add_handle(self, request: TRequest, next_handler: RequestHandlerDelegate[TResponse]) -> TResponse:
        """
        Ejecuta validaciones de seguridad.

        Args:
            request (TRequest): Request a validar.
            next_handler (RequestHandlerDelegate[TResponse]): Siguiente handler en el pipeline.

        Returns:
            TResponse: Respuesta del handler.

        Raises:
            PermissionError: Si no tiene permisos.
        """
        str_request_name = request.__class__.__name__
        sensitive_requests = ["AnalizeDocumentRequest", "ConsultarEstadoRequest"]

        if str_request_name in sensitive_requests:
            if not getattr(request, "user_id", None):
                self._logger.warning(
                    f"Request sin user_id: {str_request_name}",
                    extra={
                        "str_request_id": getattr(request, "request_id", None),
                        "str_security_violation": "MISSING_USER_ID"
                    }
                )
                raise PermissionError("Request requiere user_id para autorizacion")

        self._logger.debug(
            f"Audit: {str_request_name}",
            extra={
                "str_request_id": getattr(request, "request_id", None),
                "str_user_id": getattr(request, "user_id", None),
                "str_correlation_id": getattr(request, "correlation_id", None),
                "str_audit_type": "REQUEST_PROCESSED"
            }
        )

        return await next_handler()
