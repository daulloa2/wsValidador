"""
Cache LRU compartido para imágenes PDF convertidas.

Evita conversión duplicada entre YOLO y OCR cuando ambos usan el mismo DPI.
"""

import hashlib
import logging
import os
import threading
from collections import OrderedDict
from typing import Optional, Any


class ImageCache:
    """
    Cache LRU para imágenes PDF convertidas.
    
    Key format: (pdf_hash, page_num, dpi, output_type)
    - pdf_hash: Hash del contenido del PDF
    - page_num: Número de página (1-based)
    - dpi: Resolución de la imagen
    - output_type: 'PIL' o 'numpy'
    
    Usa OrderedDict internamente para operaciones LRU O(1).
    """
    
    def __init__(self, max_size: int = 10):
        """
        Inicializa cache con tamaño máximo.
        
        Args:
            max_size: Número máximo de imágenes en cache
        """
        self._cache: OrderedDict = OrderedDict()
        self._max_size = max_size
        self._lock = threading.Lock()
        self._logger = logging.getLogger(__name__)
        self._hits = 0
        self._misses = 0
    
    @staticmethod
    def compute_pdf_hash(pdf_path: str) -> str:
        """Calcula hash SHA-256 del PDF para usar como key de cache.
        
        Lee los primeros 4 MB del archivo e incluye el tamaño total
        del archivo para minimizar colisiones.
        """
        try:
            file_size = os.path.getsize(pdf_path)
            hasher = hashlib.sha256()
            with open(pdf_path, 'rb') as f:
                hasher.update(f.read(4 * 1024 * 1024))
            hasher.update(str(file_size).encode())
            return hasher.hexdigest()
        except Exception as e:
            logging.warning(f"No se pudo calcular hash del PDF: {e}")
            return hashlib.sha256(pdf_path.encode()).hexdigest()
    
    def get(
        self, 
        pdf_hash: str, 
        page_num: int, 
        dpi: int,
        output_type: str = 'PIL'
    ) -> Optional[Any]:
        """
        Obtiene imagen del cache si existe.
        
        Args:
            pdf_hash: Hash del PDF
            page_num: Número de página (1-based)
            dpi: DPI de la imagen
            output_type: 'PIL' para PIL.Image, 'numpy' para np.ndarray
            
        Returns:
            Imagen si existe en cache, None caso contrario
        """
        key = (pdf_hash, page_num, dpi, output_type)
        
        with self._lock:
            if key in self._cache:
                self._hits += 1
                # move_to_end es O(1) en OrderedDict
                self._cache.move_to_end(key)
                
                self._logger.debug(
                    f" CACHE HIT: página {page_num} @ {dpi} DPI "
                    f"(hits={self._hits}, misses={self._misses}, "
                    f"hit_rate={self.hit_rate:.1%})"
                )
                return self._cache[key]
            
            self._misses += 1
            return None
    
    def put(
        self,
        pdf_hash: str,
        page_num: int,
        dpi: int,
        image: Any,
        output_type: str = 'PIL'
    ):
        """
        Guarda imagen en cache.
        
        Args:
            pdf_hash: Hash del PDF
            page_num: Número de página (1-based)
            dpi: DPI de la imagen
            image: PIL.Image o np.ndarray
            output_type: 'PIL' o 'numpy'
        """
        key = (pdf_hash, page_num, dpi, output_type)
        
        with self._lock:
            # Si la key ya existe, actualizar posición
            if key in self._cache:
                self._cache.move_to_end(key)
                self._cache[key] = image
                return
            
            # Evictar entrada más antigua si cache está lleno
            while len(self._cache) >= self._max_size:
                _, evicted = self._cache.popitem(last=False)
                self._liberar_imagen(evicted)
                self._logger.debug("Cache LRU: entrada evictada")
            
            self._cache[key] = image
        
        self._logger.debug(
            f" CACHE PUT: página {page_num} @ {dpi} DPI "
            f"(tamaño={len(self._cache)}/{self._max_size})"
        )
    
    @staticmethod
    def _liberar_imagen(image) -> None:
        """Libera recursos de una imagen PIL de forma explícita."""
        if image is None:
            return
        try:
            if hasattr(image, 'close'):
                image.close()
        except Exception:
            pass
        finally:
            del image
    
    def clear(self):
        """Limpia todo el cache y libera recursos PIL."""
        with self._lock:
            for item in self._cache.values():
                self._liberar_imagen(item)
            self._cache.clear()
            self._hits = 0
            self._misses = 0
        self._logger.debug(" Cache limpiado")
    
    @property
    def hit_rate(self) -> float:
        """Calcula tasa de aciertos del cache."""
        total = self._hits + self._misses
        return self._hits / total if total > 0 else 0.0
    
    @property
    def stats(self) -> dict:
        """Retorna estadísticas del cache."""
        return {
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": self.hit_rate,
            "size": len(self._cache),
            "max_size": self._max_size
        }
