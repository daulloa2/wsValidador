"""
Configuración de seguridad del sistema.

Este módulo contiene la configuración relacionada con seguridad:
- Autenticación JWT
- Cifrado de datos
- Rate limiting
- Políticas de seguridad API
"""

from pydantic import Field, validator
from pydantic_settings import BaseSettings
from src.Infrastructure.Config.EnvLoader import ENV_FILE


class ConfiguracionSeguridad(BaseSettings):
    """
    Configuracion de seguridad del sistema.

    Incluye configuracion de JWT, cifrado y politicas de seguridad.
    """
    
    # Configuración JWT
    # SECURITY: No defaults for production secrets - must be set in environment
    str_jwt_secret_key: str = Field(
        ...,  # Required field, no default
        alias="JWT_SECRET_KEY",
        description="Clave secreta para firmar tokens JWT - REQUIRED"
    )
    
    str_jwt_issuer: str = Field(
        ...,
        alias="JWT_ISSUER",
        description="Emisor del token JWT"
    )
    
    str_jwt_public_key: str = Field(
        ...,  # Required field, no default
        alias="JWT_PUBLIC_KEY",
        description="Clave pública RSA para validación de tokens - REQUIRED"
    )
    
    @validator("str_jwt_secret_key")
    def validate_jwt_secret_production(cls, v, values):
        """
        Valida que el secret key no sea un valor comun debil.

        Args:
            v (str): Clave secreta proporcionada.
            values (dict): Otros valores del modelo.

        Returns:
            str: Clave secreta validada.
        """
        _WEAK_VALUES = {
            "secret", "password", "test", "default", "changeme",
            "abc123", "123456", "admin", "qwerty", "letmein",
        }
        if v.lower().strip() in _WEAK_VALUES:
            raise ValueError("JWT secret key cannot be a common/weak value")
        if len(v) < 16:
            raise ValueError(
                "JWT secret key must be at least 16 characters long"
            )
        return v
    
    str_jwt_algorithm: str = Field(
        ...,
        alias="JWT_ALGORITHM",
        description="Algoritmo para firmar tokens JWT"
    )
    
    int_jwt_expiration_minutes: int = Field(
        ...,
        alias="JWT_EXPIRATION_MINUTES",
        description="Tiempo de expiración de tokens JWT en minutos"
    )
    
    # Configuración de cifrado
    str_encryption_key: str = Field(
        ...,  # Required field, no default
        alias="ENCRYPTION_KEY",
        description="Clave para cifrado de datos sensibles - REQUIRED"
    )
    
    @validator("str_encryption_key")
    def validate_encryption_key(cls, v):
        """Valida que la clave de cifrado esté configurada y tenga longitud mínima."""
        if not v:
            raise ValueError("Encryption key is required")
        if len(v) < 16:
            raise ValueError(
                "Encryption key must be at least 16 characters long"
            )
        return v
    
    # Configuración de autenticación
    bln_auth_enabled: bool = Field(
        ...,
        alias="AUTH_ENABLED",
        description="Si la autenticación está habilitada (siempre True por seguridad)"
    )
    
    # Configuración de rate limiting
    bln_rate_limit_enabled: bool = Field(
        ...,
        alias="RATE_LIMIT_ENABLED",
        description="Si el rate limiting está habilitado"
    )
    
    int_rate_limit_requests_per_minute: int = Field(
        ...,
        alias="RATE_LIMIT_REQUESTS_PER_MINUTE",
        description="Número máximo de requests por minuto por IP"
    )
    
    int_rate_limit_burst: int = Field(
        ...,
        alias="RATE_LIMIT_BURST",
        description="Número de requests en ráfaga permitidos"
    )
    
    # Rate limiting por endpoint (requests por ventana de 60s)
    # Si no se configuran, se usan los defaults hardcoded del RateLimiter
    int_rate_limit_ep1_firmas: int = Field(
        default=10,
        alias="RATE_LIMIT_EP1_FIRMAS",
        description="Rate limit para EP1 Detección de Firmas (requests/60s). Default: 10"
    )
    int_rate_limit_ep2_ocr: int = Field(
        default=8,
        alias="RATE_LIMIT_EP2_OCR",
        description="Rate limit para EP2 Validación OCR (requests/60s). Default: 8"
    )
    int_rate_limit_ep3_completa: int = Field(
        default=5,
        alias="RATE_LIMIT_EP3_COMPLETA",
        description="Rate limit para EP3 Validación Completa (requests/60s). Default: 5"
    )
    int_rate_limit_default: int = Field(
        default=20,
        alias="RATE_LIMIT_DEFAULT",
        description="Rate limit para endpoints no categorizados (requests/60s). Default: 20"
    )
    
    # Configuración de Swagger/OpenAPI
    bln_swagger_enabled: bool = Field(
        ...,
        alias="SWAGGER_ENABLED",
        description="Si la documentación Swagger/OpenAPI está habilitada"
    )
    
    class Config:
        env_file = ENV_FILE if ENV_FILE else ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False
        extra = "ignore"  # Ignorar campos adicionales del .env
