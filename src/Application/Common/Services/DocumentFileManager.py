"""
Servicio compartido para gestión de archivos temporales de documentos.

Este servicio centraliza toda la lógica de:
- Guardado de documentos en archivos temporales
- Obtención de información de documentos (páginas PDF)
- Limpieza automática de archivos temporales

Elimina duplicación de código en handlers y provee context manager
para gestión segura de recursos.
"""

import logging
import base64
import tempfile
import os
import uuid
from typing import Optional
from pathlib import Path


class DocumentFileManager:
    """
    Servicio compartido para gestión de archivos temporales de documentos.
    
    Características:
    - Guardado seguro de documentos base64 a archivos temporales
    - Obtención de metadatos (número de páginas PDF)
    - Context manager para limpieza automática
    - Logging consistente
    
    Uso como context manager:
        with DocumentFileManager() as manager:
            ruta = manager.guardar_documento_temporal(base64_str, "PDF")
            paginas = await manager.obtener_num_paginas_pdf(ruta)
            # Auto-cleanup al salir del context
    """
    
    def __init__(self):
        """Inicializa el gestor de archivos temporales"""
        self._logger = logging.getLogger(__name__)
        self._rutas_temporales: list[str] = []
    
    def guardar_documento_temporal(
        self,
        str_documento_base64: str,
        str_tipo_documento: str
    ) -> str:
        """
        Guarda documento base64 en archivo temporal.
        
        Args:
            str_documento_base64: Documento codificado en base64
            str_tipo_documento: Tipo de documento (PDF, JPEG, PNG, etc.)
            
        Returns:
            str: Ruta absoluta del archivo temporal creado
            
        Raises:
            ValueError: Si el base64 es inválido
            IOError: Si falla la escritura del archivo
        """
        # Límite de tamaño post-decodificación (50 MB)
        _MAX_DECODED_BYTES = 50 * 1024 * 1024
        
        try:
            # Estimación pre-decode: evita asignar memoria antes de validar tamaño
            # Base64 produce 3 bytes por cada 4 caracteres
            int_estimated_size = (len(str_documento_base64) * 3) // 4
            if int_estimated_size > _MAX_DECODED_BYTES:
                raise ValueError(
                    f"Documento estimado excede tamaño máximo permitido: "
                    f"{int_estimated_size / (1024 * 1024):.1f} MB > "
                    f"{_MAX_DECODED_BYTES / (1024 * 1024):.0f} MB"
                )
            
            # Decodificar base64
            byt_documento = base64.b64decode(str_documento_base64)
            
            # Validar tamaño post-decodificación para prevenir abuso de recursos
            if len(byt_documento) > _MAX_DECODED_BYTES:
                raise ValueError(
                    f"Documento decodificado excede tamaño máximo permitido: "
                    f"{len(byt_documento) / (1024 * 1024):.1f} MB > "
                    f"{_MAX_DECODED_BYTES / (1024 * 1024):.0f} MB"
                )
            
            # Determinar extensión
            str_extension = ".pdf" if str_tipo_documento.upper() == "PDF" else f".{str_tipo_documento.lower()}"
            
            # Generar nombre único
            str_nombre_temporal = f"doc_{uuid.uuid4().hex}{str_extension}"
            str_ruta_temporal = os.path.join(tempfile.gettempdir(), str_nombre_temporal)
            
            # Guardar archivo
            with open(str_ruta_temporal, 'wb') as archivo:
                archivo.write(byt_documento)
            
            # Registrar para cleanup
            self._rutas_temporales.append(str_ruta_temporal)
            
            self._logger.debug(
                f"Documento guardado temporalmente: {str_ruta_temporal} "
                f"({len(byt_documento)} bytes)"
            )
            
            return str_ruta_temporal
            
        except base64.binascii.Error as exc:
            self._logger.error(f"Error decodificando base64: {exc}", exc_info=True)
            raise ValueError(f"Base64 inválido: {exc}") from exc
        
        except IOError as exc:
            self._logger.error(f"Error guardando archivo temporal: {exc}", exc_info=True)
            raise
    
    def obtener_num_paginas_pdf(self, str_ruta: str) -> int:
        """
        Obtiene el número de páginas de un documento PDF.
        
        Args:
            str_ruta: Ruta al archivo PDF
            
        Returns:
            int: Número de páginas del PDF
            
        Raises:
            FileNotFoundError: Si el archivo no existe
            ValueError: Si el archivo no es un PDF válido
        """
        import fitz  # PyMuPDF
        
        if not os.path.exists(str_ruta):
            raise FileNotFoundError(f"Archivo no encontrado: {str_ruta}")
        
        try:
            with fitz.open(str_ruta) as doc:
                int_paginas = len(doc)
            
            self._logger.debug(f"PDF {str_ruta}: {int_paginas} páginas")
            
            return int_paginas
            
        except Exception as exc:
            self._logger.error(
                f"Error obteniendo páginas del PDF {str_ruta}: {exc}",
                exc_info=True
            )
            raise ValueError(f"PDF inválido o corrupto: {exc}") from exc
    
    def limpiar_archivo_temporal(self, str_ruta: str) -> None:
        """
        Elimina un archivo temporal específico de forma segura.
        
        Args:
            str_ruta: Ruta del archivo a eliminar
        """
        if not str_ruta:
            return
        
        try:
            if os.path.exists(str_ruta):
                os.remove(str_ruta)
                self._logger.debug(f"Archivo temporal eliminado: {str_ruta}")
                
                # Remover de lista de tracking
                if str_ruta in self._rutas_temporales:
                    self._rutas_temporales.remove(str_ruta)
        
        except Exception as exc:
            self._logger.warning(
                f"No se pudo eliminar archivo temporal {str_ruta}: {exc}"
            )
    
    def limpiar_todos(self) -> None:
        """
        Elimina todos los archivos temporales creados por este manager.
        
        Se ejecuta automáticamente al salir del context manager.
        """
        for str_ruta in self._rutas_temporales[:]:  # Copiar lista para iterar
            self.limpiar_archivo_temporal(str_ruta)
    
    def __enter__(self):
        """Soporte para context manager"""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Limpieza automática al salir del context"""
        self.limpiar_todos()
        return False  # No suprimir excepciones
