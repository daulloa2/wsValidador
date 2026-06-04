"""
Paquete de configuración común de la aplicación.
"""

from .ApplicationConfiguration import ConfiguracionNegocio
from .FactoryConfiguration import (
    get_obtener_configuracion_sistema,
    get_obtener_configuracion_negocio,
    get_obtener_configuracion_infraestructura,
    get_obtener_configuracion_ia,
    get_obtener_configuracion_cors,
)

__all__ = [
    "ConfiguracionNegocio",
    "get_obtener_configuracion_sistema",
    "get_obtener_configuracion_negocio",
    "get_obtener_configuracion_infraestructura",
    "get_obtener_configuracion_ia",
    "get_obtener_configuracion_cors",
]
