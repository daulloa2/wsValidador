from __future__ import annotations
import logging
from typing import Dict, Type, Any, List, Optional, TypeVar, Generic, Callable, Awaitable
from abc import ABC, abstractmethod
import uuid
from datetime import datetime
from .Interfaces import IRequest, IResponse, IRequestHandler, INotification, INotificationHandler
from .TracingUtils import trace_async_function
from src.Domain.Exceptions import ErrorDominio

Logger = logging.getLogger(__name__)

TRequest = TypeVar('TRequest', bound=IRequest)
TResponse = TypeVar('TResponse', bound=IResponse) 
TNotification = TypeVar('TNotification', bound=INotification)

class IPipelineBehavior(Generic[TRequest, TResponse], ABC):
    """
    Interfaz para behaviors del pipeline de procesamiento.

    Permite interceptar y modificar el flujo de requests antes de llegar al handler.
    """

    @abstractmethod
    async def add_handle(
        self,
        obj_request: TRequest,
        obj_next_handler: 'RequestHandlerDelegate[TResponse]'
    ) -> TResponse:
        """
        Procesa el request en el pipeline de behaviors.

        Args:
            obj_request (TRequest): Request a procesar en el pipeline.
            obj_next_handler (RequestHandlerDelegate[TResponse]): Siguiente handler en la cadena de procesamiento.

        Returns:
            TResponse: Response procesada por el behavior.

        Raises:
            Exception: Si ocurre un error en el procesamiento del behavior.
        """
        pass

class RequestHandlerDelegate(Generic[TResponse]):
    """
    Delegado que representa el siguiente handler en el pipeline de procesamiento.

    Encapsula la función del handler para poder ser invocada en el pipeline.
    """

    def __init__(self, func_handler: Callable[[], Awaitable[TResponse]]):
        """
        Inicializa el delegado con la función del handler.

        Args:
            func_handler (Callable[[], Awaitable[TResponse]]): Función del handler a encapsular.
        """
        self._func_handler = func_handler

    async def __call__(self) -> TResponse:
        """
        Ejecuta la función del handler encapsulada.

        Returns:
            TResponse: Respuesta del handler ejecutado.
        """
        return await self._func_handler()

class IMediator(ABC):
    """
    Interfaz del Mediator que define el contrato para el patrón Mediator.

    Centraliza la comunicación entre componentes sin acoplarlos directamente.
    """

    @abstractmethod
    async def add_send(self, obj_request: IRequest[TResponse]) -> TResponse:
        """
        Envía un request a través del pipeline y obtiene la respuesta.

        Args:
            obj_request (IRequest[TResponse]): Request a enviar al Mediator.

        Returns:
            TResponse: Respuesta del handler correspondiente.

        Raises:
            ValueError: Si no existe handler para el request.
            Exception: Si ocurre un error en el procesamiento.
        """
        pass

    @abstractmethod
    async def add_publish(self, obj_notification: INotification) -> None:
        """
        Publica una notificación a todos los handlers registrados.

        Args:
            obj_notification (INotification): Notificación a publicar.

        Raises:
            Exception: Si ocurre un error publicando la notificación.
        """
        pass

