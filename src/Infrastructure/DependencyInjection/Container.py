"""
Container de inyeccion de dependencias para gestion centralizada de servicios.

Este modulo implementa un contenedor DI con soporte para ciclo de vida, inicializacion asincrona y limpieza.
"""

from typing import Dict, Any, Callable, TypeVar, Type, Optional
from abc import ABC, abstractmethod
import logging
from contextlib import asynccontextmanager
import asyncio

T = TypeVar('T')


class ILifecycleManager(ABC):
    """
    Interfaz para gestion del ciclo de vida de servicios.
    """

    @abstractmethod
    async def add_inicializar(self) -> None:
        """
        Inicializa el servicio.
        """
        pass

    @abstractmethod
    async def add_finalizar(self) -> None:
        """
        Finaliza y limpia recursos del servicio.
        """
        pass


class ServiceDefinition:
    """
    Definicion de un servicio en el container.

    Args:
        factory (Callable): Funcion que crea la instancia del servicio.
        singleton (bool): Indica si el servicio es singleton.
        requires_async_init (bool): Indica si requiere inicializacion asincrona.
    """

    def __init__(
        self, 
        factory: Callable[[], Any],
        singleton: bool = True,
        requires_async_init: bool = False
    ):
        """
        Inicializa la definicion del servicio.

        Args:
            factory (Callable): Funcion que crea la instancia del servicio.
            singleton (bool): Indica si el servicio es singleton.
            requires_async_init (bool): Indica si requiere inicializacion asincrona.
        """
        self.factory = factory
        self.singleton = singleton
        self.requires_async_init = requires_async_init
        self.instance: Optional[Any] = None
        self.is_initialized = False


