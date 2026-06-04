"""
Puerto para el servicio de caché de fuentes tipográficas.

Define la interfaz que el dominio necesita para obtener fuentes,
sin acoplarse a la implementación concreta en Infrastructure.
"""

from abc import ABC, abstractmethod
from typing import Any


class IFontProvider(ABC):
    """
    Interfaz para obtener fuentes tipográficas cacheadas.
    
    Permite al dominio solicitar fuentes para renderizado de imágenes
    sin depender directamente de FontCacheService (Dependency Inversion Principle).
    """

    @abstractmethod
    def get_font(self, font_size: int) -> Any:
        """
        Obtiene una fuente tipográfica del tamaño especificado.
        
        La implementación puede cachear fuentes para optimizar el rendimiento.
        
        Args:
            font_size: Tamaño de la fuente en puntos.
            
        Returns:
            Objeto fuente compatible con PIL ImageFont (FreeTypeFont o similar).
        """
        pass
