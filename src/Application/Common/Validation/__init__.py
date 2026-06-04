"""
Módulo de validación genérica de documentos.
"""

from .ValidacionesDocumento import (
    ValidacionesDocumento,
    get_validador_documentos,
    validate_pdf_file,
    validate_image_file,
    validate_document_file
)

__all__ = [
    "ValidacionesDocumento",
    "get_validador_documentos",
    "validate_pdf_file",
    "validate_image_file",
    "validate_document_file"
]
