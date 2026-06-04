"""
Módulo de configuración modular del sistema.

Este módulo proporciona acceso centralizado a todas las configuraciones
mediante una arquitectura modular que separa responsabilidades.

"""

from src.Infrastructure.Config.EnvLoader import ENV_FILE, APP_ENVIRONMENT, logger
from src.Infrastructure.Config.SecurityConfig import ConfiguracionSeguridad
from src.Infrastructure.Config.CorsConfig import ConfiguracionCors
from src.Infrastructure.Config.IAConfig import ConfiguracionIA
from src.Infrastructure.Config.OCRConfig import ConfiguracionOCR
from src.Infrastructure.Config.RedisConfig import ConfiguracionRedis
from src.Infrastructure.Config.CleanupConfig import ConfiguracionCleanup
from src.Infrastructure.Config.InfrastructureConfig import ConfiguracionInfraestructura
from src.Infrastructure.Config.ServerResourcesConfig import ConfiguracionRecursosServidor
from src.Infrastructure.Config.AppConfig import ConfiguracionApp
from src.Infrastructure.Config.ConfigFactory import (
    ConfiguracionSistema,
    get_obtener_configuracion_sistema,
    get_obtener_configuracion_infraestructura,
    get_obtener_configuracion_ia,
    get_obtener_configuracion_seguridad,
    get_configuracion_app,
    get_configuracion_app_tests,
    Configuracion
)

__all__ = [
    # Configuraciones individuales
    'ConfiguracionSeguridad',
    'ConfiguracionCors',
    'ConfiguracionIA',
    'ConfiguracionOCR',
    'ConfiguracionRedis',
    'ConfiguracionCleanup',
    'ConfiguracionInfraestructura',
    'ConfiguracionRecursosServidor',
    'ConfiguracionApp',
    
    # Factory y agregadores
    'ConfiguracionSistema',
    'Configuracion',
    
    # Funciones helper
    'get_obtener_configuracion_sistema',
    'get_obtener_configuracion_infraestructura',
    'get_obtener_configuracion_ia',
    'get_obtener_configuracion_seguridad',
    'get_configuracion_app',
    'get_configuracion_app_tests',
    
    # Variables de ambiente
    'ENV_FILE',
    'APP_ENVIRONMENT',
    'logger'
]
