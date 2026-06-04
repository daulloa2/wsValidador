"""
Logger estructurado para métricas de performance.

Proporciona context managers para medir y loggear
tiempos de ejecución de etapas de procesamiento con formato estructurado.
"""

import logging
import time
from contextlib import contextmanager
from typing import Dict, Any, Optional


class PerformanceLogger:
    """
    Logger estructurado para métricas de performance.
    
    Permite medir y loggear tiempos de ejecución de forma granular
    con metadata adicional para facilitar análisis.
    """
    
    def __init__(self, logger_name: str = "performance"):
        """
        Inicializa el logger de performance.
        
        Args:
            logger_name: Nombre del logger (default: "performance")
        """
        self.logger = logging.getLogger(logger_name)
        self._stage_times: Dict[str, float] = {}
    
    @contextmanager
    def track_stage(self, stage_name: str, metadata: Optional[Dict[str, Any]] = None):
        """
        Context manager para medir y loggear etapas de procesamiento.
        
        Args:
            stage_name: Nombre de la etapa
            metadata: Metadata adicional para incluir en el log
            
        Ejemplo:
            >>> perf = PerformanceLogger()
            >>> with perf.track_stage("ocr_processing", {"pages": 5}):
            ...     # código a medir
            ...     pass
        """
        metadata = metadata or {}
        start = time.perf_counter()
        
        try:
            yield
        finally:
            duration_ms = (time.perf_counter() - start) * 1000
            self._stage_times[stage_name] = duration_ms
            
            # Construir mensaje estructurado
            metadata_str = ", ".join(f"{k}={v}" for k, v in metadata.items())
            log_message = f"[PERF] {stage_name}: {duration_ms:.2f}ms"
            if metadata_str:
                log_message += f" | {metadata_str}"
            
            self.logger.info(
                log_message,
                extra={
                    "stage": stage_name,
                    "duration_ms": duration_ms,
                    "perf_metric": True,
                    **metadata
                }
            )
    
    def log_summary(self, operation_name: str):
        """
        Loggea un resumen de todas las etapas medidas.
        
        Args:
            operation_name: Nombre de la operación completa
        """
        if not self._stage_times:
            return
        
        total_time = sum(self._stage_times.values())
        
        # Construir desglose
        breakdown = " | ".join(
            f"{stage}={time:.0f}ms"
            for stage, time in self._stage_times.items()
        )
        
        self.logger.info(
            f"[PERF TOTAL] {operation_name}: {total_time:.1f}ms | "
            f"Desglose: {breakdown}",
            extra={
                "operation": operation_name,
                "total_duration_ms": total_time,
                "stage_times": self._stage_times.copy(),
                "perf_summary": True
            }
        )
