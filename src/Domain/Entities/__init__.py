"""
Entities del dominio.
"""
from src.Domain.Entities.ResultadoOCR import (
    ResultadoOCR,
    DeteccionTexto,
    EstadoOCR,
    CalidadOCR,
    EstadoValidacion,
    TipoCoincidencia,
    CoincidenciaTitulo,
    CoincidenciaFraseClave,
    MetricasValidacion,
    ConfiguracionValidacion
)

__all__ = [
    "ResultadoOCR",
    "DeteccionTexto",
    "EstadoOCR",
    "CalidadOCR",
    "EstadoValidacion",
    "TipoCoincidencia",
    "CoincidenciaTitulo",
    "CoincidenciaFraseClave",
    "MetricasValidacion",
    "ConfiguracionValidacion"
]
