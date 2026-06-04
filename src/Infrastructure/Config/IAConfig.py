"""
Configuración de Inteligencia Artificial (YOLO).

Este módulo contiene la configuración para el servicio de detección
de firmas manuscritas usando YOLO/ONNX.
"""

import os
from pydantic import Field, validator
from pydantic_settings import BaseSettings
from src.Infrastructure.Config.EnvLoader import ENV_FILE


class ConfiguracionIA(BaseSettings):
    """
    Configuracion para servicios de inteligencia artificial.
    
    Configuración específica para el endpoint de Detección de Firmas Manuscritas.
    Mapea directamente las variables del .env (Single Source of Truth).
    """

    # Modelo YOLO - OBLIGATORIO desde .env (sin defaults para evitar errores)
    str_modelo_path: str = Field(
        ...,  # Required - DEBE estar en .env
        alias="YOLO_MODEL_PATH",
        description="Ruta al modelo ONNX (OBLIGATORIO en .env, formato: .onnx)"
    )
    str_modelo_version: str = Field(default="v1.0", alias="YOLO_MODEL_VERSION", description="Versión del modelo YOLO (informativo)")
    int_image_size: int = Field(..., alias="YOLO_IMAGE_SIZE", description="Tamaño de imagen para inferencia (OBLIGATORIO)")
    
    # Umbrales de detección - OBLIGATORIOS desde .env
    flt_deteccion_confidence_threshold: float = Field(
        ...,  # Required - DEBE estar en .env
        alias="DETECCION_CONFIDENCE_THRESHOLD",
        description="Umbral minimo de confianza para detecciones validas (0.0-1.0) - OBLIGATORIO"
    )
    flt_iou_threshold: float = Field(
        ...,  # Required - DEBE estar en .env
        alias="YOLO_IOU_THRESHOLD",
        description="IOU threshold para NMS - Non-Maximum Suppression (0.0-1.0) - OBLIGATORIO"
    )
    int_max_detections: int = Field(..., alias="YOLO_MAX_DETECTIONS", description="Numero maximo de detecciones - OBLIGATORIO")
    
    # Filtros post-detección - OBLIGATORIOS desde .env
    int_min_area: int = Field(..., alias="MIN_SIGNATURE_AREA", description="Area minima de firma en pixeles - OBLIGATORIO")
    int_max_area: int = Field(..., alias="MAX_SIGNATURE_AREA", description="Area maxima de firma en pixeles - OBLIGATORIO")
    flt_min_aspect_ratio: float = Field(..., alias="MIN_ASPECT_RATIO", description="Aspect ratio minimo - OBLIGATORIO")
    flt_max_aspect_ratio: float = Field(..., alias="MAX_ASPECT_RATIO", description="Aspect ratio maximo - OBLIGATORIO")
    
    # Agrupación de firmas - OBLIGATORIOS desde .env
    bln_contar_firmas_distintas: bool = Field(..., alias="DETECCION_CONTAR_FIRMAS_DISTINTAS", description="Habilitar conteo de firmas distintas - OBLIGATORIO")
    flt_umbral_similitud_firmas: float = Field(..., alias="DETECCION_UMBRAL_SIMILITUD_FIRMAS", description="Umbral de similitud para agrupar firmas - OBLIGATORIO")
    
    # Visualización de detecciones - OBLIGATORIOS desde .env
    int_grosor_bbox: int = Field(
        ...,
        alias="DETECCION_GROSOR_BBOX",
        description="Grosor en píxeles del borde del cuadro de detección - OBLIGATORIO"
    )
    int_tamanio_fuente: int = Field(
        ...,
        alias="DETECCION_TAMANIO_FUENTE",
        description="Tamaño en puntos de la fuente para el texto de detecciones - OBLIGATORIO"
    )
    
    # Umbrales avanzados de similitud - OBLIGATORIOS desde .env
    flt_area_similarity_threshold: float = Field(
        ...,
        alias="DETECCION_AREA_SIMILARITY_THRESHOLD",
        description="Umbral de similitud de area para agrupacion (0.0-1.0) - OBLIGATORIO"
    )
    flt_aspect_ratio_similarity_threshold: float = Field(
        ...,
        alias="DETECCION_ASPECT_RATIO_SIMILARITY_THRESHOLD",
        description="Umbral de similitud de aspect ratio (0.0-1.0) - OBLIGATORIO"
    )
    flt_compactness_similarity_threshold: float = Field(
        ...,
        alias="DETECCION_COMPACTNESS_SIMILARITY_THRESHOLD",
        description="Umbral de similitud de compactness (0.0-1.0) - OBLIGATORIO"
    )
    
    # Procesamiento de documentos - OBLIGATORIOS desde .env
    int_pdf_dpi: int = Field(..., alias="PDF_DPI", description="DPI para conversión de PDF a imagen - OBLIGATORIO")
    str_pdf_format: str = Field(..., alias="PDF_FORMAT", description="Formato de color PDF (RGB/GRAY) - OBLIGATORIO")
    str_temp_dir: str = Field(..., alias="TEMP_DIR", description="Directorio temporal - OBLIGATORIO")
    int_max_file_size_mb: int = Field(..., alias="MAX_FILE_SIZE_MB", description="Tamaño máximo de archivo en MB - OBLIGATORIO")
    
    # Timeout de procesamiento - OBLIGATORIO desde .env
    int_request_timeout_seconds: int = Field(..., alias="REQUEST_TIMEOUT_SECONDS", description="Timeout de request en segundos - OBLIGATORIO")
    
    # Configuración ONNX Runtime - OBLIGATORIOS desde .env
    bln_onnx_use_gpu: bool = Field(
        ...,
        alias="ONNX_USE_GPU",
        description="Habilitar uso de GPU para inferencia ONNX (requiere CUDA) - OBLIGATORIO"
    )
    str_onnx_execution_provider: str = Field(
        default="cpu",
        alias="ONNX_EXECUTION_PROVIDER",
        description="Execution provider ONNX: 'cpu', 'cuda', 'tensorrt', 'openvino' (default: cpu si no está en .env)"
    )
    int_onnx_intra_op_threads: int = Field(
        default=4,
        alias="ONNX_INTRA_OP_THREADS",
        description="Número de hilos intra-op para ONNX Runtime (default: 4). Ajustar según cores del contenedor."
    )
    int_onnx_inter_op_threads: int = Field(
        default=4,
        alias="ONNX_INTER_OP_THREADS",
        description="Número de hilos inter-op para ONNX Runtime (default: 4). Ajustar según cores del contenedor."
    )
    
    # Gestión de modelos ML - OBLIGATORIOS desde .env
    bln_model_keep_warm_enabled: bool = Field(
        ...,
        alias="MODEL_KEEP_WARM_ENABLED",
        description="Habilitar inferencias periódicas para mantener modelo cargado - OBLIGATORIO"
    )
    int_model_keep_warm_interval_seconds: int = Field(
        ...,
        alias="MODEL_KEEP_WARM_INTERVAL_SECONDS",
        description="Intervalo en segundos entre inferencias dummy para keep-warm - OBLIGATORIO"
    )
    int_model_max_idle_time_seconds: int = Field(
        ...,
        alias="MODEL_MAX_IDLE_TIME_SECONDS",
        description="Tiempo máximo de inactividad antes de descargar modelo - OBLIGATORIO"
    )
    bln_model_auto_management_enabled: bool = Field(
        default=False,
        alias="MODEL_AUTO_MANAGEMENT_ENABLED",
        description="Habilitar carga/descarga automática de modelos según uso"
    )
    bln_model_cleanup_on_shutdown: bool = Field(
        default=False,
        alias="MODEL_CLEANUP_ON_SHUTDOWN",
        description="Liberar recursos del modelo al apagar servicio"
    )

    @validator("flt_deteccion_confidence_threshold", "flt_iou_threshold", "flt_umbral_similitud_firmas", "flt_min_aspect_ratio", "flt_max_aspect_ratio")
    def get_validar_umbral(cls, flt_valor: float) -> float:
        """
        Valida que los umbrales esten entre 0 y 1 (excepto aspect ratios que pueden ser > 1).

        Args:
            flt_valor (float): Valor del umbral.

        Returns:
            float: Umbral validado.
        """
        if not 0.0 <= flt_valor <= 20.0:  # Permitir aspect ratios hasta 20
            raise ValueError("Los umbrales deben estar entre 0.0 y 20.0")
        return flt_valor

    @validator("str_modelo_path")
    def get_validar_modelo_path(cls, str_valor: str) -> str:
        """Valida que el modelo sea ONNX (formato requerido)."""
        if not str_valor:
            raise ValueError("YOLO_MODEL_PATH es obligatorio en .env")
        
        if not str_valor.endswith('.onnx'):
            raise ValueError(
                f"Solo se soporta formato ONNX (.onnx). Recibido: {str_valor}. "
                f"La migracion de PyTorch a ONNX es obligatoria. "
                f"Modelo debe ser YOLO11s convertido a ONNX."
            )
        return str_valor

    @property
    def get_str_modelo_path_absoluta(self) -> str:
        """Retorna la ruta absoluta del modelo."""
        if os.path.isabs(self.str_modelo_path):
            return self.str_modelo_path
        str_base_dir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        return os.path.join(str_base_dir, self.str_modelo_path)

    class Config:
        env_file = ENV_FILE if ENV_FILE else ".env"
        populate_by_name = True
        extra = "ignore"  # Ignorar campos extra del .env
