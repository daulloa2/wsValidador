"""
Puerto para el servicio de gestión de archivos temporales.

Define la interfaz que el dominio necesita para gestionar archivos,
sin acoplarse a la implementación concreta en Infrastructure.
"""

from abc import ABC, abstractmethod
from typing import Any, Optional, Tuple, Generator
from pathlib import Path
from contextlib import contextmanager


class IFileManager(ABC):
    """
    Interfaz para gestión de archivos temporales desde el dominio.
    
    Permite al dominio crear y eliminar archivos temporales sin depender directamente
    de la implementación concreta de TempFileManager (Dependency Inversion Principle).
    """
    
    @abstractmethod
    def create_temp_file(
        self,
        content: bytes,
        suffix: Optional[str] = None,
        prefix: Optional[str] = None
    ) -> Path:
        """
        Crea un archivo temporal con el contenido especificado.
        
        Args:
            content: Contenido binario del archivo
            suffix: Sufijo del archivo (ej: '.pdf', '.png')
            prefix: Prefijo del nombre del archivo
            
        Returns:
            Path: Ruta absoluta al archivo temporal creado
            
        Raises:
            Exception: Si hay error al crear el archivo
        """
        pass

    @abstractmethod
    def create_temp_pdf(self, content: bytes, prefix: str = "pdf_"):
        """
        Crea un archivo PDF temporal con limpieza automática (context manager).
        
        Uso: with file_manager.create_temp_pdf(bytes, prefix) as pdf_path: ...
        
        Args:
            content: Contenido del PDF en bytes
            prefix: Prefijo del nombre de archivo temporal
            
        Yields:
            Path: Ruta al archivo PDF temporal (se elimina al salir del contexto)
        """
        pass

    @abstractmethod
    def managed_fitz_document(self, pdf_source):
        """
        Gestiona un documento PyMuPDF (fitz) con cierre garantizado (context manager).
        
        Uso: with file_manager.managed_fitz_document(path) as doc: ...
        
        Args:
            pdf_source: Puede ser Path, string path o bytes
            
        Yields:
            fitz.Document: Documento PDF abierto (se cierra al salir del contexto)
        """
        pass

    @abstractmethod
    def delete_file(self, file_path: Path) -> bool:
        """
        Elimina un archivo del sistema de archivos.
        
        Args:
            file_path: Ruta al archivo a eliminar
            
        Returns:
            bool: True si se eliminó exitosamente, False en caso contrario
        """
        pass
    
    @abstractmethod
    def read_file(self, file_path: Path) -> bytes:
        """
        Lee el contenido binario de un archivo.
        
        Args:
            file_path: Ruta al archivo a leer
            
        Returns:
            bytes: Contenido binario del archivo
            
        Raises:
            FileNotFoundError: Si el archivo no existe
            Exception: Si hay error al leer el archivo
        """
        pass
    
    @abstractmethod
    def file_exists(self, file_path: Path) -> bool:
        """
        Verifica si un archivo existe.
        
        Args:
            file_path: Ruta al archivo
            
        Returns:
            bool: True si el archivo existe
        """
        pass
    
    @abstractmethod
    def get_file_size(self, file_path: Path) -> int:
        """
        Obtiene el tamaño de un archivo en bytes.
        
        Args:
            file_path: Ruta al archivo
            
        Returns:
            int: Tamaño del archivo en bytes
            
        Raises:
            FileNotFoundError: Si el archivo no existe
        """
        pass
