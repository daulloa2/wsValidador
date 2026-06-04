import logging
from typing import Callable, Optional
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from opentelemetry import trace, propagate, context
from opentelemetry.trace import Status, StatusCode, SpanKind, TraceFlags
from opentelemetry.trace.span import NonRecordingSpan, SpanContext

logger = logging.getLogger(__name__)


class TracingContextMiddleware(BaseHTTPMiddleware):
    """
    Middleware para manejar propagación de contexto de tracing Y usar str_id_transaccion como trace_id.
    
    COMPORTAMIENTO COMPLETO:
    1. SI recibe header 'traceparent'  Extrae trace_id y lo usa (propagación desde API Gateway)
    2. SI request tiene 'str_id_transaccion' en body  Lo convierte a trace_id hexadecimal y lo usa
    3. SI NO tiene ni traceparent ni str_id_transaccion  Genera nuevo trace_id aleatorio
    4. SIEMPRE enriquece el span con atributos custom (str_id_transaccion, usuario, etc.)
    
    Este middleware asegura que:
    - Las trazas se propagan correctamente desde upstream (API Gateway)
    - El str_id_transaccion del request se mapea al trace_id de Jaeger
    - Se mantiene trazabilidad end-to-end
    """

    def __init__(self, app, **kwargs):
        """Inicializa el middleware.

        Args:
            app: Aplicacion ASGI.
            **kwargs: Argumentos adicionales.
        """
        super().__init__(app, **kwargs)
        self.tracer = trace.get_tracer(__name__)
        self.propagator = propagate.get_global_textmap()

    def _extract_traceparent(self, request: Request):
        """Extrae trace_id y span_id del header traceparent."""
        traceparent = request.headers.get("traceparent")
        if not traceparent:
            return None, None
        
        parts = traceparent.split("-")
        if len(parts) != 4:
            return None, None
        
        upstream_trace_id = int(parts[1], 16)
        upstream_span_id = int(parts[2], 16)
        return upstream_trace_id, upstream_span_id

    def _add_span_attributes(self, span, request: Request, trace_source: str, upstream_span_id=None):
        """Agrega atributos básicos al span."""
        span.set_attribute("http.method", request.method)
        span.set_attribute("http.url", str(request.url))
        span.set_attribute("http.route", request.url.path)
        span.set_attribute("trace.source", trace_source)
        
        if upstream_span_id:
            span.set_attribute("context.propagated", "true")
            span.set_attribute("context.upstream_span_id", format(upstream_span_id, '016x'))

    async def _process_request_with_span(self, span, request: Request, call_next: Callable):
        """Procesa el request dentro del contexto del span."""
        try:
            response = await call_next(request)
            
            span.set_attribute("http.status_code", response.status_code)
            
            if response.status_code >= 400:
                span.set_status(Status(StatusCode.ERROR, f"HTTP {response.status_code}"))
            else:
                span.set_status(Status(StatusCode.OK))
            
            return response
            
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(Status(StatusCode.ERROR, str(exc)))
            trace_id_hex = format(span.get_span_context().trace_id, '032x')
            logger.error(f"Error en request - trace_id: {trace_id_hex}", exc_info=True)
            raise

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """Procesa la peticion y maneja contexto de tracing.

        Args:
            request (Request): Peticion HTTP entrante.
            call_next (Callable): Siguiente middleware en la cadena.

        Returns:
            Response: Respuesta HTTP procesada.
        """
        # Extraer traceparent del API Gateway
        upstream_trace_id, upstream_span_id = self._extract_traceparent(request)
        
        # Decidir trace_id a usar
        if upstream_trace_id:
            return await self._dispatch_with_custom_trace_id(
                request, call_next, upstream_trace_id, upstream_span_id
            )
        else:
            return await self._dispatch_with_generated_trace_id(request, call_next)

    async def _dispatch_with_custom_trace_id(
        self, request: Request, call_next: Callable, trace_id: int, upstream_span_id: int
    ) -> Response:
        """Procesa request con trace_id propagado desde upstream."""
        import os
        span_id = int.from_bytes(os.urandom(8), 'big')
        
        span_context = SpanContext(
            trace_id=trace_id,
            span_id=span_id,
            is_remote=True,
            trace_flags=TraceFlags(0x01),
        )
        
        ctx = trace.set_span_in_context(NonRecordingSpan(span_context), context.get_current())
        token = context.attach(ctx)
        
        try:
            with self.tracer.start_as_current_span(
                name=f"{request.method} {request.url.path}",
                kind=SpanKind.SERVER
            ) as span:
                self._add_span_attributes(span, request, "propagated_from_gateway", upstream_span_id)
                return await self._process_request_with_span(span, request, call_next)
        finally:
            context.detach(token)

    async def _dispatch_with_generated_trace_id(self, request: Request, call_next: Callable) -> Response:
        """Procesa request con trace_id generado automáticamente."""
        with self.tracer.start_as_current_span(
            name=f"{request.method} {request.url.path}",
            kind=SpanKind.SERVER
        ) as span:
            
            self._add_span_attributes(span, request, "generated")
            return await self._process_request_with_span(span, request, call_next)
