import logging
from typing import Optional
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger(__name__)

"""Middleware para proteger el API mediante headers de seguridad.

Implementa headers recomendados por OWASP para prevenir ataques como
clickjacking, sniffing de MIME types y XSS.
"""

class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Agrega headers de seguridad a las respuestas HTTP."""

    def __init__(
        self,
        app,
        hsts_max_age: int = 31536000,
        csp_policy: Optional[str] = None,
        remove_server_header: bool = True,
        enable_hsts: bool = True
    ):
        """Inicializa el middleware con configuraciones de seguridad.

        Args:
            app: Aplicacion ASGI.
            hsts_max_age (int): Edad maxima de HSTS en segundos.
            csp_policy (str, opcional): Politica CSP personalizada.
            remove_server_header (bool): Indica si se remueve el header Server.
            enable_hsts (bool): Indica si se habilita HSTS.
        """
        super().__init__(app)
        self.hsts_max_age = hsts_max_age
        self.remove_server_header = remove_server_header
        self.enable_hsts = enable_hsts

        self.csp_policy = csp_policy or (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self'; "
            "img-src 'self' data:; "
            "font-src 'self' data:; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )


    async def dispatch(self, request: Request, call_next) -> Response:
        """Procesa la peticion y agrega headers de seguridad.

        Args:
            request (Request): Peticion HTTP entrante.
            call_next (Callable): Siguiente middleware en la cadena.

        Returns:
            Response: Respuesta HTTP con headers de seguridad.
        """
        response = await call_next(request)
        self._add_security_headers(response, request)

        if self.remove_server_header:
            self._remove_sensitive_headers(response)

        return response

    def _add_security_headers(self, response: Response, request: Request) -> None:
        """Agrega headers de seguridad a la respuesta HTTP.

        Args:
            response (Response): Respuesta HTTP.
            request (Request): Peticion HTTP.
        """
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"

        if self.enable_hsts:
            response.headers["Strict-Transport-Security"] = (
                f"max-age={self.hsts_max_age}; includeSubDomains; preload"
            )

        # CSP especial para rutas de documentacion (Swagger/ReDoc)
        if request.url.path in ["/docs", "/redoc", "/openapi.json"]:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                "img-src 'self' data: https://fastapi.tiangolo.com https://cdn.jsdelivr.net; "
                "font-src 'self' data: https://cdn.jsdelivr.net; "
                "connect-src 'self' https://cdn.jsdelivr.net; "
                "frame-ancestors 'none'; "
                "base-uri 'self'; "
                "form-action 'self'"
            )
        else:
            response.headers["Content-Security-Policy"] = self.csp_policy
        
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = (
            "geolocation=(), microphone=(), camera=(), payment=(), usb=()"
        )
        response.headers["X-Permitted-Cross-Domain-Policies"] = "none"

        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"


    def _remove_sensitive_headers(self, response: Response) -> None:
        """Remueve headers que exponen informacion sensible del servidor.

        Args:
            response (Response): Respuesta HTTP.
        """
        sensitive_headers = [
            "Server",
            "X-Powered-By",
            "X-AspNet-Version",
            "X-AspNetMvc-Version"
        ]

        removed = []
        for header in sensitive_headers:
            if header in response.headers:
                response.headers.pop(header, None)
                removed.append(header)

__all__ = ["SecurityHeadersMiddleware"]
