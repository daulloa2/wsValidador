import logging
from typing import Type, Dict, Any, List, Optional
from functools import lru_cache
from src.Application.Common.MediaTr import IMediator, Mediator, IRequestHandler, IRequest, IResponse
from src.Application.Common.MediaTr.Behaviors import (
    LoggingBehavior,
    TracingBehavior, 
    ValidationBehavior,
    PerformanceBehavior,
    SecurityBehavior
)

Logger = logging.getLogger(__name__)

class HandlerRegistration:
    """
    Registro de un handler con sus tipos de request y response.

    Facilita el registro automatico en el Mediator.
    """

    def __init__(
        self, 
        request_type: Type[IRequest],
        response_type: Type[IResponse], 
        handler_factory,
        handler_dependencies: Dict[str, Any] = None
    ):
        self.request_type = request_type
        self.response_type = response_type
        self.handler_factory = handler_factory
        self.handler_dependencies = handler_dependencies or {}

class MediatrFactory:
    """
    Factory para crear y configurar el Mediator con handlers registrados.

    Permite consultar y actualizar el registro de handlers y dependencias.
    """

    def __init__(self):
        self._logger = logging.getLogger(__name__)
        self.lst_handler_registrations: List[HandlerRegistration] = []
        self.dic_dependency_resolver: Dict[str, Any] = {}

    def add_register_dependency(self, str_name: str, obj_instance: Any) -> None:
        """
        Registra una dependencia para inyeccion en handlers.

        Args:
            str_name (str): Nombre de la dependencia.
            obj_instance (Any): Instancia de la dependencia.
        """
        self.dic_dependency_resolver[str_name] = obj_instance
        self._logger.debug(f"Dependencia registrada: {str_name}")

    def add_register_handler(
        self,
        obj_request_type: Type[IRequest],
        obj_response_type: Type[IResponse],
        fnc_handler_factory,
        lst_dependencies: List[str] = None
    ) -> None:
        """
        Registra un handler con sus tipos y dependencias.

        Args:
            obj_request_type (Type[IRequest]): Tipo del request.
            obj_response_type (Type[IResponse]): Tipo del response.
            fnc_handler_factory: Funcion o clase factory del handler.
            lst_dependencies (List[str], optional): Lista de dependencias requeridas.

        Raises:
            ValueError: Si alguna dependencia no esta registrada.
        """
        dic_handler_deps = {}
        if lst_dependencies:
            for str_dep_name in lst_dependencies:
                if str_dep_name not in self.dic_dependency_resolver:
                    raise ValueError(f"Dependencia no registrada: {str_dep_name}")
                dic_handler_deps[str_dep_name] = self.dic_dependency_resolver[str_dep_name]
        obj_registration = HandlerRegistration(
            request_type=obj_request_type,
            response_type=obj_response_type,
            handler_factory=fnc_handler_factory,
            handler_dependencies=dic_handler_deps
        )
        self.lst_handler_registrations.append(obj_registration)
        self._logger.debug(f"Handler registrado: {obj_request_type.__name__} -> {fnc_handler_factory.__name__}")

    def get_create_mediator(self) -> IMediator:
        """
        Crea un Mediator configurado con handlers y behaviors registrados.

        Returns:
            IMediator: Instancia configurada del Mediator.
        """
        obj_mediator = Mediator()
        self._add_default_behaviors(obj_mediator)
        for obj_registration in self.lst_handler_registrations:
            obj_handler_instance = self._get_create_handler_instance(obj_registration)
            obj_mediator.add_register_handler(obj_registration.request_type, obj_handler_instance)
        self._logger.debug(f"Mediator creado con {len(self.lst_handler_registrations)} handlers registrados")
        return obj_mediator

    def _add_default_behaviors(self, obj_mediator: Mediator) -> None:
        """
        Agrega behaviors por defecto al Mediator.

        Args:
            obj_mediator (Mediator): Instancia del Mediator.
        """
        obj_mediator.add_behavior(LoggingBehavior())
        obj_mediator.add_behavior(TracingBehavior())
        obj_mediator.add_behavior(ValidationBehavior())
        obj_mediator.add_behavior(PerformanceBehavior())
        obj_mediator.add_behavior(SecurityBehavior())
        self._logger.debug("Behaviors por defecto agregados al Mediator")

    def _get_create_handler_instance(self, obj_registration: HandlerRegistration) -> IRequestHandler:
        """
        Crea una instancia del handler con sus dependencias.

        Args:
            obj_registration (HandlerRegistration): Registro del handler.

        Returns:
            IRequestHandler: Instancia del handler.

        Raises:
            Exception: Si ocurre un error al crear el handler.
        """
        try:
            if hasattr(obj_registration.handler_factory, '__init__'):
                import inspect
                sig = inspect.signature(obj_registration.handler_factory.__init__)
                lst_params = list(sig.parameters.keys())[1:]
                lst_args = self._resolver_dependencias_handler(lst_params, obj_registration)
                return obj_registration.handler_factory(*lst_args)
            else:
                return obj_registration.handler_factory(**obj_registration.handler_dependencies)
        except Exception as obj_exc:
            self._logger.error(f"Error creando handler {obj_registration.handler_factory.__name__}: {str(obj_exc)}")
            raise

    def _resolver_dependencias_handler(self, lst_params: list, obj_registration: HandlerRegistration) -> list:
        """
        Resuelve las dependencias para un handler dado sus parámetros.

        Args:
            lst_params (list): Lista de nombres de parámetros del handler.
            obj_registration (HandlerRegistration): Registro del handler con dependencias.

        Returns:
            list: Lista de dependencias resueltas en orden.
        """
        lst_args = []
        for str_param in lst_params:
            obj_dependency = self._resolver_dependencia_individual(str_param, obj_registration)
            if obj_dependency is not None:
                lst_args.append(obj_dependency)
        return lst_args

    def _resolver_dependencia_individual(self, str_param: str, obj_registration: HandlerRegistration):
        """
        Resuelve una dependencia individual buscando en handler_dependencies y dic_dependency_resolver.

        Args:
            str_param (str): Nombre del parámetro a resolver.
            obj_registration (HandlerRegistration): Registro del handler.

        Returns:
            Dependencia resuelta o None si no se encuentra.
        """
        str_handler_name = obj_registration.handler_factory.__name__

        if str_param in obj_registration.handler_dependencies:
            obj_dependency = obj_registration.handler_dependencies[str_param]
            if callable(obj_dependency):
                obj_dependency = obj_dependency()
            self._logger.debug(f"Handler {str_handler_name} - param '{str_param}' <- {type(obj_dependency).__name__}")
            return obj_dependency

        if str_param in self.dic_dependency_resolver:
            obj_dependency = self.dic_dependency_resolver[str_param]
            if callable(obj_dependency):
                obj_dependency = obj_dependency()
            self._logger.debug(f"Handler {str_handler_name} - param '{str_param}' <- {type(obj_dependency).__name__}")
            return obj_dependency

        self._logger.warning(f"Dependencia no encontrada para {str_param} en {str_handler_name}")
        return None

    def get_registered_handlers_info(self) -> Dict[str, str]:
        """
        Obtiene informacion de los handlers registrados.

        Returns:
            Dict[str, str]: Diccionario con informacion de handlers.
        """
        return {
            obj_reg.request_type.__name__: obj_reg.handler_factory.__name__
            for obj_reg in self.lst_handler_registrations
        }

