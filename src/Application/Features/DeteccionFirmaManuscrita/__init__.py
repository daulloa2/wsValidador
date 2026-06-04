"""
Feature: Detección de Firmas Manuscritas.

Casos de uso CQRS para detección de firmas en documentos.
"""

from .ReqDeteccionFirmaManuscrita import DeteccionFirmaManuscritaCommand
from .ResDeteccionFirmaManuscrita import ResDeteccionFirmaManuscrita
from .DeteccionFirmaManuscritaHandler import DeteccionFirmaManuscritaCommandHandler

__all__ = [
    "DeteccionFirmaManuscritaCommand",
    "ResDeteccionFirmaManuscrita",
    "DeteccionFirmaManuscritaCommandHandler"
]
