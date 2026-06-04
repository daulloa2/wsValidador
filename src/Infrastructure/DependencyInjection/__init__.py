"""
Módulo de Dependency Injection Container.

Implementa un sistema de inyección de Dependencias para reemplazar 
las variables globales y mejorar la testabilidad.
"""

from .Container import DIContainer, ILifecycleManager
from .Configurator import (
    add_configurar_servicios_produccion,
    add_configurar_servicios_test
)
from .Dependencias import (
    get_obtener_container,
    add_inicializar_container,
    add_cerrar_container,
    get_obtener_context_manager_container,
    get_obtener_servicio_cache,
    get_obtener_detector_firmas,
    get_obtener_procesador_documentos,
    get_obtener_servicio_deteccion_firmas,
    get_obtener_servicio_analisis_documento,
    get_obtener_auth_service,
    get_obtener_jwt_handler,
    get_obtener_password_handler,
    get_obtener_mediator,
    get_obtener_configuracion_sistema,
    get_obtener_configuracion_negocio,
    get_obtener_container_fastapi,
    add_inicializar_dependencias,
    add_cerrar_dependencias,
    add_crear_container_test,
    get_obtener_context_manager_test
)

__all__ = [
    # Container base
    "DIContainer",
    "ILifecycleManager",
    
    # Configuradores
    "add_configurar_servicios_produccion",
    "add_configurar_servicios_test",
    
    # Gestión del Container
    "get_obtener_container",
    "add_inicializar_container",
    "add_cerrar_container",
    "get_obtener_context_manager_container",
    
    # Servicios específicos
    "get_obtener_servicio_cache",
    "get_obtener_detector_firmas",
    "get_obtener_procesador_documentos",
    "get_obtener_servicio_deteccion_firmas",
    "get_obtener_servicio_analisis_documento",
    "get_obtener_auth_service",
    "get_obtener_jwt_handler",
    "get_obtener_password_handler",
    "get_obtener_mediator",
    "get_obtener_configuracion_sistema",
    "get_obtener_configuracion_negocio",
    
    # FastAPI integration
    "get_obtener_container_fastapi",
    
    # Compatibilidad
    "add_inicializar_dependencias",
    "add_cerrar_dependencias",
    
    # Testing
    "add_crear_container_test",
    "get_obtener_context_manager_test"
]
