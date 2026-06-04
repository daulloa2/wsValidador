"""
Configuración de telemetría con OpenTelemetry.

Este módulo proporciona configuración centralizada para observabilidad
distribuida usando OpenTelemetry con soporte para múltiples exporters.
"""

from .OtelConfig import OTelConfig, configure_telemetry, shutdown_telemetry
from .Tracer import get_tracer, trace_async, trace_sync

__all__ = [
    "OTelConfig",
    "configure_telemetry", 
    "shutdown_telemetry",
    "get_tracer",
    "trace_async",
    "trace_sync"
]
