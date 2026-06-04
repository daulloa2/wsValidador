"""Middleware para filtrar métodos HTTP permitidos."""

from typing import List
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
import logging


class MethodFilterMiddleware(BaseHTTPMiddleware):
    """
    Middleware que bloquea métodos HTTP no permitidos.
    
    A diferencia de CORSMiddleware que solo configura headers CORS,
    este middleware RECHAZA activamente peticiones con métodos no permitidos.
    """
    
    def __init__(self, app, allowed_methods: List[str], excluded_paths: List[str] = None):
        """
        Inicializa el middleware.
        
        Args:
            app: Aplicación FastAPI
            allowed_methods: Lista de métodos HTTP permitidos (ej: ["GET", "POST"])
            excluded_paths: Rutas que no aplican el filtro (ej: ["/docs", "/health"])
        """
        super().__init__(app)
        self.allowed_methods = [m.upper() for m in allowed_methods]
        self.excluded_paths = excluded_paths or []
        self.logger = logging.getLogger(__name__)
        self.logger.info(f"MethodFilterMiddleware inicializado - Métodos permitidos: {self.allowed_methods}")
    
    async def dispatch(self, request: Request, call_next):
        """
        Procesa cada petición HTTP.
        
        Args:
            request: Petición HTTP entrante
            call_next: Siguiente middleware en la cadena
            
        Returns:
            Response HTTP (error 405 si método no permitido, o respuesta normal)
        """
        # Excluir rutas específicas (docs, health, etc)
        if any(request.url.path.startswith(path) for path in self.excluded_paths):
            return await call_next(request)
        
        # Verificar si el método está permitido
        if request.method not in self.allowed_methods:
            self.logger.warning(
                f"Método HTTP no permitido bloqueado: {request.method} {request.url.path} "
                f"desde {request.client.host if request.client else 'unknown'}"
            )
            return JSONResponse(
                status_code=405,
                content={
                    "detail": f"Método {request.method} no permitido",
                    "allowed_methods": self.allowed_methods
                },
                headers={
                    "Allow": ", ".join(self.allowed_methods)
                }
            )
        
        # Método permitido - continuar con la petición
        return await call_next(request)
