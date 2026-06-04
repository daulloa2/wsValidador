"""
Servicio para mantener modelos ML cargados mediante inferencias periódicas.

Este módulo evita cold starts ejecutando inferencias dummy a intervalos regulares,
manteniendo los modelos en memoria/GPU listos para respuestas rápidas.
"""

import asyncio
import contextlib
import gc
import logging
import time
from typing import Optional, Callable
from datetime import datetime

from src.Infrastructure.Config import ConfiguracionSistema
from src.Domain.Ports.DetectorFirmasPort import IDetectorFirmas
from src.Domain.Entities.DocumentoIA import DocumentoIA
from PIL import Image
import numpy as np


Logger = logging.getLogger(__name__)


class ModelKeepWarmService:
    """
    Servicio para mantener modelos ML activos mediante inferencias periódicas.
    
    Características:
    - Inferencias dummy cada N segundos (configurable)
    - Evita cold starts tras períodos de inactividad
    - Monitorea tiempo de última inferencia real
    - Ajusta frecuencia según configuración
    - Lifecycle management (start/stop limpio)
    """
    
    def __init__(
        self,
        configuracion: ConfiguracionSistema,
        detector_firmas_factory: Callable[[], IDetectorFirmas]
    ):
        """
        Inicializa el servicio de keep-warm.
        
        Args:
            configuracion: Configuración del sistema con parámetros MODEL_*
            detector_firmas_factory: Factory function para obtener el detector (lazy)
        """
        self.configuracion = configuracion
        self._detector_firmas_factory = detector_firmas_factory
        self._detector_firmas: Optional[IDetectorFirmas] = None
        
        # Configuración desde .env
        self.enabled = configuracion.obj_ia.bln_model_keep_warm_enabled
        self.interval_seconds = configuracion.obj_ia.int_model_keep_warm_interval_seconds
        self.max_idle_time = configuracion.obj_ia.int_model_max_idle_time_seconds
        
        # Estado interno
        self._task: Optional[asyncio.Task] = None
        self._running = False
        self._shutdown_event = asyncio.Event()
        self._last_real_inference_time: Optional[float] = None
        self._keep_warm_count = 0
        self._dummy_image: Optional[DocumentoIA] = None
        
        Logger.info(
            f"[KEEP-WARM] Servicio inicializado - "
            f"Enabled: {self.enabled}, "
            f"Interval: {self.interval_seconds}s, "
            f"Max Idle: {self.max_idle_time}s"
        )
    
    def _create_dummy_image(self) -> DocumentoIA:
        """
        Crea una imagen dummy para inferencias de keep-warm.
        
        Returns:
            DocumentoIA con imagen sintética RGB del tamaño esperado por YOLO
        """
        # Crear imagen RGB del tamaño configurado para YOLO
        image_size = self.configuracion.obj_ia.int_image_size
        
        # Imagen con patrón de ruido para simular documento
        # Usar numpy.random.Generator con seed fijo para reproducibilidad
        rng = np.random.default_rng(seed=42)
        np_array = rng.integers(200, 255, (image_size, image_size, 3), dtype=np.uint8)
        pil_image = Image.fromarray(np_array, mode='RGB')
        
        # Crear DocumentoIA con campos requeridos para evitar validación
        documento = DocumentoIA(
            str_nombre_archivo="keep_warm_dummy.jpg",
            str_ruta_archivo="/tmp/keep_warm_dummy.jpg",  # Ruta dummy (no se usa en disco)
            int_tamanio_bytes=image_size * image_size * 3  # Tamaño aproximado de la imagen RGB
        )
        documento.lst_imagenes_rgb = [pil_image]
        documento.int_num_paginas = 1
        
        return documento
    
    async def _keep_warm_loop(self):
        """
        Loop principal que ejecuta inferencias periódicas.
        
        Se ejecuta en background mientras el servicio esté activo.
        """
        Logger.info("[KEEP-WARM] Loop iniciado")
        
        # Obtener detector de forma lazy (ya inicializado)
        if self._detector_firmas is None:
            self._detector_firmas = self._detector_firmas_factory()
        
        # Crear imagen dummy una sola vez
        self._dummy_image = self._create_dummy_image()
        
        while not self._shutdown_event.is_set():
            try:
                # Verificar si necesitamos keep-warm
                should_run = self._should_run_keep_warm()
                
                if should_run:
                    start_time = time.time()
                    
                    # Ejecutar inferencia dummy usando método correcto
                    # bln_is_warmup=True para omitir métricas Prometheus
                    await self._detector_firmas.add_detectar_firmas_pil(
                        self._dummy_image.lst_imagenes_rgb[0],
                        bln_is_warmup=True
                    )
                    
                    elapsed = time.time() - start_time
                    self._keep_warm_count += 1
                    
                    # Liberar fragmentos de memoria de numpy/tensores
                    gc.collect(generation=0)
                    
                    Logger.debug(
                        f"[KEEP-WARM] Inferencia dummy #{self._keep_warm_count} "
                        f"completada en {elapsed:.3f}s"
                    )
                else:
                    Logger.debug("[KEEP-WARM] Saltando inferencia (modelo activo recientemente)")
                
                # Esperar intervalo configurado o shutdown
                try:
                    await asyncio.wait_for(
                        self._shutdown_event.wait(),
                        timeout=self.interval_seconds
                    )
                    break  # Shutdown señalado
                except asyncio.TimeoutError:
                    continue  # Timeout normal, continuar loop
                    
            except asyncio.CancelledError:
                Logger.info("[KEEP-WARM] Loop cancelado")
                raise  # Re-raise CancelledError para propagación correcta
            except Exception as e:
                Logger.error(
                    f"[KEEP-WARM] Error en inferencia dummy: {type(e).__name__}: {e}",
                    exc_info=True
                )
                # Continuar a pesar del error
                await asyncio.sleep(self.interval_seconds)
        
        Logger.info(
            f"[KEEP-WARM] Loop finalizado - "
            f"Total inferencias dummy: {self._keep_warm_count}"
        )
    
    def _should_run_keep_warm(self) -> bool:
        """
        Determina si debe ejecutarse una inferencia de keep-warm.
        
        Lógica optimizada para reducir consumo en idle:
        - Si NO ha habido inferencias reales, el modelo ya está caliente
          del startup warmup (ModelWarmupService) - NO ejecutar dummies.
        - Solo ejecutar dummies cuando hay actividad real reciente (modelo en uso)
          y el tiempo de inactividad supera max_idle_time.
        
        Returns:
            True si debe ejecutarse, False si no es necesario
        """
        # Si max_idle_time es 0, siempre ejecutar (no hay límite de inactividad)
        if self.max_idle_time == 0:
            return True
        
        # Sin inferencias reales: modelo caliente del startup warmup, no gastar CPU
        if self._last_real_inference_time is None:
            return False
        
        # Calcular tiempo desde última inferencia real
        idle_time = time.time() - self._last_real_inference_time
        
        # Solo ejecutar si excede el tiempo máximo de inactividad
        return idle_time >= self.max_idle_time
    
    def notify_real_inference(self):
        """
        Notifica que se ha ejecutado una inferencia real (no dummy).
        
        Debe ser llamado por el detector después de cada inferencia de usuario.
        Esto permite que keep-warm sea inteligente y no ejecute dummies innecesarios.
        """
        self._last_real_inference_time = time.time()
        Logger.debug("[KEEP-WARM] Inferencia real detectada, actualizando timestamp")
    
    async def start(self):
        """
        Inicia el servicio de keep-warm.
        
        No hace nada si keep-warm está deshabilitado en configuración.
        """
        if not self.enabled:
            Logger.info("[KEEP-WARM] Servicio deshabilitado en configuración (MODEL_KEEP_WARM_ENABLED=false)")
            return
        
        if self._running:
            Logger.warning("[KEEP-WARM] Servicio ya está corriendo")
            return
        
        self._running = True
        self._shutdown_event.clear()
        
        # Crear y lanzar task en background
        self._task = asyncio.create_task(self._keep_warm_loop())
        
        # Checkpoint para que el método sea realmente async
        await asyncio.sleep(0)
        
        Logger.info(
            f"[KEEP-WARM] Servicio iniciado - "
            f"Ejecutando cada {self.interval_seconds}s"
        )
    
    async def stop(self):
        """
        Detiene el servicio de keep-warm de forma limpia.
        
        Espera a que el loop actual termine antes de retornar.
        """
        if not self._running:
            Logger.debug("[KEEP-WARM] Servicio no está corriendo")
            return
        
        Logger.info("[KEEP-WARM] Deteniendo servicio...")
        
        # Señalar shutdown
        self._shutdown_event.set()
        
        # Esperar a que termine el task
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=5.0)
            except asyncio.TimeoutError:
                Logger.warning("[KEEP-WARM] Timeout esperando finalización, cancelando task")
                self._task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._task
        
        # Liberar imagen dummy
        if self._dummy_image and hasattr(self._dummy_image, 'lst_imagenes_rgb'):
            for img in (self._dummy_image.lst_imagenes_rgb or []):
                try:
                    img.close()
                except Exception:
                    pass
            self._dummy_image = None
        
        self._running = False
        self._task = None
        
        Logger.info("[KEEP-WARM] Servicio detenido")
    
    def get_stats(self) -> dict:
        """
        Obtiene estadísticas del servicio.
        
        Returns:
            Diccionario con métricas del servicio
        """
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
