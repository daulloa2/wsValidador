"""
Configuración de infraestructura.

Este módulo contiene configuraciones para:
- Procesamiento y compresión de imágenes
- Cifrado de imágenes
- wsLogs (logging remoto)
- Redis (delegado)
"""

from typing import Optional
from pydantic import Field, validator
from pydantic_settings import BaseSettings
from src.Infrastructure.Config.EnvLoader import ENV_FILE
from src.Infrastructure.Config.RedisConfig import ConfiguracionRedis


class ConfiguracionInfraestructura(BaseSettings):
    """
    Configuracion de infraestructura para procesamiento de imagenes y encriptacion.
    """
    
    # Configuración de imágenes (movidas desde ConfiguracionApp)
    int_imagen_max_width: int = Field(..., alias="IMAGEN_MAX_WIDTH")
    int_imagen_max_height: int = Field(..., alias="IMAGEN_MAX_HEIGHT")
    int_imagen_jpeg_quality: int = Field(..., alias="IMAGEN_JPEG_QUALITY")
    int_imagen_png_compress_level: int = Field(..., alias="IMAGEN_PNG_COMPRESS_LEVEL")
    str_imagen_output_format: str = Field(..., alias="IMAGEN_OUTPUT_FORMAT")
    bln_imagen_optimize: bool = Field(..., alias="IMAGEN_OPTIMIZE")
    
    # Configuración de encriptación
    bln_imagen_encrypt_enabled: bool = Field(..., alias="IMAGEN_ENCRYPT_ENABLED")
    str_imagen_encryption_key: Optional[str] = Field(..., alias="IMAGEN_ENCRYPTION_KEY", description="Encryption key for images - REQUIRED if IMAGEN_ENCRYPT_ENABLED=true")
    
    # Configuración de wsLogs - Guardado de imágenes
    bln_wslogs_save_image_base64: bool = Field(..., alias="WSLOGS_SAVE_IMAGE_BASE64_ENABLED", description="Si es true, guarda imágenes base64 completas en wsLogs. Si es false, guarda '[img_en_wsLogs]'")
    
    # Configuración de wsLogs - Guardado de texto completo OCR
    bln_wslogs_save_texto_ocr: bool = Field(..., alias="WSLOGS_SAVE_TEXTO_OCR_ENABLED", description="Si es true, guarda texto completo extraído por OCR en wsLogs. Si es false, guarda '[texto_completo_en_wsLogs: N caracteres]'")
    
    # Configuración de wsLogs - Dataset de entrenamiento
    bln_dataset_training_enabled: bool = Field(..., alias="DATASET_TRAINING_ENABLED", description="Si es true, agrega dic_datos_entrenamiento con el base64 original del documento en wsLogs para reentrenamiento del modelo. Si es false, no se incluye")
    
    # Calidad JPEG para imágenes de detección
    int_deteccion_imagen_calidad: int = Field(..., alias="DETECCION_IMAGEN_CALIDAD_JPEG", description="Calidad JPEG (1-100) para imágenes con detecciones dibujadas")
    
    @validator("str_imagen_encryption_key")
    def validate_image_encryption_key(cls, v, values):
        """Valida que la clave de cifrado de imágenes sea segura"""
        if values.get("bln_imagen_encrypt_enabled", False):
            if not v or len(v) < 32:
                raise ValueError("IMAGEN_ENCRYPTION_KEY must be at least 32 characters long when IMAGEN_ENCRYPT_ENABLED=true. Current length: " + str(len(v) if v else 0))
            if v == "default_key_32_chars_long!!!!":
                raise ValueError("IMAGEN_ENCRYPTION_KEY cannot use default value")
        return v
    
    # Configuración de Redis para infraestructura
    obj_redis_config: ConfiguracionRedis = ConfiguracionRedis()
    
    # Configuración de wsLogs (SIN URLs hardcodeadas)
    str_ws_logs_url: str = Field(..., alias="WS_LOGS_URL")
    str_ws_logs_auth: str = Field(..., alias="WS_LOGS_AUTH")
    str_nombre_base_mongo: str = Field(..., alias="NOMBRE_BASE_MONGO")
    bln_ws_logs_enabled: bool = Field(..., alias="WS_LOGS_ENABLED")
    int_ws_logs_timeout_seconds: int = Field(..., alias="WS_LOGS_TIMEOUT_SECONDS")
    bln_ws_logs_verify_ssl: bool = Field(default=True, alias="WS_LOGS_VERIFY_SSL")


    @validator("int_imagen_max_width")
    def get_validar_imagen_max_width(cls, int_valor: int) -> int:
        """Valida que el ancho maximo de imagen sea valido."""
        if not 200 <= int_valor <= 2048:
            raise ValueError("El ancho máximo de imagen debe estar entre 200 y 2048 pixels")
        return int_valor
    
    @validator("int_imagen_max_height")
    def get_validar_imagen_max_height(cls, int_valor: int) -> int:
        """Valida que la altura maxima de imagen sea valida."""
        if not 200 <= int_valor <= 2048:
            raise ValueError("La altura máxima de imagen debe estar entre 200 y 2048 pixels")
        return int_valor

    @validator("int_imagen_jpeg_quality")
    def get_validar_imagen_jpeg_quality(cls, int_valor: int) -> int:
        """Valida que la calidad JPEG esté en rango válido."""
        if not 10 <= int_valor <= 95:
            raise ValueError("La calidad JPEG debe estar entre 10 y 95")
        return int_valor

    @validator("int_imagen_png_compress_level")
    def get_validar_imagen_png_compress_level(cls, int_valor: int) -> int:
        """Valida que el nivel de compresión PNG sea válido."""
        if not 0 <= int_valor <= 9:
            raise ValueError("El nivel de compresión PNG debe estar entre 0 y 9")
        return int_valor

    @validator("str_imagen_output_format")
    def get_validar_imagen_output_format(cls, str_valor: str) -> str:
        """Valida que el formato de imagen sea soportado."""
        lst_formatos_validos = ["PNG", "JPEG", "WEBP"]
        if str_valor.upper() not in lst_formatos_validos:
            raise ValueError(f"Formato de imagen debe ser uno de: {lst_formatos_validos}")
        return str_valor.upper()

    class Config:
        env_file = ENV_FILE if ENV_FILE else ".env"
        populate_by_name = True
        extra = "ignore"
