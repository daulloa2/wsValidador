"""
Configuración de Redis (Caché y almacenamiento temporal).

Este módulo contiene la configuración para el servicio de caché Redis.
"""

import json
import os
from typing import Any, Dict
from urllib.parse import urlparse
from pydantic import Field, validator
from pydantic_settings import BaseSettings
from src.Infrastructure.Config.EnvLoader import ENV_FILE


class ConfiguracionRedis(BaseSettings):
    """
    Configuracion de Redis para cache y almacenamiento temporal.
    """
    
    bln_redis_enabled: bool = Field(..., alias="REDIS_ENABLED")
    
    # Configuración cifrada (método primario y recomendado)
    str_redis_connection: str = Field(..., alias="REDIS_CONNECTION", description="String de conexión Redis cifrado")
    str_redis_token: str = Field(..., alias="REDIS_TOKEN", description="Token para descifrar REDIS_CONNECTION")
    
    int_max_connections: int = Field(..., alias="REDIS_MAX_CONNECTIONS")
    int_socket_timeout: int = Field(..., alias="REDIS_SOCKET_TIMEOUT", description="Timeout para operaciones Redis en segundos")
    int_socket_connect_timeout: int = Field(..., alias="REDIS_SOCKET_CONNECT_TIMEOUT", description="Timeout para conexión Redis en segundos")
    int_ocr_expiration: int = Field(..., alias="REDIS_OCR_EXPIRATION")
    int_images_expiration: int = Field(..., alias="REDIS_IMAGES_EXPIRATION")
    int_signatures_expiration: int = Field(..., alias="REDIS_SIGNATURES_EXPIRATION")
    int_validation_expiration: int = Field(..., alias="REDIS_VALIDATION_EXPIRATION")
    int_config_expiration: int = Field(..., alias="REDIS_CONFIG_EXPIRATION")
    int_cache_ttl_seconds: int = Field(..., alias="CACHE_TTL_SECONDS")
    int_cache_max_size: int = Field(..., alias="CACHE_MAX_SIZE")

    class Config:
        env_file = ENV_FILE if ENV_FILE else ".env"
        populate_by_name = True
        extra = "ignore"

    def _get_raw_connection_params(self) -> Dict[str, Any]:
        """Intenta extraer host/port/password/db desde REDIS_CONNECTION en texto plano.

        Soporta 3 formatos sin cifrar:
        - URL redis://[:password@]host:port/db
        - JSON con llaves server/password/user/database
        - host:port

        Returns:
            Dict[str, Any]: Parámetros parciales extraídos. Vacío si no se pudo parsear.
        """
        str_raw = (self.str_redis_connection or "").strip()
        if not str_raw:
            return {}

        # Formato URL redis://
        if str_raw.startswith("redis://") or str_raw.startswith("rediss://"):
            parsed = urlparse(str_raw)
            if parsed.hostname:
                dic_params: Dict[str, Any] = {
                    "host": parsed.hostname,
                    "port": parsed.port or 6379,
                }
                if parsed.username:
                    dic_params["username"] = parsed.username
                if parsed.password:
                    dic_params["password"] = parsed.password

                str_path = (parsed.path or "").strip("/")
                if str_path.isdigit():
                    dic_params["db"] = int(str_path)

                return dic_params

            return {}

        # Formato JSON plano: {"server":"host:port", "password":"...", "database":0}
        if str_raw.startswith("{") and str_raw.endswith("}"):
            try:
                dic_json = json.loads(str_raw)
                str_server = str(dic_json.get("server", "")).strip()
                if not str_server:
                    return {}

                if ":" in str_server:
                    str_host, str_port = str_server.rsplit(":", 1)
                    int_port = int(str_port)
                else:
                    str_host = str_server
                    int_port = 6379

                dic_params = {
                    "host": str_host,
                    "port": int_port,
                    "db": int(dic_json.get("database", 0)),
                }

                if dic_json.get("password"):
                    dic_params["password"] = dic_json.get("password")
                if dic_json.get("user"):
                    dic_params["username"] = dic_json.get("user")

                return dic_params
            except Exception:
                return {}

        # Formato host:port o solo host
        if ":" in str_raw:
            try:
                str_host, str_port = str_raw.rsplit(":", 1)
                return {
                    "host": str_host.strip(),
                    "port": int(str_port),
                }
            except Exception:
                return {}

        if " " not in str_raw and "/" not in str_raw:
            return {"host": str_raw, "port": 6379}

        return {}

    def get_connection_params(self) -> dict:
        """Retorna parametros de conexion para redis.ConnectionPool.

        Prioridad para fallback:
        1) Extraer desde REDIS_CONNECTION sin cifrar (si viene en texto plano)
        2) Variables explícitas REDIS_HOST/REDIS_PORT/REDIS_DB/REDIS_USER/REDIS_PASSWORD
        3) Defaults locales seguros para desarrollo

        Returns:
            dict: Parametros compatibles con redis.ConnectionPool.
        """
        dic_raw_params = self._get_raw_connection_params()

        str_host = dic_raw_params.get("host") or os.getenv("REDIS_HOST", "127.0.0.1")
        int_port = int(dic_raw_params.get("port") or os.getenv("REDIS_PORT", "6379"))
        int_db = int(dic_raw_params.get("db") or os.getenv("REDIS_DB", "0"))
        str_username = dic_raw_params.get("username") or os.getenv("REDIS_USER")
        str_password = dic_raw_params.get("password") or os.getenv("REDIS_PASSWORD")

        return {
            "host": str_host,
            "port": int_port,
            "db": int_db,
            "username": str_username,
            "password": str_password,
            "socket_connect_timeout": self.int_socket_connect_timeout,
            "socket_timeout": self.int_socket_timeout,
            "socket_keepalive": True,
            "max_connections": self.int_max_connections,
            "retry_on_timeout": True,
            "health_check_interval": 30,
            "decode_responses": True,
        }

    def get_expiration_for_type(self, str_tipo: str) -> int:
        """Retorna la expiracion en segundos segun el tipo de dato.

        Args:
            str_tipo: Tipo de dato (ocr, images, signatures, validation, config, default).

        Returns:
            int: Tiempo de expiracion en segundos.
        """
        dic_expirations = {
            "ocr": self.int_ocr_expiration,
            "images": self.int_images_expiration,
            "signatures": self.int_signatures_expiration,
            "validation": self.int_validation_expiration,
            "config": self.int_config_expiration,
        }
        return dic_expirations.get(str_tipo, self.int_cache_ttl_seconds)
