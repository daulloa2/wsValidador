"""
Configuración de recursos del servidor.

Este módulo contiene límites y configuraciones de recursos
para el procesamiento ML y concurrencia.
"""

from pydantic import Field
from pydantic_settings import BaseSettings
from src.Infrastructure.Config.EnvLoader import ENV_FILE


class ConfiguracionRecursosServidor(BaseSettings):
    """
    Configuracion de recursos del servidor y limitaciones.
    """
    
    int_request_timeout_seconds: int = Field(..., alias="REQUEST_TIMEOUT_SECONDS")

    class Config:
        env_file = ENV_FILE if ENV_FILE else ".env"
        populate_by_name = True
        extra = "ignore"
