"""
Servicio para precalentar modelos de IA durante el startup de la aplicacion.

Este modulo ejecuta inferencias dummy para reducir la latencia del primer request real. El primer request a un modelo YOLO suele ser lento debido a la carga del modelo, inicializacion de GPU/CUDA y compilacion JIT de operaciones. El warm-up ejecuta una inferencia dummy en el startup para que los requests reales sean mas rapidos.
"""

import logging
import time
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image, ImageDraw
from src.Infrastructure.Common.PathHelper import PathHelper


Logger = logging.getLogger(__name__)


class ModelWarmupService:
    """
    Servicio para precalentar modelos de IA durante el startup.

    Attributes:
        _logger: Logger del servicio.
    """
    
    def __init__(self):
        """
        Inicializa el servicio de warm-up.
        """
        self._logger = Logger
    
    async def warmup_yolo_model(self, detector, iterations: int = 5) -> bool:
        """
        Precalienta el modelo YOLO con una imagen dummy.
        
        OPTIMIZACION: Ejecuta multiples iteraciones para:
        - Compilacion JIT de kernels ONNX
        - Inicializacion de memory pools
        - Cache warming de operadores
        - Estabilizacion de performance (primera inferencia siempre ~2-3x mas lenta)

        Args:
            detector: Instancia del DetectorFirmasML.
            iterations: Numero de iteraciones de warmup (default 5).

        Returns:
            bool: True si el warm-up fue exitoso, False en caso contrario.
        """
        try:
            if detector is None:
                self._logger.warning(" Detector es None, no se puede ejecutar warm-up")
                return False
            
            # Crear imagen dummy pequeña (100x100 RGB) en directorio temporal
            tmp_path = self._create_dummy_image()
            
            try:
                self._logger.info(f" Iniciando warm-up del modelo YOLO con {iterations} iteraciones...")
                warmup_start = time.time()
                
                # OPTIMIZACION: Ejecutar multiples iteraciones para estabilizar performance
                for i in range(iterations):
                    iteration_start = time.time()
                    
                    await detector.add_detectar_firmas_imagen(
                        ruta_imagen=tmp_path,
                        flt_umbral_confianza=0.5
                    )
                    
                    iteration_time = (time.time() - iteration_start) * 1000
                    self._logger.debug(f"   Iteracion {i+1}/{iterations}: {iteration_time:.2f} ms")
                
                total_warmup_time = time.time() - warmup_start
                self._logger.info(
                    f" Warm-up completado en {total_warmup_time:.2f}s "
                    f"({iterations} iteraciones)"
                )
                
                return True
                
            finally:
                # Limpiar archivo temporal
                self._cleanup_dummy_image(tmp_path)
        
        except Exception as e:
            # No fallar el startup si warm-up falla
            self._logger.warning(f" Error en warm-up del modelo (no crítico): {str(e)}")
            return False
    
    def _create_dummy_image(self) -> Path:
        """
        Crea una imagen dummy para warm-up.

        Returns:
            Path: Ruta al archivo de imagen temporal.
        """
        # Usar PathHelper para obtener directorio temporal multiplataforma
        tmp_dir = PathHelper.get_temp_dir()
        tmp_path = tmp_dir / 'warmup_yolo.png'
        
        # Imagen realista de 1280x1280 (tamaño típico de inferencia YOLO)
        dummy_image = Image.new('RGB', (1280, 1280), color='white')
        
        # Agregar contenido simulado (líneas y puntos para simular documento)
        draw = ImageDraw.Draw(dummy_image)
        
        # Simular líneas de texto (horizontales)
        for i in range(20):
            y = 50 + (i * 60)
            draw.line([(100, y), (1180, y)], fill=(0, 0, 0), width=2)
        
        # Simular algunos puntos aleatorios (ruido)
        rng = np.random.default_rng(seed=42)
        coords = rng.integers(0, 1280, size=(500, 2))
        colors = rng.integers(0, 51, size=(500, 3))
        for i in range(500):
            draw.point((int(coords[i, 0]), int(coords[i, 1])),
                       fill=(int(colors[i, 0]), int(colors[i, 1]), int(colors[i, 2])))
        
        # Simular un rectángulo (posible firma)
        draw.rectangle([(300, 800), (700, 950)], outline=(0, 0, 0), width=3)
        
        dummy_image.save(tmp_path, format='PNG')
        
        return tmp_path
    
    def _cleanup_dummy_image(self, tmp_path: Path) -> None:
        """
        Elimina la imagen dummy despues del warm-up.

        Args:
            tmp_path (Path): Ruta al archivo temporal a eliminar.
        """
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass
    
    async def warmup_all_models(self, container) -> dict:
        """
        Precalienta todos los modelos registrados en el container.

        Args:
            container: Container de Dependency Injection.

        Returns:
            dict: Diccionario con el resultado del warm-up de cada modelo.
        """
        results = {}
        
        # Warm-up del modelo YOLO (registrado como "detector_firmas" en el Container)
        try:
            detector = container.get_obtener_servicio("detector_firmas")
            if detector:
                results["yolo"] = await self.warmup_yolo_model(detector)
            else:
                self._logger.warning(" detector_firmas no encontrado en el container")
                results["yolo"] = False
        except Exception as e:
            self._logger.warning(f" Error obteniendo detector_firmas del container: {e}")
            results["yolo"] = False
        
        # Aquí se pueden agregar otros modelos en el futuro
        # results["modelo_2"] = await self.warmup_modelo_2(...)
        
        return results


# Factory function para uso directo
async def warmup_models_on_startup(container) -> dict:
    """
    Factory function para precalentar modelos durante el startup.

    Args:
        container: Container de Dependency Injection.

    Returns:
        dict: Diccionario con el resultado del warm-up de cada modelo.
    """
    service = ModelWarmupService()
    return await service.warmup_all_models(container)


__all__ = ["ModelWarmupService", "warmup_models_on_startup"]

