"""
Controladores de la API web.
"""

from .BaseController import BaseController
from .DeteccionFirmaManuscritaController import router as router_deteccion_firmas

__all__ = [
    "BaseController",
    "router_deteccion_firmas"
]