# Factory global singleton
_mediatr_factory: Optional[MediatrFactory] = None

@lru_cache()
def get_mediatr_factory() -> MediatrFactory:
    """
    Obtiene la instancia singleton del MediatrFactory.

    Returns:
        MediatrFactory: Instancia configurada del MediatrFactory.
    """
    global _mediatr_factory
    if _mediatr_factory is None:
        _mediatr_factory = MediatrFactory()
    return _mediatr_factory

def _register_default_handlers(factory: MediatrFactory) -> None:
    """
    Registra handlers por defecto siguiendo el patron CQRS.

    Args:
        factory (MediatrFactory): Factory donde registrar los handlers.
    """
    try:
        from src.Application.Features.DeteccionFirmaManuscrita import (
            DeteccionFirmaManuscritaCommand,
            ResDeteccionFirmaManuscrita,
            DeteccionFirmaManuscritaCommandHandler
        )

        factory.register_handler(
            request_type=DeteccionFirmaManuscritaCommand,
            response_type=ResDeteccionFirmaManuscrita,
            handler_factory=DeteccionFirmaManuscritaCommandHandler,
            dependencies=[
                "AnalisisDocumentoService",
                "detector_firmas", 
                "procesador_documentos"
            ]
        )
    except ImportError as e:
        logging.warning(f"No se pudo registrar handler de deteccion: {e}")

    Logger.info("Handlers CQRS por defecto registrados en MediatrFactory")

def create_configured_mediator(dependencies: Dict[str, Any]) -> IMediator:
    """
    Crea un Mediator configurado con dependencias y handlers.

    Args:
        dependencies (Dict[str, Any]): Dependencias necesarias para el Mediator.

    Returns:
        IMediator: Mediator configurado.
    """
    factory = get_mediatr_factory()
    for name, instance in dependencies.items():
        factory.register_dependency(name, instance)
    _register_default_handlers(factory)
    mediator = factory.create_mediator()
    Logger.info("Mediator configurado creado exitosamente")
    return mediator
