"""
Factory para instanciar y cachear configuraciones.

Este módulo proporciona funciones helper y clases agregadoras
para facilitar el acceso a las configuraciones del sistema.
"""

import os
import logging
from functools import lru_cache
from src.Infrastructure.Config.AppConfig import ConfiguracionApp
from src.Infrastructure.Config.IAConfig import ConfiguracionIA
from src.Infrastructure.Config.OCRConfig import ConfiguracionOCR
from src.Infrastructure.Config.SecurityConfig import ConfiguracionSeguridad
from src.Infrastructure.Config.CorsConfig import ConfiguracionCors
from src.Infrastructure.Config.RedisConfig import ConfiguracionRedis
from src.Infrastructure.Config.CleanupConfig import ConfiguracionCleanup
from src.Infrastructure.Config.InfrastructureConfig import ConfiguracionInfraestructura
from src.Infrastructure.Config.ServerResourcesConfig import ConfiguracionRecursosServidor


# Clase agregadora simple para Infrastructure (sin depender de Application)
class ConfiguracionSistema:
    """
    Agregado simplificado de configuraciones para uso en Infrastructure.

    No depende de la capa Application.
    """
    def __init__(self):
        """Inicializa las configuraciones del sistema."""
        self.obj_infraestructura = ConfiguracionInfraestructura()
        self.obj_ia = ConfiguracionIA()
        self.obj_ocr = ConfiguracionOCR()
        self.obj_seguridad = ConfiguracionSeguridad()
        self.obj_cors = ConfiguracionCors()
        self.obj_cleanup_config = ConfiguracionCleanup()
        self.obj_redis_config = ConfiguracionRedis()
        self.obj_recursos_config = ConfiguracionRecursosServidor()
        self.obj_app = ConfiguracionApp()


@lru_cache()
def get_obtener_configuracion_sistema() -> ConfiguracionSistema:
    """
    Retorna configuracion completa del sistema para Infrastructure.

    Returns:
        ConfiguracionSistema: Instancia unica de configuracion del sistema.
    """
    return ConfiguracionSistema()


def get_configuracion_app_tests() -> ConfiguracionApp:
    """
    Retorna configuración específica para tests.
    
    Returns:
        ConfiguracionApp: Instancia de configuración para testing
    """
    os.environ["ENVIRONMENT"] = "testing"
    os.environ["LOG_LEVEL"] = "WARNING"
    return ConfiguracionApp()


@lru_cache()
def get_configuracion_app() -> ConfiguracionApp:
    """
    Retorna la configuracion de la aplicacion (singleton).

    Returns:
        ConfiguracionApp: Instancia unica de configuracion.
    """
    return ConfiguracionApp()


@lru_cache()
def get_obtener_configuracion_infraestructura() -> ConfiguracionInfraestructura:
    """
    Retorna la configuracion de infraestructura.

    Returns:
        ConfiguracionInfraestructura: Instancia unica de configuracion de infraestructura.
    """
    return ConfiguracionInfraestructura()


@lru_cache()
def get_obtener_configuracion_ia() -> ConfiguracionIA:
    """
    Retorna la configuracion de IA.

    Returns:
        ConfiguracionIA: Instancia unica de configuracion de IA.
    """
    return ConfiguracionIA()


@lru_cache()
def get_obtener_configuracion_seguridad() -> ConfiguracionSeguridad:
    """
    Retorna la configuracion de seguridad.

    Returns:
        ConfiguracionSeguridad: Instancia unica de configuracion de seguridad.
    """
    return ConfiguracionSeguridad()


class Configuracion:
    """
    Clase principal para consolidar todas las configuraciones del sistema.
    
    Mantiene compatibilidad con código legacy que usa esta clase.
    """

    def __init__(self, **kwargs):
        logging.debug("Initializing Configuracion class...")
        self._app = None
        self.cors = ConfiguracionCors()
        super().__init__(**kwargs)
        logging.debug("BaseSettings initialized.")
        if not hasattr(self, 'str_basic_auth_sistema'):
            logging.error("The attribute 'str_basic_auth_sistema' is missing.")
            raise ValueError("The attribute 'str_basic_auth_sistema' is not initialized.")
        # SEGURIDAD: NO loguear secretos - quitado log de BASIC_AUTH_SISTEMA
        logging.debug("BASIC_AUTH_KEY loaded successfully (value hidden for security)")

    @property
    def app(self):
        """Lazy initialization for the app attribute."""
        if self._app is None:
            logging.debug("Lazy initializing ConfiguracionApp...")
            self._app = ConfiguracionApp()
        return self._app

    @property
    def get_str_name(self):
        """Devuelve el nombre del sistema o aplicación."""
        return "wsValidadorDocumentosIA"

    @property
    def get_str_version(self):
        """Devuelve la versión del sistema o aplicación."""
        return "1.0.0"

    @property
    def get_bln_debug(self):
        """Devuelve el estado de depuración del sistema."""
        return True

    def get_config(self):
        """Devuelve todas las configuraciones como un diccionario."""
        return {
            "cors": self.cors.dict(),
            "ia": self.ia.dict(),
            "redis": self.redis.dict(),
            "infraestructura": self.infraestructura.dict(),
            "recursos_servidor": self.recursos_servidor.dict(),
            "app": self.app.dict(),
        }

    @property
    def obj_cors(self):
        """Devuelve la configuración de CORS."""
        return self.cors

    @property
    def obj_seguridad(self):
        """Devuelve la configuración de seguridad."""
        return self.app.obj_seguridad

    @property
    def get_str_api_prefix(self):
        """Devuelve el prefijo completo de la API."""
        return self.app.get_str_api_prefix

    @property
    def str_basic_auth_sistema(self):
        """Delegates access to the BASIC_AUTH_KEY from ConfiguracionApp."""
        return self.app.str_basic_auth_sistema

    @property
    def logs_dir(self):
        """Devuelve el directorio de logs desde cleanup_service."""
        return self.cleanup_service.str_logs_dir

    @property
    def tramas_path(self):
        """Alias de logs_dir para compatibilidad con código legacy."""
        return self.logs_dir
