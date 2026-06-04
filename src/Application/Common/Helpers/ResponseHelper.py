from typing import TypeVar, Generic, Type, Optional, Any, Dict
from datetime import datetime, timezone
import logging
from src.Application.Common.Config.FactoryConfiguration import (
    get_obtener_configuracion_sistema,
    get_obtener_configuracion_negocio
)
from src.Application.Common.Constants import INTERNAL_ERROR_MESSAGE

logger = logging.getLogger(__name__)

TRequest = TypeVar('TRequest')
TResponse = TypeVar('TResponse')

class ResponseHelper:
    """
    Helper para creacion y manejo de respuestas estandar ISO20022.

    Provee metodos para crear respuestas predeterminadas, establecer errores y manejar respuestas de forma uniforme.
    """

    @staticmethod
    async def add_crear_respuesta_default(
        request: TRequest,
        response_class: Type[TResponse],
        obj_config: Optional[Any] = None
    ) -> TResponse:
        """
        Crea una respuesta predeterminada con Header prellenado desde el request.

        Args:
            request (TRequest): Request con Header ISO20022.
            response_class (Type[TResponse]): Clase de la respuesta a crear.
            obj_config (Any, optional): Configuracion del sistema.

        Returns:
            TResponse: Respuesta con Header prellenado.
        """
        try:
            if obj_config is None:
                obj_config = get_obtener_configuracion_sistema()

            response = response_class()

            if hasattr(response, 'add_llenar_res_header'):
                response.add_llenar_res_header(request)

            return response

        except Exception as ex:
            logger.error(f"ResponseHelper.add_crear_respuesta_default ERROR: {str(ex)}")
            return response_class()

    @staticmethod
    async def add_establecer_respuesta_error(
        response: TResponse,
        str_codigo: str = "500",
        str_mensaje: str = INTERNAL_ERROR_MESSAGE,
        str_info_adicional: str = "",
        obj_config: Optional[Any] = None
    ) -> None:
        """
        Establece una respuesta de error en el objeto response.

        Args:
            response (TResponse): Objeto de respuesta a modificar.
            str_codigo (str): Codigo de error (por defecto "500").
            str_mensaje (str): Mensaje de error.
            str_info_adicional (str): Informacion adicional del error.
            obj_config (Any, optional): Configuracion del sistema.
        """
        try:
            if obj_config is None:
                obj_config = get_obtener_configuracion_sistema()

            if hasattr(response, 'add_establecer_codigo_error'):
                response.add_establecer_codigo_error(
                    str_codigo=str_codigo,
                    str_mensaje=str_mensaje,
                    str_info_adicional=str_info_adicional
                )

        except Exception as ex:
            logger.error(f"ResponseHelper.add_establecer_respuesta_error ERROR: {str(ex)}")

    @staticmethod
    async def add_establecer_respuesta_exito(
        response: TResponse,
        str_mensaje: str = "Operacion exitosa"
    ) -> None:
        """
        Establece una respuesta de exito en el objeto response.

        Args:
            response (TResponse): Objeto de respuesta a modificar.
            str_mensaje (str): Mensaje de exito (opcional).
        """
        try:
            if hasattr(response, 'add_establecer_codigo_exito'):
                response.add_establecer_codigo_exito(str_mensaje=str_mensaje)

        except Exception as ex:
            logger.error(f"ResponseHelper.add_establecer_respuesta_exito ERROR: {str(ex)}")

    @staticmethod
    def get_obtener_codigo_error_default(obj_config: Optional[Any] = None) -> Dict[str, str]:
        """
        Obtiene el codigo de error predeterminado desde la configuracion.

        Args:
            obj_config (Any, optional): Configuracion del sistema.

        Returns:
            dict: Diccionario con el codigo y mensaje de error predeterminado.
        """
        try:
            if obj_config is None:
                obj_config = get_obtener_configuracion_sistema()

            return {
                "str_codigo": "500",
                "str_mensaje": getattr(obj_config.obj_negocio, 'str_mensaje_error_default', INTERNAL_ERROR_MESSAGE)
            }

        except Exception:
            return {
                "str_codigo": "500",
                "str_mensaje": INTERNAL_ERROR_MESSAGE
            }
