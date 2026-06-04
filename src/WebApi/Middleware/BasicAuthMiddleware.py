import os
import logging
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from datetime import datetime
from src.Application.Common.ISO20022 import ResArgumentException

obj_logger = logging.getLogger("BasicAuthMiddleware")

class BasicAuthMiddleware(BaseHTTPMiddleware):
    """Middleware para autenticacion basica mediante el header Authorization-Mego.

    Valida que el token en el header coincida con el configurado en las variables de entorno.
    """

    def __init__(self, app):
        """Inicializa el middleware de autenticacion.

        Args:
            app: Aplicacion FastAPI.
        """
        super().__init__(app)

        self._str_basic_auth_sistema = os.getenv("BASIC_AUTH_SISTEMA", "")

        if not self._str_basic_auth_sistema:
            obj_logger.warning(
                "BASIC_AUTH_SISTEMA no configurado en .env - Autenticacion deshabilitada"
            )

        # Rutas excluidas de autenticación
        self._lst_rutas_excluidas = [
            "/health", 
            "/metrics", 
            "/docs", 
            "/redoc", 
            "/openapi.json"
        ]

    async def dispatch(self, request: Request, call_next):
        """Intercepta todas las peticiones HTTP para validar autenticacion.

        Args:
            request (Request): Peticion HTTP entrante.
            call_next (Callable): Siguiente handler en la cadena.

        Returns:
            Response: Respuesta HTTP (continua si autenticacion valida, error 401 si invalida).
        """
        # Log de entrada para debugging
        
        if self._get_es_ruta_excluida(request.url.path):
            return await call_next(request)

        if not self._str_basic_auth_sistema:
            return await call_next(request)

        str_auth_header = request.headers.get("Authorization-Mego", "")

        if not str_auth_header or not str_auth_header.startswith("Auth-Mego "):
            obj_logger.warning(
                f"Autenticacion fallida: Header Authorization-Mego ausente o formato invalido - Path: {request.url.path}"
            )
            return self._get_crear_respuesta_error(
                str_info_adicional="No autorizado - Header Authorization-Mego requerido con formato: Auth-Mego <token>",
                int_status_code=401,
                str_id_servidor="Unauthorized"
            )

        if str_auth_header != self._str_basic_auth_sistema:
            obj_logger.warning(
                f"Autenticacion fallida: Token invalido - Path: {request.url.path}"
            )
            return self._get_crear_respuesta_error(
                str_info_adicional="Credenciales incorrectas",
                int_status_code=401,
                str_id_servidor="Unauthorized"
            )

        return await call_next(request)

    def _get_es_ruta_excluida(self, str_ruta: str) -> bool:
        """Verifica si una ruta esta excluida de autenticacion.

        Args:
            str_ruta (str): Ruta de la peticion.

        Returns:
            bool: True si la ruta esta excluida.
        """
        return any(str_ruta.startswith(str_exc) for str_exc in self._lst_rutas_excluidas)

    def _get_crear_respuesta_error(
        self,
        str_info_adicional: str,
        int_status_code: int,
        str_id_servidor: str
    ) -> JSONResponse:
        """Crea una respuesta de error estandarizada.

        Args:
            str_info_adicional (str): Mensaje descriptivo del error.
            int_status_code (int): Codigo HTTP del error.
            str_id_servidor (str): Identificador del servidor o tipo de error.

        Returns:
            JSONResponse: Respuesta JSON con estructura de error.
        """
        obj_respuesta = ResArgumentException(
            dt_res_fecha_msj_crea=datetime.now(),
            str_res_estado_transaccion="ERR",
            str_res_codigo=str(int_status_code),
            str_res_id_servidor=str_id_servidor,
            str_res_info_adicional=str_info_adicional
        )

        return JSONResponse(
            status_code=int_status_code,
            content=obj_respuesta.model_dump(mode='json'),
            media_type="application/json; charset=UTF-8"
        )
