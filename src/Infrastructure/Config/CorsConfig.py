"""
Configuración de CORS para FastAPI.

Este módulo contiene la configuración de Cross-Origin Resource Sharing (CORS)
que define qué orígenes, métodos y headers están permitidos.
"""

from typing import List
from pydantic import Field
from pydantic_settings import BaseSettings
from src.Infrastructure.Config.EnvLoader import ENV_FILE


class ConfiguracionCors(BaseSettings):
    """
    Configuracion de CORS para FastAPI.

    Permite consultar y actualizar parametros de CORS.
    """

    lst_origins: List[str] = Field(
        ...,
        alias="CORS_ORIGINS"
    )
    bln_credentials: bool = Field(..., alias="CORS_CREDENTIALS")
    lst_methods: List[str] = Field(
        ...,
        alias="CORS_METHODS"
    )
    lst_headers: List[str] = Field(..., alias="CORS_HEADERS")

    class Config:
        env_file = ENV_FILE if ENV_FILE else ".env"
        populate_by_name = True
        extra = "ignore"  # Ignorar campos extra del .env
    
    def __init__(self, **kwargs):
        """Inicializa y valida configuración CORS."""
        super().__init__(**kwargs)

    @property
    def origins(self):
        """
        Alias para lst_origins para compatibilidad.

        Returns:
            List[str]: Lista de origenes permitidos.
        """
        return self.lst_origins

    @property
    def credentials(self):
        """
        Alias para bln_credentials para compatibilidad.

        Returns:
            bool: Estado de las credenciales.
        """
        return self.bln_credentials

    @property
    def methods(self):
        """
        Alias para lst_methods para compatibilidad.

        Returns:
            List[str]: Lista de métodos permitidos.
        """
        return self.lst_methods

    @property
    def headers(self):
        """
        Alias para lst_headers para compatibilidad.

        Returns:
            List[str]: Lista de headers permitidos.
        """
        return self.lst_headers
