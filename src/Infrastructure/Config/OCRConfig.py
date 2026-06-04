"""
Configuración de OCR (Tesseract OCR 5.x).

Este módulo contiene la configuración para el servicio de OCR
usando Tesseract OCR para extracción y validación de texto en documentos.
"""

from pydantic import Field, validator
from pydantic_settings import BaseSettings
from src.Infrastructure.Config.EnvLoader import ENV_FILE


class ConfiguracionOCR(BaseSettings):
    """
    Configuracion para servicios de OCR con Tesseract OCR 5.x.
    
    Configuracion especifica para el endpoint de Validacion OCR de Documentos.
    Mapea directamente las variables del .env (Single Source of Truth).
    Compatible con Tesseract para analisis de texto en español.
    """
    
    # Idioma y configuracion basica
    str_ocr_language: str = Field(..., alias="OCR_LANGUAGE", description="Idioma para OCR (es=espanol, en=ingles, etc.)")
    bln_ocr_enabled: bool = Field(..., alias="OCR_ENABLED", description="Habilitar servicio de OCR")
    
    # Configuracion de dispositivo (CPU/GPU)
    bln_ocr_use_gpu: bool = Field(default=False, alias="OCR_USE_GPU", description="Usar GPU para OCR (false=CPU, true=GPU si esta disponible)")
    
    # Procesamiento de documentos
    int_ocr_pdf_dpi: int = Field(..., alias="OCR_PDF_DPI", description="DPI para conversion de PDF a imagenes (150-300 recomendado)")
    int_ocr_max_image_dimension: int = Field(..., alias="OCR_MAX_IMAGE_DIMENSION", description="Dimension maxima de imagen para OCR (ancho o alto en pixeles)")
    
    # Umbrales de confianza y validacion
    flt_ocr_confidence_threshold: float = Field(..., alias="OCR_CONFIDENCE_THRESHOLD", description="Umbral minimo de confianza para texto OCR (0.0-1.0)")
    int_ocr_min_caracteres_texto: int = Field(..., alias="OCR_MIN_CARACTERES_TEXTO", description="Minimo de caracteres para considerar texto valido")
    
    # Timeouts
    int_ocr_timeout_seconds: int = Field(..., alias="OCR_TIMEOUT_SECONDS", description="Timeout para operaciones OCR en segundos")
    # Configuracion de hilos y paralelismo
    int_ocr_num_threads: int = Field(..., alias="OCR_NUM_THREADS", description="Numero de hilos para procesamiento OCR (4 recomendado para CPU multi-core)")    
    #  OPTIMIZACIÓN: Procesamiento paralelo multi-página
    int_ocr_parallel_pages: int = Field(
        default=4,
        alias="OCR_PARALLEL_PAGES",
        description="Procesar múltiples páginas OCR en paralelo (solo PDFs >3 págs, default: 4)"
    )    
    # Gestion de modelos - Keep Warm
    bln_ocr_keep_warm_enabled: bool = Field(..., alias="OCR_KEEP_WARM_ENABLED", description="Habilitar inferencias periodicas para mantener modelo OCR cargado")
    int_ocr_keep_warm_interval_seconds: int = Field(..., alias="OCR_KEEP_WARM_INTERVAL_SECONDS", description="Intervalo en segundos entre inferencias dummy para keep-warm (default: 5 minutos)")
    int_ocr_max_idle_time_seconds: int = Field(..., alias="OCR_MAX_IDLE_TIME_SECONDS", description="Tiempo maximo de inactividad antes de descargar modelo (0=nunca descargar)")
    bln_ocr_auto_management_enabled: bool = Field(..., alias="OCR_AUTO_MANAGEMENT_ENABLED", description="Habilitar carga/descarga automatica de modelos segun uso")
    
    # Cache de resultados
    bln_ocr_cache_enabled: bool = Field(..., alias="OCR_CACHE_ENABLED", description="Habilitar cache de resultados OCR en Redis")
    int_ocr_cache_ttl_seconds: int = Field(..., alias="OCR_CACHE_TTL_SECONDS", description="TTL para cache de resultados OCR (2 horas por defecto)")
    
    # Preprocesamiento de imagenes
    bln_ocr_preprocess_images: bool = Field(..., alias="OCR_PREPROCESS_IMAGES", description="Aplicar preprocesamiento de imagenes para mejorar OCR")
    
    # PDF - Umbral texto nativo
    int_pdf_native_text_threshold: int = Field(
        default=50,
        alias="PDF_NATIVE_TEXT_THRESHOLD",
        description="Minimo de caracteres de texto nativo en PDF para omitir OCR"
    )
    
    @validator("flt_ocr_confidence_threshold")
    def validar_umbral_confianza_ocr(cls, flt_valor: float) -> float:
        """Valida que el umbral de confianza este entre 0 y 1."""
        if not 0.0 <= flt_valor <= 1.0:
            raise ValueError("OCR_CONFIDENCE_THRESHOLD debe estar entre 0.0 y 1.0")
        return flt_valor
    
    @validator("int_ocr_pdf_dpi")
    def validar_dpi_pdf(cls, int_valor: int) -> int:
        """Valida que el DPI sea razonable."""
        if not 72 <= int_valor <= 600:
            raise ValueError("OCR_PDF_DPI debe estar entre 72 y 600")
        return int_valor
    
    @validator("int_ocr_num_threads")
    def validar_num_threads(cls, int_valor: int) -> int:
        """Valida que el numero de hilos sea razonable."""
        if not 1 <= int_valor <= 16:
            raise ValueError("OCR_NUM_THREADS debe estar entre 1 y 16")
        return int_valor
    
    @validator("str_ocr_language")
    def validar_idioma(cls, str_valor: str) -> str:
        """Valida que el idioma sea soportado."""
        lst_idiomas_validos = ["es", "en", "ch", "fr", "de", "jp", "ko"]
        if str_valor.lower() not in lst_idiomas_validos:
            raise ValueError(f"OCR_LANGUAGE debe ser uno de: {lst_idiomas_validos}")
        return str_valor.lower()
    
    class Config:
        env_file = ENV_FILE if ENV_FILE else ".env"
        populate_by_name = True
        extra = "ignore"
