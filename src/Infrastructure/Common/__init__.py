"""Módulo de utilidades compartidas para la capa de Infrastructure.

Exports:
    - PathHelper: Gestión multiplataforma de rutas (Windows/Linux)
"""

from .PathHelper import PathHelper, get_default_log_path, create_log_directory

__all__ = [
    "PathHelper",
    "get_default_log_path",
    "create_log_directory"
]
