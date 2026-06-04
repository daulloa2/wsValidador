"""
Metricas de Prometheus para monitoreo de inferencia ONNX.

Proporciona metricas detalladas de rendimiento, latencia y detecciones
para el sistema de deteccion de firmas con ONNX Runtime.
"""

from prometheus_client import Counter, Histogram, Gauge, Info
import logging

logger = logging.getLogger(__name__)


# ==============================================================================
# METRICAS DE INFERENCIA ONNX
# ==============================================================================

# Histogram de tiempo de inferencia
onnx_inference_duration_seconds = Histogram(
    'onnx_inference_duration_seconds',
    'Tiempo de inferencia ONNX en segundos',
    buckets=[0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0]
)

# Counter de total de inferencias
onnx_inferences_total = Counter(
    'onnx_inferences_total',
    'Total de inferencias ONNX ejecutadas',
    ['status']  # success, error, timeout
)

# Counter de detecciones por rango de confianza
onnx_detections_by_confidence = Counter(
    'onnx_detections_by_confidence_total',
    'Total de detecciones por rango de confianza',
    ['confidence_range']  # 0.0-0.3, 0.3-0.5, 0.5-0.7, 0.7-0.9, 0.9-1.0
)

# Gauge de detecciones en ultima inferencia
onnx_detections_last_inference = Gauge(
    'onnx_detections_last_inference',
    'Numero de detecciones en la ultima inferencia'
)

# Counter de errores de inferencia
onnx_inference_errors_total = Counter(
    'onnx_inference_errors_total',
    'Total de errores en inferencia ONNX',
    ['error_type']  # model_load, preprocessing, inference, postprocessing, timeout
)

# Gauge de uso de memoria del modelo
onnx_model_memory_bytes = Gauge(
    'onnx_model_memory_bytes',
    'Memoria utilizada por el modelo ONNX en bytes'
)

# Info del modelo cargado
onnx_model_info = Info(
    'onnx_model',
    'Informacion del modelo ONNX cargado'
)

# ==============================================================================
# FUNCIONES HELPER PARA REGISTRAR METRICAS
# ==============================================================================

def record_inference_success(duration_seconds: float, num_detections: int):
    """
    Registra una inferencia exitosa.
    
    Args:
        duration_seconds: Duracion total de la inferencia
        num_detections: Numero de detecciones encontradas
    """
    onnx_inference_duration_seconds.observe(duration_seconds)
    onnx_inferences_total.labels(status='success').inc()
    onnx_detections_last_inference.set(num_detections)
    
    logger.debug(
        f"Metrica registrada: inferencia exitosa en {duration_seconds:.3f}s, "
        f"{num_detections} detecciones"
    )


def record_inference_error(error_type: str):
    """
    Registra un error en inferencia.
    
    Args:
        error_type: Tipo de error (preprocessing, inference, postprocessing, timeout)
    """
    onnx_inferences_total.labels(status='error').inc()
    onnx_inference_errors_total.labels(error_type=error_type).inc()
    
    logger.warning(f"Metrica registrada: error de tipo {error_type}")


def record_inference_timeout():
    """Registra un timeout en inferencia."""
    onnx_inferences_total.labels(status='timeout').inc()
    onnx_inference_errors_total.labels(error_type='timeout').inc()
    
    logger.warning("Metrica registrada: timeout en inferencia")


def record_detections_by_confidence(detections_with_confidence: list):
    """
    Registra detecciones por rangos de confianza.
    
    Args:
        detections_with_confidence: Lista de tuplas (bbox, confidence)
    """
    for _, confidence in detections_with_confidence:
        if confidence < 0.3:
            range_label = '0.0-0.3'
        elif confidence < 0.5:
            range_label = '0.3-0.5'
        elif confidence < 0.7:
            range_label = '0.5-0.7'
        elif confidence < 0.9:
            range_label = '0.7-0.9'
        else:
            range_label = '0.9-1.0'
        
        onnx_detections_by_confidence.labels(confidence_range=range_label).inc()


def set_model_info(
    model_path: str,
    input_shape: tuple,
    providers: list,
    file_size_mb: float,
    model_version: str = "unknown",
    model_checksum: str = "unknown"
):
    """
    Registra informacion del modelo cargado incluyendo versionado formal.
    
    Args:
        model_path: Ruta al modelo
        input_shape: Shape de entrada del modelo
        providers: Providers de ONNX Runtime
        file_size_mb: Tamaño del archivo en MB
        model_version: Version formal del modelo (e.g. "v1.0", desde YOLO_MODEL_VERSION)
        model_checksum: SHA-256 checksum del archivo .onnx
    """
    onnx_model_info.info({
        'model_path': str(model_path),
        'input_shape': str(input_shape),
        'providers': ','.join(providers),
        'file_size_mb': f'{file_size_mb:.2f}',
        'model_version': str(model_version),
        'model_checksum': str(model_checksum)
    })
    
    # Estimar memoria del modelo (aproximado)
    onnx_model_memory_bytes.set(file_size_mb * 1024 * 1024)
    
    logger.info(
        f"Metricas del modelo registradas: {model_path}, "
        f"version={model_version}, checksum={model_checksum[:16]}..., "
        f"size={file_size_mb:.2f}MB, providers={providers}"
    )


# ==============================================================================
# FUNCIONES DE UTILIDAD
# ==============================================================================

def reset_all_metrics():
    """Reinicia todas las metricas (util para testing)."""
    logger.warning("Reiniciando todas las metricas de Prometheus")
    # Los Counters no se pueden reiniciar, solo Gauges
    onnx_detections_last_inference.set(0)
    onnx_model_memory_bytes.set(0)
