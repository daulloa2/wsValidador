"""
Enum para tipos de alerta en mensajes de validación
"""
from enum import Enum


class TipoAlerta(str, Enum):
    """Tipos de alerta para mensajes de validación"""
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"
