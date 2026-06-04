"""
Configuración principal de la aplicación.

Este módulo contiene la configuración de alto nivel que agrega
todas las demás configuraciones del sistema.
"""

import logging
from pydantic import Field, validator
from pydantic_settings import BaseSettings
from src.Infrastructure.Config.EnvLoader import ENV_FILE
from src.Infrastructure.Config.CorsConfig import ConfiguracionCors
from src.Infrastructure.Config.IAConfig import ConfiguracionIA
from src.Infrastructure.Config.OCRConfig import ConfiguracionOCR
from src.Infrastructure.Config.SecurityConfig import ConfiguracionSeguridad
from src.Infrastructure.Config.RedisConfig import ConfiguracionRedis
from src.Infrastructure.Config.CleanupConfig import ConfiguracionCleanup
from src.Infrastructure.Config.ServerResourcesConfig import ConfiguracionRecursosServidor
from src.Infrastructure.Config.InfrastructureConfig import ConfiguracionInfraestructura


class ConfiguracionApp(BaseSettings):
    """
    Configuracion principal del sistema de deteccion de firmas con IA.

    Permite consultar y actualizar parametros globales de la aplicacion.
    """

    str_name: str = Field(..., alias="APP_NAME")
    str_version: str = Field(..., alias="APP_VERSION")
    bln_debug: bool = Field(..., alias="APP_DEBUG")
    str_host: str = Field(..., alias="APP_HOST")
    int_port: int = Field(..., alias="APP_PORT")
    str_api_service_name: str = Field(..., alias="API_SERVICE_NAME")
    str_log_level: str = Field(..., alias="LOG_LEVEL")
    str_log_format: str = Field(..., alias="LOG_FORMAT")
    str_ambiente: str = Field(..., alias="ENVIRONMENT")
    str_timezone: str = Field(..., alias="TIMEZONE")
    
    # Variables del sistema para identificación
    str_nombre_sistema: str = Field(..., alias="NOMBRE_SISTEMA")
    str_nombre_sistema_front: str = Field(..., alias="NOMBRE_SISTEMA_FRONT")
    
    # Agregación de sub-configuraciones
    obj_cors: ConfiguracionCors = ConfiguracionCors()
    obj_ia: ConfiguracionIA = ConfiguracionIA()
    obj_ocr: ConfiguracionOCR = ConfiguracionOCR()
    obj_seguridad: ConfiguracionSeguridad = ConfiguracionSeguridad()
    obj_redis_config: ConfiguracionRedis = ConfiguracionRedis()
    obj_cleanup_config: ConfiguracionCleanup = ConfiguracionCleanup()
    obj_recursos_config: ConfiguracionRecursosServidor = ConfiguracionRecursosServidor()
    obj_infraestructura: ConfiguracionInfraestructura = ConfiguracionInfraestructura()
    
    # Autenticación básica del sistema
    str_basic_auth_sistema: str = Field(..., alias="BASIC_AUTH_SISTEMA")

    def __init__(self, **kwargs):
        """Inicializa la configuracion principal."""
        logging.debug("Initializing ConfiguracionApp...")
        super().__init__(**kwargs)
        self._app = None
        logging.debug("BaseSettings initialized.")
        if not hasattr(self, 'str_basic_auth_sistema'):
            logging.error("The attribute 'str_basic_auth_sistema' is missing.")
            raise ValueError("The attribute 'str_basic_auth_sistema' is not initialized.")
        logging.debug(f"BASIC_AUTH_KEY loaded successfully: {'*' * min(len(self.str_basic_auth_sistema), 8)}")

    @property
    def app(self):
        """Inicializacion diferida para el atributo app."""
        if self._app is None:
            logging.debug("Lazy initializing ConfiguracionApp...")
            self._app = ConfiguracionApp()
        return self._app

    # Propiedades delegadas para compatibilidad directa
    @property
    def str_imagen_output_format(self) -> str:
        """Delegación a configuración de infraestructura."""
        return self.obj_infraestructura.str_imagen_output_format

    @property
    def int_imagen_max_width(self) -> int:
        """Delegación a configuración de infraestructura."""
        return self.obj_infraestructura.int_imagen_max_width

    @property
    def int_imagen_jpeg_quality(self) -> int:
        """Delegación a configuración de infraestructura."""
        return self.obj_infraestructura.int_imagen_jpeg_quality

    @property
    def bln_imagen_optimize(self) -> bool:
        """Delegación a configuración de infraestructura."""
        return self.obj_infraestructura.bln_imagen_optimize

    @property
    def int_imagen_png_compress_level(self) -> int:
        """Delegación a configuración de infraestructura."""
        return self.obj_infraestructura.int_imagen_png_compress_level

    @property
    def bln_imagen_encrypt_enabled(self) -> bool:
        """Delegación a configuración de infraestructura."""
        return self.obj_infraestructura.bln_imagen_encrypt_enabled

    @property
    def str_imagen_encryption_key(self) -> str:
        """Delegación a configuración de infraestructura."""
        return self.obj_infraestructura.str_imagen_encryption_key

    @validator("str_log_level")
    def get_validar_log_level(cls, str_valor: str) -> str:
        """Valida que el nivel de log sea válido."""
        lst_niveles_validos = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        if str_valor.upper() not in lst_niveles_validos:
            raise ValueError(f"Nivel de log debe ser uno de: {lst_niveles_validos}")
        return str_valor.upper()

    @validator("str_ambiente")
    def get_validar_environment(cls, str_valor: str) -> str:
        """Valida que el entorno sea uno de los esperados."""
        lst_entornos_validos = ["development", "testing", "staging", "production"]
        if str_valor.lower() not in lst_entornos_validos:
            raise ValueError(f"Entorno debe ser uno de: {lst_entornos_validos}")
        return str_valor.lower()

    @property
    def get_bln_es_desarrollo(self) -> bool:
        """Retorna si la aplicación está en modo desarrollo."""
        return self.str_ambiente == "development"

    @property
    def get_bln_es_produccion(self) -> bool:
        """Retorna si la aplicación está en modo producción."""
        return self.str_ambiente == "production"

    @property
    def get_str_url_completa(self) -> str:
        """Retorna la URL completa de la aplicación."""
        str_protocolo = "https" if self.get_bln_es_produccion else "http"
        return f"{str_protocolo}://{self.str_host}:{self.int_port}"

    @property
    def get_str_api_prefix(self) -> str:
        """Retorna el prefijo completo de la API."""
        return f"/api/{self.str_api_service_name}"

    @property
    def str_environment(self) -> str:
        """Alias para str_ambiente para compatibilidad."""
        return self.str_ambiente

    class Config:
        env_file = ENV_FILE if ENV_FILE else ".env"
        populate_by_name = True
        case_sensitive = False
        extra = "ignore"
