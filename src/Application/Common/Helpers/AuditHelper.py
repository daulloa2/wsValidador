from typing import Dict, Any, Optional
from datetime import datetime
from fastapi import Request
from opentelemetry import trace
import logging

logger = logging.getLogger(__name__)


def get_trace_id_from_span() -> str:
    """
    Obtiene el trace ID de OpenTelemetry.

    Returns:
        str: Trace ID en formato hexadecimal (16 caracteres) o timestamp como fallback.
    """
    try:
        current_span = trace.get_current_span()
        
        if current_span and current_span.get_span_context().is_valid:
            trace_id_int = current_span.get_span_context().trace_id
            return format(trace_id_int, '032x')[:16]
        else:
            return datetime.now().strftime("%Y%m%d%H%M%S%f")[:16]
    except Exception:
        return datetime.now().strftime("%Y%m%d%H%M%S%f")[:16]


def should_exclude_path(path: str, excluded_paths: list) -> bool:
    """
    Verifica si una ruta debe ser excluida del audit.

    Args:
        path (str): Ruta del request.
        excluded_paths (list): Lista de rutas a excluir.

    Returns:
        bool: True si debe excluirse.
    """
    return any(path.startswith(excluded) for excluded in excluded_paths)


def extract_request_body(request: Request) -> Optional[Dict[str, Any]]:
    """
    Extrae el body del request desde request.state.request_command.

    Args:
        request (Request): Request HTTP.

    Returns:
        dict or None: Diccionario con el body o None.
    """
    request_command = getattr(request.state, 'request_command', None)
    if not request_command:
        logger.warning(f"No se encontro request_command en request.state para {request.url.path}")
        return None
    
    if hasattr(request_command, 'model_dump'):
        body = request_command.model_dump(mode='json')
        logger.debug(f"Capturado request command: {len(body)} campos")
        return body
    elif isinstance(request_command, dict):
        logger.debug(f"Capturado request dict: {len(request_command)} campos")
        return request_command
    
    return None


def extract_response_body(request: Request) -> Optional[Dict[str, Any]]:
    """
    Extrae el response body desde request.state.pydantic_response.

    Args:
        request (Request): Request HTTP.

    Returns:
        dict or None: Diccionario con el response o None.
    """
    pydantic_response = getattr(request.state, 'pydantic_response', None)
    if not pydantic_response:
        logger.warning("No se encontro pydantic_response")
        return None
    
    if not hasattr(pydantic_response, 'model_dump'):
        return None
    
    return pydantic_response.model_dump(mode='json')


def build_request_info(request: Request, start_time: float, trace_id: str) -> Dict[str, Any]:
    """
    Construye el diccionario de informacion del request.

    Args:
        request (Request): Request HTTP.
        start_time (float): Tiempo de inicio del request.
        trace_id (str): ID de traza.

    Returns:
        dict: Diccionario con informacion del request.
    """
    return {
        'method': request.method,
        'url': str(request.url),
        'path': request.url.path,
        'client_host': request.client.host if request.client else None,
        'headers': dict(request.headers),
        'body': extract_request_body(request),
        'timestamp': datetime.now().isoformat(),
        'trace_id': trace_id,
        'start_time': start_time
    }


def build_response_info(
    request: Request, 
    status_code: int, 
    duration_ms: float,
    trace_id: str
) -> Dict[str, Any]:
    """
    Construye el diccionario de informacion del response.

    Args:
        request (Request): Request HTTP.
        status_code (int): Codigo HTTP de respuesta.
        duration_ms (float): Duracion en milisegundos.
        trace_id (str): ID de traza.

    Returns:
        dict: Diccionario con informacion del response.
    """
    return {
        'status_code': status_code,
        'duration_ms': round(duration_ms, 2),
        'body': extract_response_body(request),
        'trace_id': trace_id,
        'timestamp': datetime.now().isoformat()
    }


def sanitize_sensitive_data(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Sanitiza datos sensibles del request/response.

    Args:
        data (dict): Diccionario con datos.

    Returns:
        dict: Diccionario con datos sanitizados.
    """
    sensitive_keys = ['password', 'token', 'authorization', 'api_key', 'secret']
    
    if not isinstance(data, dict):
        return data
    
    sanitized = data.copy()
    for key in sanitized:
        if any(sensitive in key.lower() for sensitive in sensitive_keys):
            sanitized[key] = "***REDACTED***"
    
    return sanitized
