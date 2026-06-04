"""
Feature: Validacion OCR de Documentos

Endpoint para extraccion y validacion de texto mediante Tesseract OCR.
Compatible con documentos PDF e imagenes (JPEG, PNG).
"""

from src.Application.Features.ValidacionOCR.ReqValidacionOCR import (
    ValidacionOCRCommand,
    DicVariablesValidacion,
    DicDocumento,
    DicInfoSocio,
    DicInfoContenido,
    DicConfigOCR
)
from src.Application.Features.ValidacionOCR.ResValidacionOCR import ResValidacionOCR

__all__ = [
    "ValidacionOCRCommand",
    "DicVariablesValidacion",
    "DicDocumento",
    "DicInfoSocio",
    "DicInfoContenido",
    "DicConfigOCR",
    "ResValidacionOCR"
]
