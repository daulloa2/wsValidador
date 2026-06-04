"""
Servicio de caché singleton para fuentes TrueType.

Evita recargar fuentes en cada request, optimizando el renderizado
de bounding boxes y etiquetas en imágenes.
"""

import logging
import platform
from typing import Optional, Dict
from PIL import ImageFont

from src.Domain.Ports.IFontProvider import IFontProvider

logger = logging.getLogger(__name__)


class FontCacheService(IFontProvider):
    """
    Caché singleton para fuentes TrueType multi-plataforma.
    
    Evita cargar fuentes repetidamente desde disco.
    Las fuentes se cachean por tamaño en píxeles.
    """
    
    _instance: Optional['FontCacheService'] = None
    _cache: Dict[int, ImageFont.FreeTypeFont] = {}
    _sistema_operativo: Optional[str] = None
    
    def __new__(cls):
        """Patrón Singleton: solo una instancia global."""
        if cls._instance is None:
            cls._instance = super(FontCacheService, cls).__new__(cls)
            cls._sistema_operativo = platform.system()
            logger.debug(f"[FONT CACHE] Singleton inicializado - SO: {cls._sistema_operativo}")
        return cls._instance
    
    @classmethod
    def get_font(cls, font_size: int) -> ImageFont.FreeTypeFont:
        """
        Obtiene fuente TrueType cacheada o la carga si no existe.
        
        Args:
            font_size: Tamaño de la fuente en puntos.
            
        Returns:
            ImageFont.FreeTypeFont: Fuente cacheada o recién cargada.
        """
        instance = cls()
        
        # Si ya está en caché, retornar directamente
        if font_size in cls._cache:
            logger.debug(f"[FONT CACHE]  HIT - Tamaño: {font_size}pt")
            return cls._cache[font_size]
        
        # No está en caché, cargarla
        logger.debug(f"[FONT CACHE]  MISS - Cargando fuente {font_size}pt...")
        fuente = instance._cargar_fuente_truetype(font_size)
        
        # Guardar en caché
        cls._cache[font_size] = fuente
        logger.debug(
            f"[FONT CACHE] Fuente {font_size}pt cacheada - "
            f"Total en caché: {len(cls._cache)} tamaños"
        )
        
        return fuente
    
    def _cargar_fuente_truetype(self, font_size: int) -> ImageFont.FreeTypeFont:
        """
        Carga una fuente TrueType de forma cross-platform.
        
        Args:
            font_size: Tamaño de la fuente en puntos.
            
        Returns:
            ImageFont.FreeTypeFont: Fuente cargada o fuente por defecto.
        """
        # Rutas de fuentes por sistema operativo
        fuentes_windows = [
            "arial.ttf",
            "C:\\Windows\\Fonts\\arial.ttf",
            "C:\\Windows\\Fonts\\calibri.ttf",
            "C:\\Windows\\Fonts\\tahoma.ttf",
            "C:\\Windows\\Fonts\\verdana.ttf",
            "arialbd.ttf"
        ]
        
        fuentes_linux = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
            "/usr/share/fonts/dejavu/DejaVuSans.ttf"
        ]
        
        fuentes_macos = [
            "/System/Library/Fonts/Helvetica.ttc",
            "/Library/Fonts/Arial.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf"
        ]
        
        # Seleccionar lista según sistema operativo
        if self._sistema_operativo == "Windows":
            lista_fuentes = fuentes_windows
        elif self._sistema_operativo == "Linux":
            lista_fuentes = fuentes_linux
        elif self._sistema_operativo == "Darwin":  # macOS
            lista_fuentes = fuentes_macos
        else:
            lista_fuentes = ["arial.ttf"] + fuentes_linux + fuentes_windows
        
        # Intentar cargar cada fuente en orden
        for ruta_fuente in lista_fuentes:
            try:
                fuente = ImageFont.truetype(ruta_fuente, font_size)
                logger.debug(
                    f"[FONT CACHE]  Fuente TrueType cargada: {ruta_fuente} | "
                    f"Tamaño: {font_size}pt | SO: {self._sistema_operativo}"
                )
                return fuente
            except Exception as e:
                logger.debug(f"[FONT CACHE] Falló {ruta_fuente}: {e}")
                continue
        
        # Si ninguna funciona, usar fuente por defecto
        logger.warning(
            f"[FONT CACHE]  No se pudo cargar NINGUNA fuente TrueType en {self._sistema_operativo}. "
            f"Usando load_default() - EL TAMAÑO {font_size}pt SERÁ IGNORADO."
        )
        return ImageFont.load_default()
    
    @classmethod
    def clear_cache(cls):
        """Limpia el caché de fuentes (útil para tests o cambios de configuración)."""
        cantidad = len(cls._cache)
        cls._cache.clear()
        logger.debug(f"[FONT CACHE] Caché limpiado - {cantidad} fuentes eliminadas")
    
    @classmethod
    def get_cache_stats(cls) -> Dict[str, any]:
        """Retorna estadísticas del caché."""
        return {
            "tamaños_cacheados": list(cls._cache.keys()),
            "total_fuentes": len(cls._cache),
            "sistema_operativo": cls._sistema_operativo
        }
