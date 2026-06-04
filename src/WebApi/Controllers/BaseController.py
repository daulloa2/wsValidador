import logging
import traceback
from typing import Optional
from fastapi import Request, status
from fastapi.responses import JSONResponse
from ...Application.Common.MediaTr.Mediator import IMediator
from ...Application.Common.ISO20022 import ResException, ResBadRequestException

_MEDIA_TYPE_JSON = "application/json"


class BaseController:
    """
    Controlador base para todos los endpoints de API.

    Proporciona acceso lazy al Mediator, servicios comunes, y métodos
    de utilidad para logging y manejo de errores estandarizados.
    """

    def __init__(self):
        """
        Constructor base del controlador.

        No requiere parametros, usa lazy injection para servicios.
        """
        self._mediator: Optional[IMediator] = None
        self._logger = logging.getLogger(self.__class__.__name__)

    @property
    def mediator(self) -> IMediator:
        """
        Obtiene el Mediator con lazy injection.

        Returns:
            IMediator: Instancia del mediator.

        Raises:
            RuntimeError: Si el mediator no esta disponible.
        """
        if self._mediator is None:
            try:
                from src.Infrastructure.DependencyInjection import get_obtener_mediator
                self._mediator = get_obtener_mediator()
            except Exception as ex:
                raise RuntimeError(f"Mediator no disponible: {str(ex)}")

        return self._mediator

    def crear_respuesta_error_validacion(
        self,
        request: Request,
        mensaje: str
    ) -> JSONResponse:
        """
        Crea respuesta estandarizada para errores de validación.
        
        Args:
            request: Request de FastAPI
            mensaje: Mensaje de error descriptivo
            
        Returns:
            JSONResponse con error de validación
        """
        obj_response = ResBadRequestException(
            str_res_codigo="001",
            str_res_id_servidor="ValidationError",
            str_res_estado_transaccion="ERR",
            str_res_info_adicional=mensaje
        )
        
        request.state.pydantic_response = obj_response
        
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=obj_response.model_dump(mode='json'),
            media_type=_MEDIA_TYPE_JSON
        )

    def crear_respuesta_error_procesamiento(
        self,
        request: Request,
        mensaje: str
    ) -> JSONResponse:
        """
        Crea respuesta estandarizada para errores de procesamiento.
        NOTA: Devuelve 200 OK con código interno "001" para evitar interceptación de IIS.
        """
        obj_response = ResBadRequestException(
            str_res_codigo="001",
            str_res_id_servidor="ProcessingError",
            str_res_estado_transaccion="ERR",
            str_res_info_adicional=mensaje
        )

        request.state.pydantic_response = obj_response

        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=obj_response.model_dump(mode='json'),
            media_type=_MEDIA_TYPE_JSON
        )

    def crear_respuesta_error_interno(
        self,
        request: Request,
        exc: Exception = None
    ) -> JSONResponse:
        """
        Crea respuesta estandarizada para errores internos (500).
        """
        if exc:
            self._logger.error(f"Error interno no controlado: {str(exc)}")
            self._logger.error(f"Traceback completo:\n{traceback.format_exc()}")

        obj_response = ResException(
            str_res_codigo="500",
            str_res_id_servidor="Internal Server Error",
            str_res_estado_transaccion="ERR",
            str_res_info_adicional="Ocurrio un error inesperado durante el procesamiento"
        )

        request.state.pydantic_response = obj_response

        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=obj_response.model_dump(mode='json'),
            media_type=_MEDIA_TYPE_JSON
        )

    def log_error(
        self,
        command,
        error: Exception,
        str_request_id: Optional[str] = None,
        nivel: str = "warning"
    ):
        """
        Registra errores de forma estandarizada durante el procesamiento.
        """
        str_transaccion_id = getattr(command, 'str_id_transaccion', None) if command else None
        mensaje = f"Error procesando - Transaccion: {str_transaccion_id or 'N/A'}: {str(error)}"

        extra_info = {
            "str_transaccion_id": str_transaccion_id,
            "str_error": str(error),
            "str_request_id": str_request_id
        }

        if nivel == "error":
            self._logger.error(mensaje, extra=extra_info, exc_info=True)
        else:
            self._logger.warning(mensaje, extra=extra_info)