class DIContainer:
    """
    Container de Dependency Injection que gestiona el ciclo de vida de servicios.

    Caracteristicas:
        - Gestion centralizada de dependencias.
        - Permite testing con servicios reales configurados para test.
        - Control explicito de inicializacion y limpieza.
        - Soporte para servicios sincronos y asincronos.

    Args:
        str_environment (str): Entorno de ejecucion (ej. "production").
    """

    def __init__(self, str_environment: str = "production"):
        """
        Inicializa el container con el entorno especificado.

        Args:
            str_environment (str): Entorno de ejecucion (ej. "production").
        """
        self.str_environment = str_environment
        self.dic_services: Dict[str, ServiceDefinition] = {}
        self.dic_instances: Dict[str, Any] = {}
        self.bln_initialized = False
        self._logger = logging.getLogger(__name__)

    def add_registrar_servicio(
        self,
        str_key: str,
        factory: Callable[[], T],
        bln_singleton: bool = True,
        bln_requires_async_init: bool = False
    ) -> None:
        """
        Registra un servicio en el container.

        Args:
            str_key (str): Clave unica del servicio.
            factory (Callable): Funcion que crea la instancia del servicio.
            bln_singleton (bool): Indica si debe ser singleton.
            bln_requires_async_init (bool): Indica si requiere inicializacion asincrona.
        """
        if str_key in self.dic_services:
            self._logger.warning(f"Servicio {str_key} ya registrado, sobrescribiendo")
        
        self.dic_services[str_key] = ServiceDefinition(
            factory=factory,
            singleton=bln_singleton,
            requires_async_init=bln_requires_async_init
        )
        
    
    def get_obtener_servicio(self, str_key: str) -> Any:
        """
        Obtiene una instancia del servicio solicitado.

        Args:
            str_key (str): Clave del servicio.

        Returns:
            Any: Instancia del servicio.

        Raises:
            KeyError: Si el servicio no esta registrado.
            RuntimeError: Si el servicio requiere inicializacion asincrona.
        """
        if str_key not in self.dic_services:
            raise KeyError(f"Servicio no registrado: {str_key}")
        
        obj_definition = self.dic_services[str_key]
        
        # Verificar si requiere inicialización asíncrona
        if obj_definition.requires_async_init and not obj_definition.is_initialized:
            raise RuntimeError(
                f"Servicio {str_key} requiere inicialización asíncrona. "
                f"Use add_inicializar_servicios() primero."
            )
        
        # Si es singleton y ya existe, retornar instancia existente
        if obj_definition.singleton and obj_definition.instance is not None:
            return obj_definition.instance
        
        # Crear nueva instancia
        try:
            obj_instance = obj_definition.factory()
            
            # Guardar si es singleton
            if obj_definition.singleton:
                obj_definition.instance = obj_instance
            
            return obj_instance
            
        except Exception as e:
            self._logger.error(f"Error creando instancia de {str_key}: {str(e)}")
            raise
    
    async def add_inicializar_servicios(self) -> None:
        """
        Inicializa todos los servicios que requieren inicializacion asincrona.
        """
        if self.bln_initialized:
            self._logger.warning("Container ya inicializado")
            return
        
        
        for str_key, obj_definition in self.dic_services.items():
            if obj_definition.requires_async_init:
                await self._initialize_single_service(str_key, obj_definition)
        
        self.bln_initialized = True
    
    async def _initialize_single_service(self, str_key: str, obj_definition) -> None:
        """
        Inicializa un servicio individual que requiere inicializacion asincrona.

        Args:
            str_key (str): Clave del servicio.
            obj_definition: Definicion del servicio.

        Raises:
            Exception: Si hay error critico en inicializacion.
        """
        try:
            
            # Crear instancia si no existe
            if obj_definition.instance is None:
                result = obj_definition.factory()
                # Si la factory es async, esperarla
                if asyncio.iscoroutine(result):
                    obj_definition.instance = await result
                else:
                    obj_definition.instance = result
            
            # Inicializar si implementa ILifecycleManager
            obj_instance = obj_definition.instance
            if isinstance(obj_instance, ILifecycleManager):
                await self._initialize_lifecycle_manager(str_key, obj_instance)
            
            obj_definition.is_initialized = True
            
        except Exception as e:
            self._logger.error(f"Error inicializando {str_key}: {str(e)}")
            raise
    
    async def _initialize_lifecycle_manager(self, str_key: str, obj_instance: ILifecycleManager) -> None:
        """
        Inicializa un servicio que implementa ILifecycleManager.

        Args:
            str_key (str): Clave del servicio.
            obj_instance (ILifecycleManager): Instancia del servicio.
        """
        try:
            await obj_instance.add_inicializar()
        except (ConnectionError, TimeoutError) as e:
            # Permitir que servicios opcionales fallen gracefully (ej: Redis)
            self._logger.warning(f"Servicio {str_key} no disponible: {str(e)}")
    
    async def add_finalizar_servicios(self) -> None:
        """
        Finaliza y limpia todos los servicios registrados.
        """
        if not self.bln_initialized:
            return
        
        
        for str_key, obj_definition in self.dic_services.items():
            if obj_definition.instance is not None:
                try:
                    # Finalizar si implementa ILifecycleManager
                    if isinstance(obj_definition.instance, ILifecycleManager):
                        await obj_definition.instance.add_finalizar()
                    
                    obj_definition.instance = None
                    obj_definition.is_initialized = False
                    
                except Exception as e:
                    self._logger.error(f"Error finalizando {str_key}: {str(e)}")
        
        self.bln_initialized = False
    
    def get_limpiar_servicios(self) -> None:
        """
        Limpia todas las instancias sin finalizacion asincrona.

        Util para testing rapido.
        """
        for obj_definition in self.dic_services.values():
            obj_definition.instance = None
            obj_definition.is_initialized = False
        
        self.bln_initialized = False
    
    @asynccontextmanager
    async def get_servicio_context(self, str_key: str):
        """
        Context manager para usar un servicio garantizando su limpieza.

        Args:
            str_key (str): Clave del servicio.

        Yields:
            Any: Instancia del servicio.
        """
        obj_servicio = self.get_obtener_servicio(str_key)
        try:
            yield obj_servicio
        finally:
            # Cleanup específico si es necesario
            if isinstance(obj_servicio, ILifecycleManager):
                try:
                    await obj_servicio.add_finalizar()
                except Exception as e:
                    self._logger.warning(f"Error en cleanup de {str_key}: {str(e)}")
    
    def get_info_servicios(self) -> Dict[str, Dict[str, Any]]:
        """
        Obtiene informacion sobre todos los servicios registrados.

        Returns:
            Dict[str, Dict[str, Any]]: Informacion de los servicios.
        """
        dic_info = {}
        
        for str_key, obj_definition in self.dic_services.items():
            dic_info[str_key] = {
                "singleton": obj_definition.singleton,
                "requires_async_init": obj_definition.requires_async_init,
                "is_initialized": obj_definition.is_initialized,
                "has_instance": obj_definition.instance is not None,
                "instance_type": type(obj_definition.instance).__name__ if obj_definition.instance else None
            }
        
        return dic_info
    
    def get_esta_inicializado(self) -> bool:
        """
        Verifica si el container esta completamente inicializado.

        Returns:
            bool: True si esta inicializado.
        """
        return self.bln_initialized


# Instance global del container principal
# (Solo una variable global, reemplaza las 10+ actuales)
_main_container: Optional[DIContainer] = None


def get_obtener_container() -> DIContainer:
    """
    Obtiene el container principal de la aplicacion.
    
    IMPORTANTE: Usa APP_ENV (igual que Config.py) para consistencia.
    - Jenkins inyecta: -e APP_ENV=production o -e APP_ENV=development
    - Default: 'development' (consistente con Config.py)

    Returns:
        DIContainer: Container principal.
    """
    global _main_container
    if _main_container is None:
        import os
        # Usar APP_ENV (igual que Config.py) en lugar de ENVIRONMENT
        str_environment = os.getenv("APP_ENV", "development")
        _main_container = DIContainer(str_environment)
    return _main_container


def get_crear_test_container() -> DIContainer:
    """
    Crea un container especifico para testing.

    Returns:
        DIContainer: Container para testing.
    """
    return DIContainer("test")
