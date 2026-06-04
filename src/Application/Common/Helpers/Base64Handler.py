"""
Utilidades centralizadas para manejo de Base64.

Este módulo proporciona funciones reutilizables para:
- Validación de base64
- Codificación/decodificación segura
- Detección de formato
- Prevención de DoS por tamaño

Elimina duplicación en controllers y servicios.
"""

import base64
import logging
from typing import Optional, Tuple
from src.Domain.Exceptions import ErrorDocumentoInvalido

logger = logging.getLogger(__name__)


class Base64Handler:
    """
    Manejador centralizado para operaciones con Base64.
    
    Proporciona métodos seguros para codificar, decodificar y validar
    datos en formato base64.
    """
    
    # Constantes
    MAX_SIZE_BYTES = 100 * 1024 * 1024  # 100 MB por defecto
    
    @staticmethod
    def decode_safe(
        str_base64: str,
        max_size_bytes: Optional[int] = None,
        validate_first: bool = True
    ) -> bytes:
        """
        Decodifica base64 de forma segura con validaciones.
        
        Args:
            str_base64: String en formato base64
            max_size_bytes: Tamaño máximo permitido (None = usar default)
            validate_first: Si debe validar antes de decodificar
            
        Returns:
            Bytes decodificados
            
        Raises:
            ErrorDocumentoInvalido: Si el base64 es inválido o excede tamaño
            
        Ejemplo:
            >>> bytes_data = Base64Handler.decode_safe(base64_string)
        """
        if not str_base64 or not str_base64.strip():
            raise ErrorDocumentoInvalido("String base64 no puede estar vacío")
        
        #  SEGURIDAD: Validar tamaño ANTES de decodificar (prevenir DoS)
        if validate_first:
            max_size = max_size_bytes or Base64Handler.MAX_SIZE_BYTES
            if len(str_base64) > max_size:
                size_mb = len(str_base64) / (1024 * 1024)
                max_mb = max_size / (1024 * 1024)
                raise ErrorDocumentoInvalido(
                    f"Base64 excede tamaño máximo: {size_mb:.2f} MB > {max_mb:.2f} MB"
                )
        
        try:
            # Decodificar
            bytes_data = base64.b64decode(str_base64, validate=True)
            
            # Validar que no esté vacío
            if not bytes_data or len(bytes_data) == 0:
                raise ErrorDocumentoInvalido("Base64 decodificado está vacío")
            
            logger.debug(f"Base64 decodificado: {len(bytes_data)} bytes")
            return bytes_data
            
        except base64.binascii.Error as e:
            raise ErrorDocumentoInvalido(f"Base64 inválido o corrupto: {str(e)}")
        except Exception as e:
            raise ErrorDocumentoInvalido(f"Error decodificando base64: {str(e)}")
    
    @staticmethod
    def encode_safe(data: bytes) -> str:
        """
        Codifica bytes a base64 de forma segura.
        
        Args:
            data: Bytes a codificar
            
        Returns:
            String en formato base64
            
        Raises:
            ErrorDocumentoInvalido: Si los datos son inválidos
        """
        if not data or len(data) == 0:
            raise ErrorDocumentoInvalido("Datos vacíos no pueden ser codificados")
        
        try:
            str_base64 = base64.b64encode(data).decode('utf-8')
            logger.debug(f"Datos codificados a base64: {len(str_base64)} caracteres")
            return str_base64
        except Exception as e:
            raise ErrorDocumentoInvalido(f"Error codificando a base64: {str(e)}")
    
    @staticmethod
    def is_valid_base64(str_base64: str, strict: bool = True) -> bool:
        """
        Verifica si un string es base64 válido.
        
        Args:
            str_base64: String a validar
            strict: Si debe usar validación estricta
            
        Returns:
            True si es base64 válido, False en caso contrario
        """
        if not str_base64 or not str_base64.strip():
            return False
        
        try:
            # Intentar decodificar
            base64.b64decode(str_base64, validate=strict)
            return True
        except Exception:
            return False
    
    @staticmethod
    def detect_format_from_bytes(bytes_data: bytes) -> Optional[str]:
        """
        Detecta el formato del archivo a partir de los magic bytes.
        
        Args:
            bytes_data: Bytes del archivo
            
        Returns:
            Formato detectado ('PDF', 'JPEG', 'PNG', etc.) o None
            
        Ejemplo:
            >>> formato = Base64Handler.detect_format_from_bytes(bytes_data)
            >>> print(formato)  # 'PDF'
        """
        if not bytes_data or len(bytes_data) < 8:
            return None
        
        # Magic bytes para formatos comunes
        signatures = {
            b'%PDF': 'PDF',
            b'\xFF\xD8\xFF': 'JPEG',
            b'\x89PNG\r\n\x1a\n': 'PNG',
            b'GIF87a': 'GIF',
            b'GIF89a': 'GIF',
        }
        
        # Verificar contra cada signature
        for signature, format_name in signatures.items():
            if bytes_data.startswith(signature):
                return format_name
        
        return None
    
    @staticmethod
    def validate_format_consistency(
        bytes_data: bytes,
        expected_format: str
    ) -> Tuple[bool, Optional[str]]:
        """
        Valida que el formato detectado coincida con el esperado.
        
        Args:
            bytes_data: Bytes del archivo
            expected_format: Formato esperado (PDF, JPEG, etc.)
            
        Returns:
            Tupla (es_consistente, formato_detectado)
            
        Ejemplo:
            >>> is_valid, detected = Base64Handler.validate_format_consistency(
            ...     pdf_bytes, 
            ...     "PDF"
            ... )
            >>> if not is_valid:
            ...     print(f"Esperaba PDF, pero detecté {detected}")
        """
        detected = Base64Handler.detect_format_from_bytes(bytes_data)
        
        if detected is None:
            return False, None
        
        # Normalizar formatos
        expected_norm = expected_format.upper().strip()
        detected_norm = detected.upper().strip()
        
        # JPEG puede ser JPG y viceversa
        if expected_norm in ['JPEG', 'JPG'] and detected_norm in ['JPEG', 'JPG']:
            return True, detected
        
        is_consistent = (expected_norm == detected_norm)
        return is_consistent, detected
    
    @staticmethod
    def get_base64_size_info(str_base64: str) -> dict:
        """
        Obtiene información sobre el tamaño del base64 y datos decodificados.
        
        Args:
            str_base64: String en base64
            
        Returns:
            Dict con información de tamaños
            
        Ejemplo:
            >>> info = Base64Handler.get_base64_size_info(base64_data)
            >>> print(f"Tamaño codificado: {info['encoded_mb']:.2f} MB")
            >>> print(f"Tamaño real: {info['decoded_mb']:.2f} MB")
        """
        encoded_bytes = len(str_base64)
        estimated_decoded = (encoded_bytes * 3) // 4
        
        return {
            'encoded_bytes': encoded_bytes,
            'encoded_kb': encoded_bytes / 1024,
            'encoded_mb': encoded_bytes / (1024 * 1024),
            'estimated_decoded_bytes': estimated_decoded,
            'estimated_decoded_kb': estimated_decoded / 1024,
            'estimated_decoded_mb': estimated_decoded / (1024 * 1024),
            'overhead_percent': ((encoded_bytes / estimated_decoded) - 1) * 100 if estimated_decoded > 0 else 0
        }
