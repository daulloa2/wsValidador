from typing import Dict
from enum import Enum

class HttpErrorType(str, Enum):
    """
    Enumeracion de tipos de error HTTP estandarizados.

    Proporciona una interfaz type-safe para los tipos de error que pueden ser retornados por la API.
    """
    BAD_REQUEST = "BadRequest"
    UNAUTHORIZED = "Unauthorized"
    FORBIDDEN = "Forbidden"
    NOT_FOUND = "NotFound"
    METHOD_NOT_ALLOWED = "MethodNotAllowed"
    CONFLICT = "Conflict"
    VALIDATION_ERROR = "ValidationError"
    INTERNAL_ERROR = "InternalError"
    SERVICE_UNAVAILABLE = "ServiceUnavailable"
    HTTP_ERROR = "HTTPError"


class HttpStatusCodes:
    """
    Constantes para codigos de estado HTTP comunmente utilizados.

    Centraliza los codigos de estado para evitar numeros magicos distribuidos por toda la aplicacion.
    """
    OK = 200
    CREATED = 201
    ACCEPTED = 202
    NO_CONTENT = 204

    BAD_REQUEST = 400
    UNAUTHORIZED = 401
    FORBIDDEN = 403
    NOT_FOUND = 404
    METHOD_NOT_ALLOWED = 405
    CONFLICT = 409
    VALIDATION_ERROR = 422

    INTERNAL_ERROR = 500
    SERVICE_UNAVAILABLE = 503


class HttpErrorMappings:
    """
    Servicio para mapear codigos de estado HTTP a tipos de error.

    Proporciona metodos para consultar el tipo de error y los mapeos disponibles.
    """

    dic_error_type_mapping: Dict[int, HttpErrorType] = {
        HttpStatusCodes.BAD_REQUEST: HttpErrorType.BAD_REQUEST,
        HttpStatusCodes.UNAUTHORIZED: HttpErrorType.UNAUTHORIZED,
        HttpStatusCodes.FORBIDDEN: HttpErrorType.FORBIDDEN,
        HttpStatusCodes.NOT_FOUND: HttpErrorType.NOT_FOUND,
        HttpStatusCodes.METHOD_NOT_ALLOWED: HttpErrorType.METHOD_NOT_ALLOWED,
        HttpStatusCodes.CONFLICT: HttpErrorType.CONFLICT,
        HttpStatusCodes.VALIDATION_ERROR: HttpErrorType.VALIDATION_ERROR,
        HttpStatusCodes.INTERNAL_ERROR: HttpErrorType.INTERNAL_ERROR,
        HttpStatusCodes.SERVICE_UNAVAILABLE: HttpErrorType.SERVICE_UNAVAILABLE,
    }

    @classmethod
    def get_error_type(cls, int_status_code: int) -> HttpErrorType:
        """
        Retorna el tipo de error correspondiente a un codigo de estado HTTP.

        Args:
            int_status_code (int): Codigo de estado HTTP.

        Returns:
            HttpErrorType: Tipo de error correspondiente o HTTP_ERROR por defecto.
        """
        return cls.dic_error_type_mapping.get(int_status_code, HttpErrorType.HTTP_ERROR)

    @classmethod
    def get_all_mappings(cls) -> Dict[int, HttpErrorType]:
        """
        Retorna todos los mapeos de codigos de error disponibles.

        Returns:
            dict: Diccionario con los mapeos de codigos de error.
        """
        return cls.dic_error_type_mapping.copy()

    @classmethod
    def get_bln_is_client_error(cls, int_status_code: int) -> bool:
        """
        Retorna si el codigo de estado representa un error del cliente.

        Args:
            int_status_code (int): Codigo de estado HTTP.

        Returns:
            bool: Verdadero si el codigo es un error del cliente.
        """
        return 400 <= int_status_code < 500

    @classmethod
    def get_bln_is_server_error(cls, int_status_code: int) -> bool:
        """
        Retorna si el codigo de estado representa un error del servidor.

        Args:
            int_status_code (int): Codigo de estado HTTP.

        Returns:
            bool: Verdadero si el codigo es un error del servidor.
        """
        return 500 <= int_status_code < 600

# Constantes adicionales para uso comun
DEFAULT_ERROR_MESSAGE = "Ha ocurrido un error procesando la solicitud"
VALIDATION_ERROR_MESSAGE = "Los datos proporcionados no son validos"
INTERNAL_ERROR_MESSAGE = "Error interno del servidor"
SERVICE_UNAVAILABLE_MESSAGE = "El servicio no esta disponible temporalmente"

VALIDATION_ERROR_REQUEST_MESSAGE = "Error de validacion en los datos enviados"

ATTR_ERROR_TYPE = "error.type"
ATTR_HTTP_STATUS_CODE = "http.status_code"
ATTR_ERROR_MESSAGE = "error.message"

ISO_MSG_BAD_REQUEST = "Bad Request"
ISO_MSG_INTERNAL_SERVER_ERROR = "Internal Server Error"
ISO_MSG_SUCCESS = "Transaccion procesada exitosamente"

APP_STARTUP_MESSAGE = "Iniciando aplicacion v{version}"
APP_STARTUP_SUCCESS_MESSAGE = "Aplicacion iniciada correctamente"
APP_SHUTDOWN_MESSAGE = "Cerrando aplicacion"
APP_SHUTDOWN_SUCCESS_MESSAGE = "Recursos limpiados correctamente"
APP_STARTUP_ERROR_MESSAGE = "Error durante startup: {error}"
APP_SHUTDOWN_ERROR_MESSAGE = "Error durante shutdown: {error}"

APP_DESCRIPTION = "Microservicio para validacion de documentos con IA siguiendo arquitectura hexagonal"
