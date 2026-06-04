"""
Enum para acciones recomendadas en mensajes de validación
"""
from enum import Enum


class AccionRecomendada(str, Enum):
    """
    Acciones recomendadas basadas en el resultado de validación.
    
    - CONTINUAR: Proceder con el siguiente paso del flujo (validación exitosa)
    - CONTINUAR_SIN_VALIDACION: Continuar pero marcar para revisión posterior (validación parcial)
    - REVISAR: Resultados parciales que requieren revisión manual
    - RECHAZAR: Documento rechazado (solo errores técnicos graves)
    """
    CONTINUAR = "continuar"
    CONTINUAR_SIN_VALIDACION = "continuar_sin_validacion"
    REVISAR = "revisar"
    RECHAZAR = "rechazar"
