"""Módulo de utilidades y helpers para la capa de Application.

Exports:
    - DateTimeHelper: Funciones para manejo de fechas y horas
    - ResponseHelper: Funciones para construcción de respuestas
    - ResponseBuilder: Patrón Builder para respuestas ISO20022
    - TransactionValidator: Validaciones de transacciones
    - LogRedactor: Redacción segura de información sensible en logs
    - AuditHelper: Funciones auxiliares para auditoria HTTP (trace_id, sanitización)
"""

from .DateTimeHelper import *
from .ResponseBuilder import ResponseBuilder, build_error_response, build_validation_error_response
from .LogRedactor import LogRedactor, redact_for_logging, safe_log_dict
from .AuditHelper import (
    get_trace_id_from_span,
    should_exclude_path,
    extract_request_body,
    extract_response_body,
    build_request_info,
    build_response_info,
    sanitize_sensitive_data
)

__all__ = [
    # DateTimeHelper
    'format_iso',
    'now_local',
    'now_utc',    
    # ResponseBuilder
    'ResponseBuilder',
    'build_error_response',
    'build_validation_error_response',
    # LogRedactor
    'LogRedactor',
    'redact_for_logging',
    'safe_log_dict',
    # AuditHelper
    'get_trace_id_from_span',
    'should_exclude_path',
    'extract_request_body',
    'extract_response_body',
    'build_request_info',
    'build_response_info',
    'sanitize_sensitive_data',
]
