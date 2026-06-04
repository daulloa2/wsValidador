from abc import ABC, abstractmethod
from typing import Any, Optional, Dict
from src.Domain.Constants import ConstantesValidacion

class SolicitudServicio:
    """DTO para solicitudes HTTP a servicios externos.

    Encapsula los datos necesarios para realizar una solicitud HTTP.
    """

    def __init__(
        self,
        str_url_servicio: str,
        str_tipo_metodo: str,
        obj_solicitud: Optional[Any] = None,
        dic_headers_adicionales: Optional[Dict[str, str]] = None,
        int_timeout_segundos: int = ConstantesValidacion.INT_TIMEOUT_HTTP_PREDETERMINADO
    ):
        """Inicializa una nueva solicitud HTTP.

        Args:
            str_url_servicio (str): URL del servicio HTTP.
            str_tipo_metodo (str): Metodo HTTP (GET, POST, etc.).
            obj_solicitud (Any, opcional): Cuerpo de la solicitud.
            dic_headers_adicionales (Dict[str, str], opcional): Encabezados adicionales.
            int_timeout_segundos (int, opcional): Tiempo maximo de espera en segundos.
        """
        self.str_url_servicio = str_url_servicio
        self.str_tipo_metodo = str_tipo_metodo.upper()
        self.obj_solicitud = obj_solicitud
        self.dic_headers_adicionales = dic_headers_adicionales or {}
        self.int_timeout_segundos = int_timeout_segundos


class IHttpService(ABC):
    """Define el contrato para servicios HTTP externos.

    Establece los metodos necesarios para la comunicacion HTTP generica con servicios externos.
    """

    @abstractmethod
    async def add_enviar_solicitud_client(
        self,
        obj_solicitud: SolicitudServicio,
        str_client_http: str
    ) -> Any:
        """Envia una solicitud HTTP a un servicio externo y espera respuesta.

        Args:
            obj_solicitud (SolicitudServicio): Solicitud con URL, metodo, body y headers.
            str_client_http (str): Nombre del cliente HTTP (para logging o telemetria).

        Returns:
            Any: Respuesta del servicio (deserializada como dict o modelo).

        Raises:
            HttpRequestException: Si falla la comunicacion HTTP.
            TimeoutException: Si excede el timeout configurado.
        """
        pass

    @abstractmethod
    async def add_enviar_solicitud_sin_respuesta(
        self,
        obj_solicitud: SolicitudServicio,
        str_client_http: str
    ) -> None:
        """Envia una solicitud HTTP sin esperar respuesta (fire-and-forget).

        Args:
            obj_solicitud (SolicitudServicio): Solicitud con URL, metodo, body y headers.
            str_client_http (str): Nombre del cliente HTTP (para logging).

        Returns:
            None: No espera respuesta.
        """
        pass
