"""
Servicio para mantener Tesseract OCR cargado mediante inferencias periodicas.

Este modulo evita cold starts del motor OCR ejecutando inferencias dummy
a intervalos regulares, manteniendo Tesseract en memoria listo para respuestas rapidas.
"""

import asyncio
import contextlib
import gc
import logging
import time
import numpy as np
import cv2
from typing import Optional, Callable
from datetime import datetime

from src.Infrastructure.Config import ConfiguracionSistema
from src.Domain.Ports.ProcesadorOCRPort import IProcesadorOCR


Logger = logging.getLogger(__name__)


class OCRKeepWarmService:
    """
    Servicio para mantener Tesseract OCR activo mediante inferencias periodicas.
    
    Caracteristicas:
    - Inferencias dummy cada N segundos (configurable via OCR_KEEP_WARM_INTERVAL_SECONDS)
    - Evita cold starts tras periodos de inactividad
    - Monitorea tiempo de ultima inferencia real
    - Lifecycle management (start/stop limpio)
    """
    
    def __init__(
        self,
        configuracion: ConfiguracionSistema,
        procesador_ocr_factory: Callable[[], IProcesadorOCR]
    ):
        """
        Inicializa el servicio de keep-warm para OCR.
        
        Args:
            configuracion: Configuracion del sistema con parametros OCR_KEEP_WARM_*
            procesador_ocr_factory: Factory function para obtener el procesador OCR (lazy)
        """
        self.configuracion = configuracion
        self._procesador_ocr_factory = procesador_ocr_factory
        self._procesador_ocr: Optional[IProcesadorOCR] = None
        
        # Configuracion desde .env
        self.enabled = configuracion.obj_ocr.bln_ocr_keep_warm_enabled
        self.interval_seconds = configuracion.obj_ocr.int_ocr_keep_warm_interval_seconds
        self.max_idle_time = configuracion.obj_ocr.int_ocr_max_idle_time_seconds
        
        # Estado interno
        self._task: Optional[asyncio.Task] = None
        self._running = False
        self._shutdown_event = asyncio.Event()
        self._last_real_inference_time: Optional[float] = None
        self._keep_warm_count = 0
        self._dummy_image: Optional[np.ndarray] = None
        
        Logger.info(
            f"[OCR-KEEP-WARM] Servicio inicializado - "
            f"Enabled: {self.enabled}, "
            f"Interval: {self.interval_seconds}s, "
            f"Max Idle: {self.max_idle_time}s"
        )
    
    def _create_dummy_image(self) -> np.ndarray:
        """
        Crea una imagen dummy para inferencias OCR de keep-warm.
        
        Returns:
            numpy array con imagen sintetica de texto para Tesseract
        """
        # Crear imagen 200x100 blanca con texto negro
        arr_dummy = np.ones((100, 200, 3), dtype=np.uint8) * 255
        cv2.putText(arr_dummy, "KEEP WARM OCR", (10, 50), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
        return arr_dummy
    
    async def _keep_warm_loop(self):
        """
        Loop principal que ejecuta inferencias OCR periodicas.
        """
        Logger.info("[OCR-KEEP-WARM] Loop iniciado")
        
        # Obtener procesador OCR de forma lazy
        if self._procesador_ocr is None:
            self._procesador_ocr = self._procesador_ocr_factory()
        
        # Crear imagen dummy una sola vez
        self._dummy_image = self._create_dummy_image()
        
        while not self._shutdown_event.is_set():
            try:
                should_run = self._should_run_keep_warm()
                
                if should_run:
                    start_time = time.time()
                    
                    # Ejecutar inferencia OCR dummy usando el procesador
                    loop = asyncio.get_running_loop()
                    await loop.run_in_executor(
                        None,
                        self._ejecutar_ocr_dummy
                    )
                    
                    elapsed = time.time() - start_time
                    self._keep_warm_count += 1
                    
                    # Liberar memoria del subproceso Tesseract
                    gc.collect(generation=0)
                    
                    Logger.debug(
                        f"[OCR-KEEP-WARM] Inferencia dummy #{self._keep_warm_count} "
                        f"completada en {elapsed:.3f}s"
                    )
                else:
                    Logger.debug("[OCR-KEEP-WARM] Saltando inferencia (OCR activo recientemente)")
                
                # Esperar intervalo configurado o shutdown
                try:
                    await asyncio.wait_for(
                        self._shutdown_event.wait(),
                        timeout=self.interval_seconds
                    )
                    break  # Shutdown senalado
                except asyncio.TimeoutError:
                    continue  # Timeout normal, continuar loop
                    
            except asyncio.CancelledError:
                Logger.info("[OCR-KEEP-WARM] Loop cancelado")
                raise
            except Exception as e:
                Logger.error(
                    f"[OCR-KEEP-WARM] Error en inferencia dummy: {type(e).__name__}: {e}",
                    exc_info=True
                )
                await asyncio.sleep(self.interval_seconds)
        
        Logger.info(
            f"[OCR-KEEP-WARM] Loop finalizado - "
            f"Total inferencias dummy: {self._keep_warm_count}"
        )
    
    def _ejecutar_ocr_dummy(self):
        """Ejecuta OCR dummy sincrono (para run_in_executor)."""
        try:
            import pytesseract
            pytesseract.image_to_string(self._dummy_image, lang='spa')
        except Exception:
            # Ignorar errores en dummy - el objetivo es mantener Tesseract cargado
            pass
    
    def _should_run_keep_warm(self) -> bool:
        """
        Determina si debe ejecutarse una inferencia de keep-warm.
        
        Lógica optimizada: si no hay inferencias reales, el motor ya está
        caliente del precalentamiento al startup - no gastar recursos.
        """
        if self.max_idle_time == 0:
            return True
        
        # Sin inferencias reales: motor caliente del startup, no gastar CPU
        if self._last_real_inference_time is None:
            return False
        
        idle_time = time.time() - self._last_real_inference_time
        return idle_time >= self.max_idle_time
    
    def notify_real_inference(self):
        """
        Notifica que se ha ejecutado una inferencia OCR real.
        Permite que keep-warm sea inteligente y no ejecute dummies innecesarios.
        """
        self._last_real_inference_time = time.time()
        Logger.debug("[OCR-KEEP-WARM] Inferencia OCR real detectada, actualizando timestamp")
    
    async def start(self):
        """Inicia el servicio de keep-warm para OCR."""
        if not self.enabled:
            Logger.info("[OCR-KEEP-WARM] Servicio deshabilitado (OCR_KEEP_WARM_ENABLED=false)")
            return
        
        if self._running:
            Logger.warning("[OCR-KEEP-WARM] Servicio ya esta corriendo")
            return
        
        self._running = True
        self._shutdown_event.clear()
        self._task = asyncio.create_task(self._keep_warm_loop())
        await asyncio.sleep(0)
        
        Logger.info(
            f"[OCR-KEEP-WARM] Servicio iniciado - Ejecutando cada {self.interval_seconds}s"
        )
    
    async def stop(self):
        """Detiene el servicio de keep-warm de forma limpia."""
        if not self._running:
            Logger.debug("[OCR-KEEP-WARM] Servicio no esta corriendo")
            return
        
        Logger.info("[OCR-KEEP-WARM] Deteniendo servicio...")
        self._shutdown_event.set()
        
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=5.0)
            except asyncio.TimeoutError:
                Logger.warning("[OCR-KEEP-WARM] Timeout esperando finalizacion, cancelando task")
                self._task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._task
        
        self._running = False
        self._task = None
        Logger.info("[OCR-KEEP-WARM] Servicio detenido")
    
    def get_stats(self) -> dict:
        """Obtiene estadisticas del servicio."""
        return {
            "enabled": self.enabled,
            "running": self._running,
            "interval_seconds": self.interval_seconds,
            "max_idle_time_seconds": self.max_idle_time,
            "keep_warm_count": self._keep_warm_count,
            "last_real_inference": (
                datetime.fromtimestamp(self._last_real_inference_time).isoformat()
                if self._last_real_inference_time else None
            )
        }
