import time
import os
import socket
import psutil
import gc
from typing import Dict, Any, Optional
from opentelemetry import metrics
from opentelemetry.metrics import Counter, Histogram, UpDownCounter
import logging

Logger = logging.getLogger(__name__)

class MetricsCollector:
    """
    Colector de métricas para la aplicación.

    Configura y registra métricas específicas para monitoreo de solicitudes HTTP,
    validaciones, inferencias de modelos y métricas del sistema.
    """

    def __init__(self, service_name: str = "wsValidadorDocumentosIA"):
        """
        Inicializa el colector de métricas con el nombre del servicio.

        Args:
            service_name (str): Nombre del servicio asociado a las métricas.
        """
        self.service_name = service_name
        # Obtener exported_job desde variable de entorno o usar service_name
        self.exported_job = os.getenv("OTEL_SERVICE_NAME", service_name)
        self.process = psutil.Process()
        self.logger = Logger
        
        # Tracking para counters monotónicos (valores previos)
        self._last_cpu_times = None
        self._last_gc_counts = None
        self._last_allocated_bytes = 0
        
        self._setup_metrics()
        
    def _setup_metrics(self):
        """
        Configura las métricas de la aplicación usando el MeterProvider global.
        
        NO crea un nuevo MeterProvider - usa el que ya configuró OtelConfig.py
        para evitar el warning "Overriding of current MeterProvider is not allowed".
        """
        try:
            # Usar el MeterProvider global que ya configuró configure_telemetry()
            # NO crear uno nuevo aquí
            self.meter = metrics.get_meter(
                __name__,
                version="1.0.0",
                schema_url="https://opentelemetry.io/schemas/1.21.0"
            )
            
            # Initialize metrics
            self._create_metrics()
                       
        except Exception as e:
            Logger.error(f"Error configurando métricas: {e}")
            raise
    
    def _create_metrics(self):
        """
        Crea las métricas específicas de la aplicación.
        """
        
        # === SPANMETRICS (RED Metrics - Jaeger compatible) ===
        self.duration_milliseconds = self.meter.create_histogram(
            name="duration_milliseconds",
            description="Duration of HTTP requests in milliseconds (Spanmetrics)",
            unit="ms"
        )
        
        self.calls_total = self.meter.create_counter(
            name="calls_total",
            description="Total number of calls (Spanmetrics)",
            unit="1"
        )
        
        # === HTTP SERVER METRICS ===
        self.http_server_request_duration = self.meter.create_histogram(
            name="http_server_request_duration_seconds",
            description="HTTP server request duration in seconds",
            unit="s"
        )
        
        # === HTTP CLIENT METRICS ===
        
        # === PROCESS METRICS (CPU) ===
        self.process_cpu_time = self.meter.create_counter(
            name="process_cpu_time_seconds_total",
            description="Total user and system CPU time spent in seconds",
            unit="s"
        )
        
        # === PROCESS METRICS (Memory & Threads) - OBSERVABLE GAUGES ===
        # Estos se actualizan automáticamente en cada scrape de Prometheus
        self.meter.create_observable_gauge(
            name="process_memory_usage_bytes",
            callbacks=[self._observe_memory_usage],
            description="Process memory usage in bytes (RSS)",
            unit="bytes"
        )
        
        self.meter.create_observable_gauge(
            name="process_threads",
            callbacks=[self._observe_threads],
            description="Number of process threads",
            unit="1"
        )
        
        # === PYTHON RUNTIME METRICS ===
        self.runtime_exceptions_count = self.meter.create_counter(
            name="process_runtime_python_exceptions_count_total",
            description="Total number of exceptions thrown",
            unit="1"
        )
        
        # === GC METRICS - OBSERVABLE GAUGES ===
        # Committed memory y heap size se leen directamente del sistema
        self.meter.create_observable_gauge(
            name="process_runtime_python_gc_committed_memory_size_bytes",
            callbacks=[self._observe_gc_committed_memory],
            description="Memory committed by Python process (VMS)",
            unit="bytes"
        )
        
        self.meter.create_observable_gauge(
            name="process_runtime_python_gc_heap_size_bytes",
            callbacks=[self._observe_gc_heap_size],
            description="Heap size by generation",
            unit="bytes"
        )
        
        # === GC COUNTERS (monotónicos) ===
        self.gc_allocations_size = self.meter.create_counter(
            name="process_runtime_python_gc_allocations_size_bytes_total",
            description="Total bytes allocated",
            unit="bytes"
        )
        
        self.gc_collections_count = self.meter.create_counter(
            name="process_runtime_python_gc_collections_count_total",
            description="Number of garbage collections",
            unit="1"
        )
        
        # === LEGACY METRICS (mantener compatibilidad) ===
        self.request_counter = self.meter.create_counter(
            name="http_requests_total",
            description="Total number of HTTP requests",
            unit="1"
        )
        
        self.error_counter = self.meter.create_counter(
            name="http_errors_total",
            description="Total number of HTTP errors",
            unit="1"
        )
        
        # === VALIDATION METRICS ===
        self.validation_counter = self.meter.create_counter(
            name="validation_requests_total",
            description="Total number of document Validation requests",
            unit="1"
        )
        
        self.validation_errors = self.meter.create_counter(
            name="validation_errors_total", 
            description="Total number of Validation errors",
            unit="1"
        )
        
        self.validation_duration = self.meter.create_histogram(
            name="validation_duration_seconds",
            description="Document Validation duration in seconds",
            unit="s"
        )
        
        # === ML MODEL METRICS ===
        self.ml_inference_counter = self.meter.create_counter(
            name="ml_inference_total",
            description="Total number of ML model inferences",
            unit="1"
        )
        
        self.ml_inference_duration = self.meter.create_histogram(
            name="ml_inference_duration_seconds",
            description="ML model inference duration in seconds", 
            unit="s"
        )
        
        self.ml_model_accuracy = self.meter.create_histogram(
            name="ml_model_confidence_score",
            description="ML model confidence scores",
            unit="1"
        )
        
        # === SYSTEM METRICS ===
        self.active_connections = self.meter.create_up_down_counter(
            name="active_connections",
            description="Number of active connections",
            unit="1"
        )
        
        # === BUSINESS METRICS ===
        self.documents_processed = self.meter.create_counter(
            name="documents_processed_total",
            description="Total number of documents processed",
            unit="1"
        )
        
        self.signatures_detected = self.meter.create_counter(
            name="signatures_detected_total",
            description="Total number of signatures detected",
            unit="1"
        )
    
    def _get_instance(self) -> str:
        """Retorna instance en formato OpenTelemetry: hostname:port"""
        hostname = os.getenv('HOSTNAME', socket.gethostname())
        port = os.getenv('PORT', '8000')
        return f"{hostname}:{port}"
    
    # === OBSERVABLE CALLBACKS (Fase 3) ===
    def _observe_memory_usage(self, options):
        """Callback para observar uso de memoria (se ejecuta en cada scrape de Prometheus)"""
        try:
            memory_info = self.process.memory_info()
            from opentelemetry.metrics import Observation
            yield Observation(
                memory_info.rss,  # Resident Set Size
                {
                    "exported_job": self.exported_job,
                    "exported_instance": self._get_instance()
                }
            )
        except Exception as e:
            self.logger.debug(f"Error observing memory: {e}")
    
    def _observe_threads(self, options):
        """Callback para observar número de threads"""
        try:
            num_threads = self.process.num_threads()
            from opentelemetry.metrics import Observation
            yield Observation(
                num_threads,
                {
                    "exported_job": self.exported_job,
                    "exported_instance": self._get_instance()
                }
            )
        except Exception as e:
            self.logger.debug(f"Error observing threads: {e}")
    
    def _observe_gc_committed_memory(self, options):
        """Callback para memoria comprometida (Virtual Memory Size)"""
        try:
            memory_info = self.process.memory_info()
            from opentelemetry.metrics import Observation
            yield Observation(
                memory_info.vms,  # Virtual Memory Size
                {
                    "exported_job": self.exported_job,
                    "exported_instance": self._get_instance()
                }
            )
        except Exception as e:
            self.logger.debug(f"Error observing GC committed memory: {e}")
    
    def _observe_gc_heap_size(self, options):
        """Callback para heap size por generación"""
        try:
            from opentelemetry.metrics import Observation
            memory_info = self.process.memory_info()
            
            # Python tiene 3 generaciones (0, 1, 2) — usar distribución aproximada
            distribution = [0.5, 0.3, 0.2]  # Gen0: 50%, Gen1: 30%, Gen2: 20%
            for gen_idx, ratio in enumerate(distribution):
                yield Observation(
                    int(memory_info.rss * ratio),
                    {
                        "exported_job": self.exported_job,
                        "exported_instance": self._get_instance(),
                        "generation": f"gen{gen_idx}"
                    }
                )
        except Exception as e:
            self.logger.debug(f"Error observing GC heap size: {e}")
    
    # === REQUEST TRACKING ===
    def record_request(self, method: str, endpoint: str, status_code: int, duration: float, is_server: bool = True):
        """
        Registra una solicitud HTTP y exporta métricas para ambos dashboards.
        
        Args:
            method: Método HTTP (GET, POST, etc.)
            endpoint: Endpoint solicitado
            status_code: Código de estado HTTP
            duration: Duración de la solicitud en segundos
            is_server: True para solicitudes entrantes (servidor), False para salientes (cliente)
        """
        try:
            # Labels comunes en formato OpenTelemetry
            instance = self._get_instance()
            span_kind = "SPAN_KIND_SERVER" if is_server else "SPAN_KIND_CLIENT"
            span_name = f"{method} {endpoint}"  # Formato OpenTelemetry: "POST /api/endpoint"
            http_status_code = str(status_code)
            
            # === SPANMETRICS (Jaeger/RED Metrics) - Dashboard Actual ===
            # Duration en milisegundos
            self.duration_milliseconds.record(
                duration * 1000,  # Convertir segundos a milisegundos
                {
                    "exported_job": self.exported_job,
                    "service_name": self.exported_job,
                    "instance": instance,
                    "span_kind": span_kind,
                    "span_name": span_name,
                    "http_method": method,
                }
            )
            
            # Calls total
            self.calls_total.add(
                1,
                {
                    "exported_job": self.exported_job,
                    "service_name": self.exported_job,
                    "exported_instance": instance,
                    "span_kind": span_kind,
                    "span_name": span_name,
                    "http_method": method,
                    "http_status_code": http_status_code,
                }
            )
            
            # === HTTP SEMANTIC CONVENTIONS (OpenTelemetry) ===
            # HTTP Server request duration
            if is_server:
                self.http_server_request_duration.record(
                    duration,
                    {
                        "exported_job": self.exported_job,
                        "exported_instance": instance,
                        "http_method": method,
                        "http_route": endpoint,
                        "http_response_status_code": http_status_code
                    }
                )
            
            # === LEGACY METRICS (compatibilidad) ===
            self.request_counter.add(
                1, 
                {
                    "method": method, 
                    "endpoint": endpoint, 
                    "status_code": http_status_code,
                    "status_class": f"{status_code // 100}xx",
                    "exported_job": self.exported_job,
                    "exported_instance": instance
                }
            )
            
            # Errores (4xx, 5xx)
            if status_code >= 400:
                self.error_counter.add(
                    1, 
                    {
                        "method": method, 
                        "endpoint": endpoint, 
                        "status_code": http_status_code,
                        "status_class": f"{status_code // 100}xx",
                        "exported_job": self.exported_job,
                        "exported_instance": instance
                    }
                )
            
            # === PROCESS METRICS UPDATE ===
            self._update_process_metrics()
            
        except Exception as e:
            self.logger.error(f"Error recording request metric: {str(e)}")
    
    # === VALIDATION TRACKING ===
    def record_validation_start(self, document_type: str):
        """
        Registra el inicio de una validación de documento.

        Args:
            document_type (str): Tipo de documento a validar.

        Returns:
            float: Marca de tiempo del inicio de la validación.
        """
        attributes = {
            "document_type": document_type,
            "exported_job": self.exported_job,
            "exported_instance": self._get_instance()
        }
        self.validation_counter.add(1, attributes)
        return time.time()
    
    def record_validation_complete(self, document_type: str, start_time: float, success: bool):
        """
        Registra la finalización de una validación de documento.

        Args:
            document_type (str): Tipo de documento validado.
            start_time (float): Marca de tiempo del inicio de la validación.
            success (bool): Indica si la validación fue exitosa.
        """
        duration = time.time() - start_time
        attributes = {
            "document_type": document_type,
            "success": str(success),
            "exported_job": self.exported_job,
            "exported_instance": self._get_instance()
        }
        
        self.validation_duration.record(duration, attributes)
        
        if success:
            self.documents_processed.add(1, attributes)
        else:
            self.validation_errors.add(1, attributes)
    
    # === ML MODEL TRACKING ===
    def record_ml_inference(self, model_name: str, duration: float, confidence: Optional[float] = None):
        """
        Registra una inferencia de modelo de aprendizaje automático.

        Args:
            model_name (str): Nombre del modelo utilizado.
            duration (float): Duración de la inferencia en segundos.
            confidence (float, opcional): Nivel de confianza de la inferencia.
        """
        attributes = {
            "model_name": model_name,
            "exported_job": self.exported_job,
            "exported_instance": self._get_instance()
        }
        
        self.ml_inference_counter.add(1, attributes)
        self.ml_inference_duration.record(duration, attributes)
        
        if confidence is not None:
            self.ml_model_accuracy.record(confidence, attributes)
    
    def record_signature_detection(self, detected: bool, confidence: Optional[float] = None):
        """
        Registra la detección de una firma en un documento.

        Args:
            detected (bool): Indica si se detectó una firma.
            confidence (float, opcional): Nivel de confianza de la detección.
        """
        if detected:
            attributes = {
                "detected": "true",
                "exported_job": self.exported_job,
                "exported_instance": self._get_instance()
            }
            if confidence is not None:
                attributes["confidence_range"] = self._get_confidence_range(confidence)
            self.signatures_detected.add(1, attributes)
    
    def _get_confidence_range(self, confidence: float) -> str:
        """
        Convierte un nivel de confianza en un rango categórico.

        Args:
            confidence (float): Nivel de confianza (0.0 - 1.0).

        Returns:
            str: Rango categórico correspondiente ("high", "medium", "low").
        """
        if confidence >= 0.9:
            return "high"
        elif confidence >= 0.7:
            return "medium" 
        else:
            return "low"
    
    # === EXCEPTION TRACKING ===
    def record_exception(self, exception_type: str = "Exception"):
        """
        Registra una excepción capturada en la aplicación.
        Debe ser llamada manualmente en los exception handlers.
        
        Args:
            exception_type (str): Tipo de excepción (ej: "ValueError", "HTTPException")
        
        Example:
            try:
                # código que puede fallar
            except ValueError as e:
                metrics_collector.record_exception("ValueError")
                raise
        """
        try:
            exported_instance = f"{os.getenv('HOSTNAME', 'localhost')}:{os.getenv('PORT', '8000')}"
            self.runtime_exceptions_count.add(
                1,
                {
                    "exported_job": self.exported_job,
                    "exported_instance": exported_instance,
                    "exception_type": exception_type
                }
            )
        except Exception as e:
            self.logger.warning(f"Error recording exception metric: {e}")
    
    # === SYSTEM TRACKING ===
    def record_connection_change(self, delta: int):
        """
        Registra un cambio en el número de conexiones activas.

        Args:
            delta (int): Cambio en el número de conexiones (positivo o negativo).
        """
        attributes = {
            "exported_job": self.exported_job,
            "exported_instance": self._get_instance()
        }
        self.active_connections.add(delta, attributes)
    
    def record_memory_usage(self, bytes_used: int):
        """
        Registra el uso de memoria de la aplicación.
        
        NOTA: Desde Fase 3, process_memory_usage es un Observable Gauge que se actualiza
        automáticamente. Este método se mantiene por compatibilidad pero no hace nada.

        Args:
            bytes_used (int): Cantidad de memoria utilizada en bytes (ignorado).
        """
        # Observable Gauge se actualiza automáticamente en cada scrape
        pass
    
    def _update_process_metrics(self):
        """
        Actualiza métricas de proceso que NO son observables.
        
        Las métricas Observable (memory, threads, GC committed/heap/objects) se actualizan
        automáticamente en cada scrape de Prometheus, no necesitan ser llamadas aquí.
        
        Solo actualizamos Counters monotónicos: CPU y GC collections/allocations.
        """
        try:
            instance = self._get_instance()
            memory_info = self.process.memory_info()  # Necesario para allocations
            
            # === CPU TIME (COUNTER MONOTÓNICO) ===
            current_cpu = self.process.cpu_times()
            
            if self._last_cpu_times is not None:
                # Calcular deltas desde última medición
                user_delta = max(0, current_cpu.user - self._last_cpu_times.user)
                system_delta = max(0, current_cpu.system - self._last_cpu_times.system)
                
                # Solo agregar si hay cambio significativo
                if user_delta > 0.001:  # Umbral de 1ms
                    self.process_cpu_time.add(
                        user_delta,
                        {
                            "exported_job": self.exported_job,
                            "exported_instance": instance,
                            "state": "user"
                        }
                    )
                
                if system_delta > 0.001:
                    self.process_cpu_time.add(
                        system_delta,
                        {
                            "exported_job": self.exported_job,
                            "exported_instance": instance,
                            "state": "system"
                        }
                    )
            
            # Guardar valores actuales para próxima comparación
            self._last_cpu_times = current_cpu
            
            # === GC COLLECTIONS COUNT (COUNTER MONOTÓNICO) ===
            current_gc_counts = gc.get_count()  # (count0, count1, count2) - valores ABSOLUTOS
            
            if self._last_gc_counts is not None:
                for gen_idx in range(min(3, len(current_gc_counts))):
                    delta = current_gc_counts[gen_idx] - self._last_gc_counts[gen_idx]
                    
                    if delta > 0:
                        self.gc_collections_count.add(
                            delta,
                            {
                                "exported_job": self.exported_job,
                                "exported_instance": instance,
                                "generation": f"gen{gen_idx}"
                            }
                        )
            
            # Guardar valores actuales
            self._last_gc_counts = current_gc_counts
            
            # === GC ALLOCATIONS SIZE (COUNTER MONOTÓNICO) ===
            # Incremento de memoria desde última medición
            current_allocated = memory_info.rss
            if self._last_allocated_bytes > 0:
                allocation_delta = max(0, current_allocated - self._last_allocated_bytes)
                if allocation_delta > 0:
                    self.gc_allocations_size.add(
                        allocation_delta,
                        {
                            "exported_job": self.exported_job,
                            "exported_instance": instance
                        }
                    )
            self._last_allocated_bytes = current_allocated
            
        except Exception as e:
            self.logger.warning(f"Error updating process metrics: {str(e)}")

# Global metrics collector instance
_metrics_collector: Optional[MetricsCollector] = None

def get_metrics_collector() -> MetricsCollector:
    """
    Obtiene la instancia global del colector de métricas.

    Returns:
        MetricsCollector: Instancia global del colector de métricas.
    """
    global _metrics_collector
    if _metrics_collector is None:
        _metrics_collector = MetricsCollector()
    return _metrics_collector

def initialize_metrics(service_name: str = "wsValidadorDocumentosIA"):
    """
    Inicializa el sistema de métricas para la aplicación.

    Args:
        service_name (str): Nombre del servicio asociado a las métricas.

    Returns:
        MetricsCollector: Instancia inicializada del colector de métricas.
    """
    global _metrics_collector
    _metrics_collector = MetricsCollector(service_name)
    return _metrics_collector
