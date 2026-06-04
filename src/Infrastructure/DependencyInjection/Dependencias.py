"""
Modulo para gestion centralizada de dependencias y acceso a servicios DI.

Implementa inicializacion, cierre y acceso a servicios del container DI.
"""

from contextlib import asynccontextmanager
from typing import AsyncGenerator, Optional
import logging

from src.Infrastructure.DependencyInjection.Container import DIContainer
from src.Infrastructure.DependencyInjection.Configurator import (
    add_configurar_servicios_produccion,
    add_configurar_servicios_test
)

# Logger
obj_logger = logging.getLogger(__name__)

# Container global para la aplicacion
_obj_container: Optional[DIContainer] = None


def get_obtener_container() -> DIContainer:
    """
    Obtiene el container DI global de la aplicacion.

    Returns:
        DIContainer: El container de dependencias configurado.

    Raises:
        RuntimeError: Si el container no ha sido inicializado.
    """
    global _obj_container
    
    if _obj_container is None:
        raise RuntimeError("Container DI no inicializado. Llama a add_inicializar_container() primero.")
    
    return _obj_container


async def add_inicializar_container(bln_test_mode: bool = False) -> None:
    """
    Inicializa el container DI con todos los servicios.

    Args:
        bln_test_mode (bool): Si es True, configura servicios para testing.
    """
    global _obj_container
    
    if _obj_container is not None:
        obj_logger.warning("Container DI ya estaba inicializado. Cerrando Container anterior.")
        await add_cerrar_container()
    
    try:
        # Crear nuevo Container
        _obj_container = DIContainer()
        
        # Configurar Services según el modo
        if bln_test_mode:
            add_configurar_servicios_test(_obj_container)
        else:
            add_configurar_servicios_produccion(_obj_container)
        
        # Inicializar Services asincrónicos
        await _obj_container.add_inicializar_servicios()
        
        
    except Exception as e:
        obj_logger.error(f"Error inicializando Container DI: {e}")
        _obj_container = None
        raise


async def add_cerrar_container() -> None:
    """
    Cierra el container DI y limpia recursos.
    """
    global _obj_container
    
    if _obj_container is not None:
        try:
            await _obj_container.add_finalizar_servicios()
            _obj_container = None
        except Exception as e:
            obj_logger.error(f"Error cerrando Container DI: {e}")
            _obj_container = None
            raise


@asynccontextmanager
async def get_obtener_context_manager_container(bln_test_mode: bool = False) -> AsyncGenerator[DIContainer, None]:
    """
    Context manager para usar el container DI con limpieza automatica.

    Args:
        bln_test_mode (bool): Si es True, configura servicios para testing.

    Yields:
        DIContainer: Container configurado e inicializado.
    """
    await add_inicializar_container(bln_test_mode)
    try:
        yield get_obtener_container()
    finally:
        await add_cerrar_container()


# Funciones de conveniencia para obtener servicios especificos
def get_obtener_servicio_cache():
    """
    Obtiene el servicio de cache Redis.
    """
    return get_obtener_container().get_obtener_servicio("cache_redis")


def get_obtener_detector_firmas():
    """
    Obtiene el detector de firmas.
    """
    return get_obtener_container().get_obtener_servicio("detector_firmas")


def get_obtener_procesador_documentos():
    """
    Obtiene el procesador de documentos.
    """
    return get_obtener_container().get_obtener_servicio("procesador_documentos")


def get_obtener_servicio_deteccion_firmas():
    """
    Obtiene el servicio de deteccion de firmas.
    """
    return get_obtener_container().get_obtener_servicio("DeteccionFirmasService")


def get_obtener_servicio_analisis_documento():
    """
    Obtiene el servicio de analisis de documento.
    """
    return get_obtener_container().get_obtener_servicio("AnalisisDocumentoService")


def get_obtener_auth_service():
    """
    Obtiene el servicio de autenticacion.
    """
    return get_obtener_container().get_obtener_servicio("AuthService")


def get_obtener_jwt_handler():
    """
    Obtiene el JWT handler.
    """
    return get_obtener_container().get_obtener_servicio("JwtHandler")


def get_obtener_password_handler():
    """
    Obtiene el password handler.
    """
    return get_obtener_container().get_obtener_servicio("PasswordHandler")


def get_obtener_mediator():
    """
    Obtiene el Mediator.
    """
    return get_obtener_container().get_obtener_servicio("Mediator")


def get_obtener_configuracion_sistema():
    """
    Obtiene la configuracion del sistema.
    """
    return get_obtener_container().get_obtener_servicio("configuracion_sistema")


def get_obtener_configuracion_negocio():
    """
    Obtiene la configuracion de negocio.
    """
    return get_obtener_container().get_obtener_servicio("configuracion_negocio")


def get_obtener_telemetria_service():
    """
    Obtiene el servicio de telemetria.
    """
    return get_obtener_container().get_obtener_servicio("telemetria_service")


def get_obtener_logging_service():
    """
    Obtiene el servicio de logging.
    """
    return get_obtener_container().get_obtener_servicio("logging_service")


# Función para dependency injection en FastAPI
def get_obtener_container_fastapi() -> DIContainer:
    """
    Obtiene el container para inyeccion en endpoints FastAPI.

    Returns:
        DIContainer: El container de dependencias.
    """
    return get_obtener_container()


# Para compatibilidad con el código existente
async def add_inicializar_dependencias() -> None:
    """
    Inicializa todas las dependencias.
    """
    await add_inicializar_container(bln_test_mode=False)


async def add_cerrar_dependencias() -> None:
    """
    Cierra todas las dependencias.
    """
    await add_cerrar_container()


# Funciones de utilidad para testing
async def add_crear_container_test() -> DIContainer:
    """
    Crea un container especifico para testing.

    Returns:
        DIContainer: Container configurado para testing.
    """
    obj_container_test = DIContainer()
    add_configurar_servicios_test(obj_container_test)
    await obj_container_test.add_inicializar_servicios()
    return obj_container_test


@asynccontextmanager
async def get_obtener_context_manager_test() -> AsyncGenerator[DIContainer, None]:
    """
    Context manager para testing que aisla completamente las dependencias.

    Yields:
        DIContainer: Container de test inicializado.
    """
    obj_container_test = await add_crear_container_test()
    try:
        yield obj_container_test
    finally:
        await obj_container_test.add_finalizar_servicios()
