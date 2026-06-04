"""
Gestor de archivos temporales con limpieza automática.

Este módulo proporciona context managers para crear y gestionar archivos temporales
de forma segura, garantizando su eliminación incluso si ocurren excepciones.

Características:
- Limpieza automática garantizada con context managers
- Soporte para PDFs, imágenes y archivos genéricos
- Manejo de errores robusto
- Thread-safe
- Logging integrado

PREVIENE MEMORY LEAKS:
- Elimina archivos temporales siempre, incluso si hay excepciones
- Cierra file descriptors correctamente
- Libera memoria de PIL Images

Ejemplos:
    >>> with TempFileManager.create_temp_pdf(pdf_bytes) as pdf_path:
    ...     doc = fitz.open(pdf_path)
    ...     # procesamiento...
    >>> # Archivo eliminado automáticamente
"""
from __future__ import annotations

import os
import tempfile
import logging
from pathlib import Path
from contextlib import contextmanager
from typing import Optional
from PIL import Image

logger = logging.getLogger(__name__)


class TempFileManager:
    """
    Gestor centralizado de archivos temporales con limpieza automática.
    
    Todos los métodos son context managers que garantizan limpieza.
    Uso: with TempFileManager.create_temp_*(content) as path: ...
    """
    
    @staticmethod
    @contextmanager
    def create_temp_pdf(content: bytes, prefix: str = "pdf_"):
        """
        Crea un archivo PDF temporal con limpieza automática.
        
        Args:
            content: Contenido del PDF en bytes
            prefix: Prefijo del nombre de archivo temporal
            
        Yields:
            Path: Ruta al archivo PDF temporal
            
        Ejemplo:
            >>> with TempFileManager.create_temp_pdf(pdf_bytes) as pdf_path:
            ...     doc = fitz.open(pdf_path)
            ...     # procesamiento...
            >>> # Archivo eliminado automáticamente
        """
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                delete=False, 
                suffix=".pdf",
                prefix=prefix
            ) as temp_file:
                temp_file.write(content)
                temp_path = temp_file.name
            
            logger.debug(
                f"PDF temporal creado: {temp_path} "
                f"({len(content) / 1024:.1f} KB)"
            )
            yield Path(temp_path)
            
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.unlink(temp_path)
                    logger.debug(f"PDF temporal eliminado: {temp_path}")
                except Exception as e:
                    logger.warning(
                        f"No se pudo eliminar PDF temporal {temp_path}: {e}"
                    )
    
    @staticmethod
    @contextmanager
    def create_temp_image(
        content: bytes, 
        format: str = "jpg",
        prefix: str = "img_"
    ):
        """
        Crea un archivo de imagen temporal con limpieza automática.
        
        Args:
            content: Contenido de la imagen en bytes
            format: Formato de la imagen (jpg, png, etc.)
            prefix: Prefijo del nombre de archivo temporal
            
        Yields:
            Path: Ruta al archivo de imagen temporal
            
        Ejemplo:
            >>> with TempFileManager.create_temp_image(img_bytes, "png") as img_path:
            ...     imagen = Image.open(img_path)
            ...     # procesamiento...
            >>> # Archivo eliminado automáticamente
        """
        temp_path = None
        try:
            suffix = f".{format.lower().strip('.')}"
            with tempfile.NamedTemporaryFile(
                delete=False,
                suffix=suffix,
                prefix=prefix
            ) as temp_file:
                temp_file.write(content)
                temp_path = temp_file.name
            
            logger.debug(
                f"Imagen temporal creada: {temp_path} "
                f"({len(content) / 1024:.1f} KB)"
            )
            yield Path(temp_path)
            
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.unlink(temp_path)
                    logger.debug(f"Imagen temporal eliminada: {temp_path}")
                except Exception as e:
                    logger.warning(
                        f"No se pudo eliminar imagen temporal {temp_path}: {e}"
                    )
    
    @staticmethod
    @contextmanager
    def create_temp_file(
        content: bytes,
        suffix: str = ".tmp",
        prefix: str = "file_"
    ):
        """
        Crea un archivo temporal genérico con limpieza automática.
        
        Args:
            content: Contenido del archivo en bytes
            suffix: Extensión del archivo (incluir punto)
            prefix: Prefijo del nombre de archivo temporal
            
        Yields:
            Path: Ruta al archivo temporal
            
        Ejemplo:
            >>> with TempFileManager.create_temp_file(data, ".json") as file_path:
            ...     # procesamiento...
            >>> # Archivo eliminado automáticamente
        """
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                delete=False,
                suffix=suffix,
                prefix=prefix
            ) as temp_file:
                temp_file.write(content)
                temp_path = temp_file.name
            
            logger.debug(
                f"Archivo temporal creado: {temp_path} "
                f"({len(content) / 1024:.1f} KB)"
            )
            yield Path(temp_path)
            
        finally:
            if temp_path and os.path.exists(temp_path):
                try:
                    os.unlink(temp_path)
                    logger.debug(f"Archivo temporal eliminado: {temp_path}")
                except Exception as e:
                    logger.warning(
                        f"No se pudo eliminar archivo temporal {temp_path}: {e}"
                    )
    
    @staticmethod
    @contextmanager
    def temp_directory(prefix: str = "tmpdir_"):
        """
        Crea un directorio temporal con limpieza automática recursiva.
        
        Args:
            prefix: Prefijo del nombre del directorio
            
        Yields:
            Path: Ruta al directorio temporal
            
        Ejemplo:
            >>> with TempFileManager.temp_directory() as tmpdir:
            ...     file1 = tmpdir / "file1.txt"
            ...     file1.write_text("data")
            >>> # Directorio y todo su contenido eliminados automáticamente
        """
        temp_dir = None
        try:
            temp_dir = tempfile.mkdtemp(prefix=prefix)
            logger.debug(f"Directorio temporal creado: {temp_dir}")
            yield Path(temp_dir)
            
        finally:
            if temp_dir and os.path.exists(temp_dir):
                try:
                    import shutil
                    shutil.rmtree(temp_dir)
                    logger.debug(f"Directorio temporal eliminado: {temp_dir}")
                except Exception as e:
                    logger.warning(
                        f"No se pudo eliminar directorio temporal {temp_dir}: {e}"
                    )
    
    @staticmethod
    @contextmanager
    def managed_pil_image(image_source: Path | bytes | Image.Image):
        """
        Gestiona una imagen PIL con liberación de memoria garantizada.
        
        Args:
            image_source: Puede ser Path, bytes o PIL Image directamente
            
        Yields:
            Image.Image: Imagen PIL lista para usar
            
        Ejemplo:
            >>> with TempFileManager.managed_pil_image(img_bytes) as img:
            ...     img_resized = img.resize((800, 600))
            >>> # Memoria liberada automáticamente
        """
        img = None
        should_close = False
        
        try:
            if isinstance(image_source, Image.Image):
                img = image_source
            elif isinstance(image_source, bytes):
                from io import BytesIO
                img = Image.open(BytesIO(image_source))
                should_close = True
            elif isinstance(image_source, Path):
                img = Image.open(image_source)
                should_close = True
            else:
                raise ValueError(
                    f"image_source debe ser Path, bytes o PIL Image, "
                    f"recibido: {type(image_source)}"
                )
            
            yield img
            
        finally:
            if img and should_close:
                try:
                    img.close()
                    del img
                    logger.debug("Imagen PIL cerrada y memoria liberada")
                except Exception as e:
                    logger.warning(f"Error cerrando imagen PIL: {e}")
    
    @staticmethod
    @contextmanager
    def managed_fitz_document(pdf_source: Path | str | bytes):
        """
        Gestiona un documento PyMuPDF (fitz) con cierre garantizado.
        
        Args:
            pdf_source: Puede ser Path, string path o bytes
            
        Yields:
            fitz.Document: Documento PDF abierto
            
        Ejemplo:
            >>> with TempFileManager.managed_fitz_document(pdf_path) as doc:
            ...     for page in doc:
            ...         # procesar página
            >>> # Documento cerrado automáticamente, file descriptors liberados
        """
        import fitz
        doc = None
        
        try:
            if isinstance(pdf_source, bytes):
                doc = fitz.open(stream=pdf_source, filetype="pdf")
            else:
                doc = fitz.open(pdf_source)
            
            yield doc
            
        finally:
            if doc:
                try:
                    doc.close()
                    logger.debug("Documento PyMuPDF cerrado")
                except Exception as e:
                    logger.warning(f"Error cerrando documento PyMuPDF: {e}")


class TempFileCleanupError(Exception):
    """Excepción lanzada cuando falla la limpieza de archivos temporales."""
    pass
