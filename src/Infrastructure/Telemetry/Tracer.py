import functools
import logging
from typing import Any, Callable, Dict, Optional, TypeVar, Union
from contextlib import asynccontextmanager, contextmanager
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from opentelemetry.trace.span import Span

F = TypeVar('F', bound=Callable[..., Any])

# Logger para telemetría
obj_logger = logging.getLogger(__name__)


def get_tracer(str_name: str) -> trace.Tracer:
    """
    Obtiene un tracer de OpenTelemetry.

    Args:
        str_name (str): Nombre del tracer (normalmente __name__ del módulo).

    Returns:
        trace.Tracer: Tracer configurado.
    """
    return trace.get_tracer(str_name)


@contextmanager
def trace_sync(
    str_span_name: str,
    obj_tracer: Optional[trace.Tracer] = None,
    dic_attributes: Optional[Dict[str, Any]] = None
):
    """
    Context manager para crear spans síncronos.

    Args:
        str_span_name (str): Nombre del span.
        obj_tracer (trace.Tracer, opcional): Tracer a usar (se crea uno por defecto).
        dic_attributes (Dict[str, Any], opcional): Atributos adicionales para el span.

    Yields:
        trace.Span: Span creado para el contexto.
    """
    if obj_tracer is None:
        obj_tracer = trace.get_tracer(__name__)
    
    with obj_tracer.start_as_current_span(str_span_name) as obj_span:
        try:
            # Agregar atributos si se proporcionan
            if dic_attributes:
                for str_key, value in dic_attributes.items():
                    obj_span.set_attribute(str_key, value)
            
            yield obj_span
            
        except Exception as e:
            # Marcar el span como error
            obj_span.set_status(Status(StatusCode.ERROR, str(e)))
            obj_span.record_exception(e)
            raise


@asynccontextmanager
async def trace_async(
    str_span_name: str,
    obj_tracer: Optional[trace.Tracer] = None,
    dic_attributes: Optional[Dict[str, Any]] = None
):
    """
    Context manager asíncrono para crear spans.

    Args:
        str_span_name (str): Nombre del span.
        obj_tracer (trace.Tracer, opcional): Tracer a usar (se crea uno por defecto).
        dic_attributes (Dict[str, Any], opcional): Atributos adicionales para el span.

    Yields:
        trace.Span: Span creado para el contexto.
    """
    if obj_tracer is None:
        obj_tracer = trace.get_tracer(__name__)
    
    with obj_tracer.start_as_current_span(str_span_name) as obj_span:
        try:
            # Agregar atributos si se proporcionan
            if dic_attributes:
                for str_key, value in dic_attributes.items():
                    obj_span.set_attribute(str_key, value)
            
            yield obj_span
            
        except Exception as e:
            # Marcar el span como error
            obj_span.set_status(Status(StatusCode.ERROR, str(e)))
            obj_span.record_exception(e)
            raise


def trace_function(
    str_span_name: Optional[str] = None,
    obj_tracer: Optional[trace.Tracer] = None,
    dic_attributes: Optional[Dict[str, Any]] = None
) -> Callable[[F], F]:
    """
    Decorador para instrumentar funciones síncronas.

    Args:
        str_span_name (str, opcional): Nombre del span (usa el nombre de la función si no se especifica).
        obj_tracer (trace.Tracer, opcional): Tracer a usar.
        dic_attributes (Dict[str, Any], opcional): Atributos adicionales para el span.

    Returns:
        Callable[[F], F]: Función decorada.
    """
    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            obj_tracer_internal = obj_tracer or trace.get_tracer(func.__module__)
            str_span_name_internal = str_span_name or f"{func.__module__}.{func.__name__}"
            
            with obj_tracer_internal.start_as_current_span(str_span_name_internal) as obj_span:
                try:
                    # Agregar atributos
                    if dic_attributes:
                        for str_key, value in dic_attributes.items():
                            obj_span.set_attribute(str_key, value)
                    
                    # Agregar información de la función
                    obj_span.set_attribute("function.name", func.__name__)
                    obj_span.set_attribute("function.module", func.__module__)
                    
                    # Ejecutar función
                    result = func(*args, **kwargs)
                    
                    # Marcar como exitoso
                    obj_span.set_status(Status(StatusCode.OK))
                    
                    return result
                    
                except Exception as e:
                    # Marcar como error
                    obj_span.set_status(Status(StatusCode.ERROR, str(e)))
                    obj_span.record_exception(e)
                    raise
        
        return wrapper
    return decorator


def trace_async_function(
    str_span_name: Optional[str] = None,
    obj_tracer: Optional[trace.Tracer] = None,
    dic_attributes: Optional[Dict[str, Any]] = None
) -> Callable[[F], F]:
    """
    Decorador para instrumentar funciones asíncronas.

    Args:
        str_span_name (str, opcional): Nombre del span (usa el nombre de la función si no se especifica).
        obj_tracer (trace.Tracer, opcional): Tracer a usar.
        dic_attributes (Dict[str, Any], opcional): Atributos adicionales para el span.

    Returns:
        Callable[[F], F]: Función decorada.
    """
    def decorator(func: F) -> F:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            obj_tracer_internal = obj_tracer or trace.get_tracer(func.__module__)
            str_span_name_internal = str_span_name or f"{func.__module__}.{func.__name__}"
            
            with obj_tracer_internal.start_as_current_span(str_span_name_internal) as obj_span:
                try:
                    # Agregar atributos
                    if dic_attributes:
                        for str_key, value in dic_attributes.items():
                            obj_span.set_attribute(str_key, value)
                    
                    # Agregar información de la función
                    obj_span.set_attribute("function.name", func.__name__)
                    obj_span.set_attribute("function.module", func.__module__)
                    
                    # Ejecutar función asíncrona
                    result = await func(*args, **kwargs)
                    
                    # Marcar como exitoso
                    obj_span.set_status(Status(StatusCode.OK))
                    
                    return result
                    
                except Exception as e:
                    # Marcar como error
                    obj_span.set_status(Status(StatusCode.ERROR, str(e)))
                    obj_span.record_exception(e)
                    raise
        
        return wrapper
    return decorator


def add_span_attributes(obj_span: Span, dic_attributes: Dict[str, Any]) -> None:
    """
    Agrega múltiples atributos a un span.

    Args:
        obj_span (Span): Span al que agregar atributos.
        dic_attributes (Dict[str, Any]): Diccionario de atributos.
    """
    for str_key, value in dic_attributes.items():
        obj_span.set_attribute(str_key, value)


def get_current_span() -> Optional[Span]:
    """
    Obtiene el span actual del contexto.

    Returns:
        Optional[Span]: Span actual o None si no hay uno activo.
    """
    return trace.get_current_span()


def get_trace_id() -> Optional[str]:
    """
    Obtiene el trace ID del span actual.

    Returns:
        Optional[str]: Trace ID como string hexadecimal o None.
    """
    obj_span = get_current_span()
    if obj_span and obj_span.get_span_context().is_valid:
        return format(obj_span.get_span_context().trace_id, '032x')
    return None


def get_span_id() -> Optional[str]:
    """
    Obtiene el span ID del span actual.

    Returns:
        Optional[str]: Span ID como string hexadecimal o None.
    """
    obj_span = get_current_span()
    if obj_span and obj_span.get_span_context().is_valid:
        return format(obj_span.get_span_context().span_id, '016x')
    return None
