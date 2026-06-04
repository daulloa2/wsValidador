"""
Adaptador que implementa IFileManager usando TempFileManager.

Permite al dominio usar gestión de archivos temporales
"""

import logging
from pathlib import Path
from typing import Optional
from contextlib import contextmanager

from src.Domain.Ports.IFileManager import IFileManager
from src.Infrastructure.Common.TempFileManager import TempFileManager

logger = logging.getLogger(__name__)


class FileManagerAdapter(IFileManager):
    """
    Adaptador que implementa IFileManager delegando a TempFileManager.
    
    Envuelve los métodos estáticos de TempFileManager en una instancia
    inyectable para cumplir con el principio de inversión de dependencias.
    """

    def create_temp_file(
        self,
        content: bytes,
        suffix: Optional[str] = None,
        prefix: Optional[str] = None
    ) -> Path:
        """Crea un archivo temporal usando TempFileManager."""
        return TempFileManager.create_temp_file(
            content, 
            suffix=suffix or ".tmp", 
            prefix=prefix or "file_"
        )

    @contextmanager
    def create_temp_pdf(self, content: bytes, prefix: str = "pdf_"):
        """Crea un PDF temporal con limpieza automática."""
        with TempFileManager.create_temp_pdf(content, prefix=prefix) as pdf_path:
            yield pdf_path

    @contextmanager
    def managed_fitz_document(self, pdf_source):
        """Gestiona un documento PyMuPDF con cierre garantizado."""
        with TempFileManager.managed_fitz_document(pdf_source) as doc:
            yield doc

    def delete_file(self, file_path: Path) -> bool:
        """Elimina un archivo del sistema de archivos."""
        import os
        try:
            if file_path and os.path.exists(str(file_path)):
                os.unlink(str(file_path))
                logger.debug(f"Archivo eliminado: {file_path}")
                return True
            return False
        except Exception as e:
            logger.warning(f"No se pudo eliminar archivo {file_path}: {e}")
            return False

    def read_file(self, file_path: Path) -> bytes:
        """Lee el contenido binario de un archivo."""
        with open(str(file_path), 'rb') as f:
            return f.read()

    def file_exists(self, file_path: Path) -> bool:
        """Verifica si un archivo existe."""
        import os
        return os.path.exists(str(file_path))

    def get_file_size(self, file_path: Path) -> int:
        """Obtiene el tamaño de un archivo en bytes."""
        import os
        return os.path.getsize(str(file_path))
