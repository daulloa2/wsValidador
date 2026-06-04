from abc import ABC, abstractmethod
from typing import TypeVar, Generic, Any, Type, Optional
import uuid
from datetime import datetime

TResponse = TypeVar('TResponse')
TRequest = TypeVar('TRequest', bound='IRequest')
class IResponse(ABC):
    """
    Interface base para todas las respuestas.

    Permite consultar y actualizar campos estandar de respuesta.
    """

    def __init__(self):
        self.str_response_id: str = str(uuid.uuid4())
        self.dtt_timestamp: datetime = datetime.now()
        self.bln_success: bool = True
        self.str_error_message: Optional[str] = None


class IRequest(Generic[TResponse], ABC):
    """
    Interface base para todas las peticiones.

    Permite consultar el tipo de respuesta esperado.
    """

    def __init__(self):
        self.str_request_id: str = str(uuid.uuid4())
        self.dtt_timestamp: datetime = datetime.now()
        self.str_correlation_id: Optional[str] = None
        self.str_user_id: Optional[str] = None
        self.str_trace_id: Optional[str] = None

    def get_response_type(self) -> Type[TResponse]:
        """
        Obtiene el tipo de respuesta esperado para este request.

        Returns:
            Type[TResponse]: Tipo de respuesta esperado.
        """
        return self.__orig_class__.__args__[0] if hasattr(self, '__orig_class__') else Any


class IRequestHandler(Generic[TRequest, TResponse], ABC):
    """
    Interface base para todos los handlers.

    Define la estructura que debe implementar cualquier handler.
    """

    @abstractmethod
    async def handle(self, request: TRequest) -> TResponse:
        """
        Maneja la peticion y retorna la respuesta.

        Args:
            request (TRequest): Peticion a procesar.

        Returns:
            TResponse: Respuesta procesada.

        Raises:
            Exception: Si ocurre un error durante el procesamiento.
        """
        pass

    def get_request_type(self) -> Type[TRequest]:
        """
        Obtiene el tipo de request que maneja este handler.

        Returns:
            Type[TRequest]: Tipo de request que maneja.
        """
        return self.__orig_class__.__args__[0] if hasattr(self, '__orig_class__') else Any

    def get_response_type(self) -> Type[TResponse]:
        """
        Obtiene el tipo de response que retorna este handler.

        Returns:
            Type[TResponse]: Tipo de response que retorna.
        """
        return self.__orig_class__.__args__[1] if hasattr(self, '__orig_class__') else Any


class INotification(ABC):
    """
    Interface base para notificaciones.

    Para eventos que no requieren respuesta.
    """

    def __init__(self):
        self.notification_id: str = str(uuid.uuid4())
        self.timestamp: datetime = datetime.now()


class INotificationHandler(Generic[TRequest], ABC):
    """
    Interface base para handlers de notificaciones.

    Define la estructura que debe implementar cualquier handler de notificaciones.
    """

    @abstractmethod
    async def handle(self, notification: TRequest) -> None:
        """
        Maneja la notificacion.

        Args:
            notification (TRequest): Notificacion a procesar.
        """
        pass