class Mediator(IMediator):
    """
    Implementación concreta del Mediator que gestiona requests y notificaciones.

    Gestiona el registro de handlers y behaviors, ejecutando el pipeline completo para cada request con interceptores y validaciones.
    """

    def __init__(self):
        """
        Inicializa el Mediator con colecciones vacías.
        """
        self._dic_request_handlers: Dict[Type, IRequestHandler] = {}
        self._dic_notification_handlers: Dict[Type, List[INotificationHandler]] = {}
        self._lst_behaviors: List[IPipelineBehavior] = []
        self._logger = logging.getLogger(__name__)

    def add_register_handler(
        self, 
        obj_request_type: Type[TRequest], 
        obj_handler: IRequestHandler[TRequest, TResponse]
    ) -> None:
        """
        Registra un handler para un tipo específico de request.

        Args:
            obj_request_type (Type[TRequest]): Tipo de request que procesará el handler.
            obj_handler (IRequestHandler[TRequest, TResponse]): Handler que procesará los requests de este tipo.
        """
        self._dic_request_handlers[obj_request_type] = obj_handler
        self._logger.debug(
            f"Handler registrado: {obj_request_type.__name__} -> {obj_handler.__class__.__name__}"
        )

    def add_register_notification_handler(
        self, 
        obj_notification_type: Type[TNotification], 
        obj_handler: INotificationHandler[TNotification]
    ) -> None:
        """
        Registra un handler para un tipo específico de notificación.

        Args:
            obj_notification_type (Type[TNotification]): Tipo de notificación que procesará.
            obj_handler (INotificationHandler[TNotification]): Handler que procesará las notificaciones de este tipo.
        """
        if obj_notification_type not in self._dic_notification_handlers:
            self._dic_notification_handlers[obj_notification_type] = []

        self._dic_notification_handlers[obj_notification_type].append(obj_handler)
        self._logger.debug(
            f"Notification handler registrado: {obj_notification_type.__name__} -> {obj_handler.__class__.__name__}"
        )

    def add_behavior(self, obj_behavior: IPipelineBehavior) -> None:
        """
        Agrega un behavior al pipeline de procesamiento.

        Los behaviors se ejecutan en orden LIFO (último agregado, primero ejecutado) para permitir la interceptación en capas.

        Args:
            obj_behavior (IPipelineBehavior): Behavior a agregar al pipeline.
        """
        self._lst_behaviors.insert(0, obj_behavior)  # LIFO para intercepcion correcta
        self._logger.debug(f"Behavior agregado al pipeline: {obj_behavior.__class__.__name__}")

    @trace_async_function(str_span_name="Mediator.send")
    async def add_send(self, obj_request: IRequest[TResponse]) -> TResponse:
        """
        Envía un request a través del pipeline completo de behaviors y handler.

        Args:
            obj_request (IRequest[TResponse]): Request a procesar.

        Returns:
            TResponse: Respuesta del handler tras pasar por todos los behaviors.

        Raises:
            ValueError: Si no existe handler registrado para el tipo de request.
            Exception: Si ocurre un error en cualquier parte del pipeline.
        """
        obj_request_type = type(obj_request)

        if obj_request_type not in self._dic_request_handlers:
            str_error_msg = f"No hay handler registrado para {obj_request_type.__name__}"
            self._logger.error(str_error_msg)
            raise ValueError(str_error_msg)

        obj_handler = self._dic_request_handlers[obj_request_type]

        async def func_handler_final() -> TResponse:
            return await obj_handler.handle(obj_request)

        func_pipeline = func_handler_final

        for obj_behavior in self._lst_behaviors:
            func_current = func_pipeline

            async def func_create_behavior(
                obj_b: IPipelineBehavior = obj_behavior, 
                func_cf: Callable = func_current
            ) -> TResponse:
                obj_delegate = RequestHandlerDelegate(func_cf)
                return await obj_b.add_handle(obj_request, obj_delegate)

            func_pipeline = func_create_behavior

        try:
            self._logger.debug(
                f"Ejecutando pipeline para {obj_request_type.__name__}",
                extra={
                    "str_request_type": obj_request_type.__name__,
                    "str_handler": obj_handler.__class__.__name__,
                    "int_behaviors": len(self._lst_behaviors)
                }
            )
            return await func_pipeline()

        except ErrorDominio as exc_dominio:
            # Excepcion de negocio esperada - no se loguea como ERROR
            self._logger.info(
                f"Validación de negocio en pipeline: {obj_request_type.__name__} - {str(exc_dominio)}",
                extra={
                    "str_request_type": obj_request_type.__name__,
                    "str_validation_message": str(exc_dominio),
                    "str_error_code": getattr(exc_dominio, "str_codigo_error", None),
                    "str_flow_type": "BUSINESS_VALIDATION"
                }
            )
            raise

        except Exception as exc:
            # Excepcion tecnica - se loguea como ERROR
            self._logger.error(
                f"Error ejecutando pipeline para {obj_request_type.__name__}: {str(exc)}",
                extra={
                    "str_request_type": obj_request_type.__name__,
                    "str_error": str(exc)
                },
                exc_info=True
            )
            raise

    async def add_publish(self, obj_notification: INotification) -> None:
        """
        Publica una notificación a todos los handlers registrados de forma asíncrona.

        Args:
            obj_notification (INotification): Notificación a publicar.

        Raises:
            Exception: Si ocurre un error publicando a algún handler.
        """
        obj_notification_type = type(obj_notification)

        if obj_notification_type not in self._dic_notification_handlers:
            self._logger.debug(f"No hay handlers para la notificacion {obj_notification_type.__name__}")
            return

        lst_handlers = self._dic_notification_handlers[obj_notification_type]

        import asyncio
        lst_tasks = [obj_handler.add_handle(obj_notification) for obj_handler in lst_handlers]

        try:
            await asyncio.gather(*lst_tasks)
            self._logger.debug(
                f"Notificacion {obj_notification_type.__name__} publicada a {len(lst_handlers)} handlers"
            )
        except Exception as exc:
            self._logger.error(
                f"Error publicando notificacion {obj_notification_type.__name__}: {str(exc)}",
                exc_info=True
            )
            raise

    def get_dic_registered_handlers(self) -> Dict[str, str]:
        """
        Obtiene información de todos los handlers registrados.

        Returns:
            Dict[str, str]: Diccionario con request_type -> handler_type.
        """
        return {
            obj_request_type.__name__: obj_handler.__class__.__name__
            for obj_request_type, obj_handler in self._dic_request_handlers.items()
        }

    def get_lst_registered_behaviors(self) -> List[str]:
        """
        Obtiene la lista de behaviors registrados en orden de ejecución.

        Returns:
            List[str]: Lista de nombres de behaviors en orden LIFO.
        """
        return [obj_behavior.__class__.__name__ for obj_behavior in self._lst_behaviors]

    def get_int_total_handlers(self) -> int:
        """
        Obtiene el número total de handlers registrados.

        Returns:
            int: Cantidad total de handlers de requests.
        """
        return len(self._dic_request_handlers)

    def get_int_total_notification_handlers(self) -> int:
        """
        Obtiene el número total de handlers de notificaciones registrados.

        Returns:
            int: Cantidad total de handlers de notificaciones.
        """
        return sum(len(lst_handlers) for lst_handlers in self._dic_notification_handlers.values())

__all__ = [
    'IMediator',
    'Mediator', 
    'IPipelineBehavior',
    'RequestHandlerDelegate',
    'TRequest',
    'TResponse',
    'TNotification'
]
