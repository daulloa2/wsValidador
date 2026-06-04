import os
from typing import List, Optional
from pydantic import Field, validator
from pydantic_settings import BaseSettings

# Detectar archivo .env segun ambiente
APP_ENVIRONMENT = os.getenv('APP_ENV', 'development')
ENV_FILE = f'.env.{APP_ENVIRONMENT}'
if not os.path.exists(ENV_FILE):
    ENV_FILE = '.env.development' if os.path.exists('.env.development') else None


class ConfiguracionNegocio(BaseSettings):
    """
    Define parametros y reglas de negocio que afectan los casos de uso.

    Proporciona configuraciones generales, umbrales y validaciones para la aplicacion.
    """

    # Configuracion de la aplicacion
    str_name: str = Field(default="Sistema Validador Documentos IA", alias="APP_NAME")
    str_version: str = Field(default="1.0.0", alias="APP_VERSION")
    bln_debug: bool = Field(default=False, alias="APP_DEBUG")
    str_environment: str = Field(default="development", alias="ENVIRONMENT")
    str_timezone: str = Field(default="America/Bogota", alias="TIMEZONE")

    # Configuracion de logging
    str_log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    # Configuracion de API
    str_api_service_name: str = Field(default="ValidadorDocumentosIA", alias="API_SERVICE_NAME")

    # Configuracion de procesamiento de imagenes
    int_imagen_max_size_mb: int = Field(default=50, alias="IMAGEN_MAX_SIZE_MB")
    lst_imagen_formatos_permitidos: List[str] = Field(
        default=["JPEG", "PNG", "PDF"],
        alias="IMAGEN_FORMATOS_PERMITIDOS"
    )
    int_imagen_quality: int = Field(default=85, alias="IMAGEN_QUALITY")
    bln_imagen_optimize: bool = Field(default=True, alias="IMAGEN_OPTIMIZE")
    int_imagen_png_compress_level: int = Field(default=6, alias="IMAGEN_PNG_COMPRESS_LEVEL")
    str_imagen_output_format: str = Field(default="JPEG", alias="IMAGEN_OUTPUT_FORMAT")

    # Umbrales de negocio para deteccion de firmas
    flt_umbral_confianza_minima: float = Field(default=0.25, alias="UMBRAL_CONFIANZA_MINIMA")
    flt_umbral_iou_nms: float = Field(default=0.5, alias="UMBRAL_IOU_NMS")
    int_max_detecciones_por_documento: int = Field(default=100, alias="MAX_DETECCIONES_POR_DOCUMENTO")

    # Configuracion de validacion de firmas
    flt_min_signature_confidence: float = Field(default=0.3, alias="MIN_SIGNATURE_CONFIDENCE")
    int_min_signature_area: int = Field(default=100, alias="MIN_SIGNATURE_AREA")
    flt_min_signature_aspect_ratio: float = Field(default=0.3, alias="MIN_SIGNATURE_ASPECT_RATIO")

    # Configuracion de deteccion avanzada
    flt_deteccion_confidence_threshold: float = Field(default=0.7, alias="DETECCION_CONFIDENCE_THRESHOLD")
    flt_deteccion_umbral_similitud_firmas: float = Field(default=0.8, alias="DETECCION_UMBRAL_SIMILITUD_FIRMAS")

    # Configuracion de NMS por defecto
    flt_default_iou_threshold: float = Field(default=0.5, alias="DEFAULT_IOU_THRESHOLD")
    int_default_max_detecciones_yolo: int = Field(default=300, alias="DEFAULT_MAX_DETECCIONES_YOLO")

    # Configuracion de thumbnails
    int_thumbnail_default_width: int = Field(default=300, alias="THUMBNAIL_DEFAULT_WIDTH")
    int_thumbnail_default_height: int = Field(default=300, alias="THUMBNAIL_DEFAULT_HEIGHT")

    # Configuracion de versiones
    str_default_model_version: str = Field(default="1.0.0", alias="DEFAULT_MODEL_VERSION")
    str_default_feature_version: str = Field(default="1.0.0", alias="DEFAULT_FEATURE_VERSION")

    # Configuracion de limites HTTP
    int_http_internal_server_error: int = Field(default=500, alias="HTTP_INTERNAL_SERVER_ERROR")
    int_error_message_max_length: int = Field(default=200, alias="ERROR_MESSAGE_MAX_LENGTH")

    # Configuracion de archivos
    int_max_batch_size_processing: int = Field(default=10, alias="MAX_BATCH_SIZE_PROCESSING")

    @validator("int_imagen_png_compress_level")
    def get_validar_imagen_png_compress_level(cls, int_imagen_png_compress_level: int) -> int:
        """
        Valida que el nivel de compresion PNG este en el rango permitido.

        Args:
            int_imagen_png_compress_level (int): Nivel de compresion PNG.

        Returns:
            int: Nivel de compresion validado.

        Raises:
            ValueError: Si el nivel de compresion no esta entre 0 y 9.
        """
        if not 0 <= int_imagen_png_compress_level <= 9:
            raise ValueError("El nivel de compresion PNG debe estar entre 0 y 9")
        return int_imagen_png_compress_level

    @validator("str_imagen_output_format")
    def get_validar_imagen_output_format(cls, str_imagen_output_format: str) -> str:
        """
        Valida que el formato de imagen sea soportado.

        Args:
            str_imagen_output_format (str): Formato de salida de la imagen.

        Returns:
            str: Formato de imagen validado.

        Raises:
            ValueError: Si el formato no esta en la lista de formatos validos.
        """
        lst_formatos_validos = ["JPEG", "PNG", "WEBP"]
        if str_imagen_output_format.upper() not in lst_formatos_validos:
            raise ValueError(f"Formato no soportado. Use uno de: {lst_formatos_validos}")
        return str_imagen_output_format.upper()

    @validator("str_log_level")
    def get_validar_log_level(cls, str_log_level: str) -> str:
        """
        Valida que el nivel de log sea valido.

        Args:
            str_log_level (str): Nivel de log configurado.

        Returns:
            str: Nivel de log validado.

        Raises:
            ValueError: Si el nivel de log no es valido.
        """
        niveles_validos = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        nivel_upper = str_log_level.upper()

        if nivel_upper not in niveles_validos:
            raise ValueError(f"Nivel de log invalido. Use uno de: {niveles_validos}")

        if nivel_upper == "DEBUG":
            import warnings
            warnings.warn(
                "ADVERTENCIA DE SEGURIDAD: LOG_LEVEL=DEBUG puede exponer informacion sensible. Use WARNING o superior en produccion.",
                stacklevel=2
            )

        return nivel_upper

    @validator("flt_umbral_confianza_minima")
    def get_validar_umbral_confianza(cls, flt_umbral_confianza_minima: float) -> float:
        """
        Valida que el umbral de confianza este en el rango permitido.

        Args:
            flt_umbral_confianza_minima (float): Umbral de confianza.

        Returns:
            float: Umbral de confianza validado.

        Raises:
            ValueError: Si el umbral no esta entre 0.0 y 1.0.
        """
        if not 0.0 <= flt_umbral_confianza_minima <= 1.0:
            raise ValueError("El umbral de confianza debe estar entre 0.0 y 1.0")
        return flt_umbral_confianza_minima

    @property
    def get_bln_es_desarrollo(self) -> bool:
        """
        Indica si la aplicacion esta en modo desarrollo.

        Returns:
            bool: True si el entorno es desarrollo, de lo contrario False.
        """
        return self.str_environment.lower() in ["development", "dev", "local"]

    @property
    def get_bln_es_produccion(self) -> bool:
        """
        Indica si la aplicacion esta en modo produccion.

        Returns:
            bool: True si el entorno es produccion, de lo contrario False.
        """
        return self.str_environment.lower() == "production"

    @property
    def get_str_api_prefix(self) -> str:
        """
        Retorna el prefijo completo de la API.

        Returns:
            str: Prefijo de la API.
        """
        return f"/api/{self.str_api_service_name}"

    class Config:
        """
        Configuracion interna de Pydantic.

        Args:
            env_file (str): Archivo de entorno a cargar.
            populate_by_name (bool): Permite popular atributos por nombre.
            case_sensitive (bool): Indica si los nombres son sensibles a mayusculas.
            extra (str): Define como manejar atributos extra.
        """
        env_file = ENV_FILE if ENV_FILE else ".env"
        populate_by_name = True
        case_sensitive = False
        extra = "ignore"
