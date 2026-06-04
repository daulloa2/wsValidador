"""
Utilidades de trazabilidad para la capa Application.

Proporciona decoradores para instrumentar funciones asíncronas con OpenTelemetry.
"""

import functools
import logging
from typing import Any, Callable, Dict, Optional, TypeVar

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

F = TypeVar('F', bound=Callable[..., Any])

_logger = logging.getLogger(__name__)


def trace_async_function(
    str_span_name: Optional[str] = None,
    obj_tracer: Optional[trace.Tracer] = None,
    dic_attributes: Optional[Dict[str, Any]] = None
) -> Callable[[F], F]:
    """
    Decorador para instrumentar funciones asíncronas con OpenTelemetry.

    Args:
        str_span_name: Nombre del span (usa el nombre de la función si no se especifica).
        obj_tracer: Tracer a usar (se crea uno por defecto).
        dic_attributes: Atributos adicionales para el span.

    Returns:
        Función decorada con trazabilidad.
    """
    def decorator(func: F) -> F:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            obj_tracer_internal = obj_tracer or trace.get_tracer(func.__module__)
            str_span_name_internal = str_span_name or f"{func.__module__}.{func.__name__}"
            
            with obj_tracer_internal.start_as_current_span(str_span_name_internal) as obj_span:
                try:
                    if dic_attributes:
                        for str_key, value in dic_attributes.items():
                            obj_span.set_attribute(str_key, value)
                    
                    obj_span.set_attribute("function.name", func.__name__)
                    obj_span.set_attribute("function.module", func.__module__)
                    
                    result = await func(*args, **kwargs)
                    
                    obj_span.set_status(Status(StatusCode.OK))
                    
                    return result
                    
                except Exception as e:
                    obj_span.set_status(Status(StatusCode.ERROR, str(e)))
                    obj_span.record_exception(e)
                    raise
        
        return wrapper
    return decorator
