import time
import psutil
from typing import Callable
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response as StarletteResponse
from src.Infrastructure.Telemetry.OtelMetrics import get_metrics_collector
import logging

Logger = logging.getLogger(__name__)

class MetricsMiddleware(BaseHTTPMiddleware):
    """Captura metricas de peticiones HTTP."""

    def __init__(self, app, service_name: str = "wsValidadorDocumentosIA"):
        """Inicializa el middleware de metricas HTTP.

        Args:
            app: Aplicacion FastAPI.
            service_name (str, opcional): Nombre del servicio.
        """
        super().__init__(app)
        self.service_name = service_name
        self._metrics = None
        self.active_requests = 0

    @property
    def metrics(self):
        """Obtiene MetricsCollector con lazy init (tras configure_telemetry)."""
        if self._metrics is None:
            self._metrics = get_metrics_collector()
        return self._metrics

    async def dispatch(self, request: Request, call_next: Callable) -> StarletteResponse:
        """Procesa la peticion HTTP y captura metricas.

        Args:
            request (Request): Peticion HTTP entrante.
            call_next (Callable): Siguiente handler en la cadena.

        Returns:
            StarletteResponse: Respuesta HTTP procesada.
        """
        self.active_requests += 1
        self.metrics.record_connection_change(1)

        start_time = time.time()
        method = request.method
        path = self._get_route_path(request)

        response = None
        status_code = 500

        try:
            response = await call_next(request)
            status_code = response.status_code
        except Exception as e:
            Logger.error(f"Error no capturado en request {method} {path}: {e}")
            status_code = 500
            raise
        finally:
            duration = time.time() - start_time

            self.metrics.record_request(
                method=method,
                endpoint=path,
                status_code=status_code,
                duration=duration
            )

            memory_after = self._get_memory_usage()
            self.metrics.record_memory_usage(memory_after)

            self.active_requests -= 1
            self.metrics.record_connection_change(-1)

        return response

    def _get_route_path(self, request: Request) -> str:
        """Obtiene el path de la ruta para las metricas.

        Intenta obtener el path template desde el scope de la ruta (FastAPI),
        y usa el path real de la URL como fallback para que cada endpoint
        se registre con su nombre correcto en Prometheus.

        Args:
            request (Request): Peticion HTTP.

        Returns:
            str: Path de la ruta.
        """
        try:
            # Preferir el path template de la ruta resuelta por FastAPI
            if hasattr(request, 'scope') and 'route' in request.scope:
                route = request.scope['route']
                if hasattr(route, 'path'):
                    return route.path

            # Fallback: usar el path real de la URL (sin hardcodear a un solo endpoint)
            return request.url.path
        except Exception as e:
            Logger.warning(f"Error obteniendo route path: {e}")
            return request.url.path

    def _get_memory_usage(self) -> int:
        """Obtiene el uso actual de memoria en bytes.

        Returns:
            int: Uso de memoria en bytes.
        """
        try:
            process = psutil.Process()
            return process.memory_info().rss
        except Exception:
            return 0

class ValidationMetricsMiddleware:
    """Captura metricas de validacion de documentos."""

    def __init__(self, document_type: str = "pdf"):
        """Inicializa el context manager de metricas de validacion.

        Args:
            document_type (str, opcional): Tipo de documento a validar.
        """
        self.document_type = document_type
        self._metrics = None
        self.start_time = None

    @property
    def metrics(self):
        """Obtiene MetricsCollector con lazy init (tras configure_telemetry)."""
        if self._metrics is None:
            self._metrics = get_metrics_collector()
        return self._metrics

    def __enter__(self):
        """Inicia la captura de metricas de validacion."""
        self.start_time = self.metrics.record_validation_start(self.document_type)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Finaliza la captura de metricas de validacion."""
        success = exc_type is None
        if self.start_time:
            self.metrics.record_validation_complete(
                self.document_type, 
                self.start_time, 
                success
            )
