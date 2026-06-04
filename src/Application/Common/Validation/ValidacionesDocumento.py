import logging
import re
from typing import Optional, Tuple
import base64
import uuid
from pathlib import Path
import fitz
import filetype
from fastapi import HTTPException, UploadFile, status
from starlette.datastructures import Headers
from src.Application.Common.Constants import ErrorCatalog
from src.Domain.Exceptions import ErrorDocumentoInvalido, ErrorValidacion

class ValidacionesDocumento:
    """
    Clase consolidada con validaciones para documentos en base64 y archivos UploadFile.

    FUNCIONALIDADES:
    1. Validación de documentos base64 (ISO20022):
       - Formato y extensión
       - Magic numbers usando filetype
       - Límite de páginas PDF
       - Validación de base64
    
    2. Validación de archivos UploadFile (FastAPI multipart):
       - Extensión de archivo
       - Tamaño máximo
       - MIME type real (magic bytes con filetype)
       - Sanitización de nombres
    
    SEGURIDAD:
    - Detección robusta de MIME types con filetype (pure Python, sin dependencias del SO)
    - No se puede engañar cambiando solo la extensión
    - Rechaza archivos corruptos o desconocidos
    - Validación fail-fast para optimizar rendimiento
    
    USO:
    - Validación base64: ValidacionesDocumento().validar_magic_numbers(b64_str, 'PDF')
    - Validación UploadFile: await ValidacionesDocumento.validate_file(upload_file)
    - Funciones de conveniencia: validate_pdf_file(), validate_image_file()
    """
    
    # Constantes MIME type
    MIME_IMAGE_JPEG = 'image/jpeg'
    MIME_IMAGE_TIFF = 'image/tiff'
    
    # Formatos de documento soportados
    FORMATOS_SOPORTADOS = ['PDF', 'JPEG', 'JPG', 'PNG', 'TIFF', 'TIF', 'BMP']
    
    # Límites de tamaño de archivo (en bytes)
    TAMANO_MINIMO_BYTES = 1024  # 1 KB - evita archivos vacíos o muy pequeños
    TAMANO_MAXIMO_BYTES = 10 * 1024 * 1024  # 10 MB - evita ataques DoS
    MAX_BASE64_SIZE_BYTES = 100 * 1024 * 1024  # 100 MB
    
    # Constantes de validación de umbral de confianza
    MIN_CONFIDENCE_THRESHOLD = 0.0
    MAX_CONFIDENCE_THRESHOLD = 1.0
    
    # Marcadores de finalización de archivo por formato
    MARCADORES_FIN = {
        'PDF': b'%%EOF',
        'JPEG': b'\xff\xd9',  # FFD9 - End of Image marker
        'JPG': b'\xff\xd9',
        'PNG': b'IEND',  # Chunk IEND
    }
    
    def __init__(self):
        """
        Inicializa el validador de documentos.
        """
        self._logger = logging.getLogger(__name__)
    
    @staticmethod
    def validar_formato_documento(str_tipo_documento: str) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Valida que el formato del documento sea soportado.

        Args:
            str_tipo_documento (str): Tipo o extension del documento (ej: "PDF", "JPEG").

        Returns:
            Tuple[bool, Optional[str], Optional[str]]: (True si es valido, False si no; codigo de error; mensaje de error detallado).
        """
        str_tipo_upper = str_tipo_documento.upper()
        
        if str_tipo_upper not in ValidacionesDocumento.FORMATOS_SOPORTADOS:
            error_def = ErrorCatalog.FORMATO_NO_SOPORTADO
            str_mensaje_error = (
                f"Formato '{str_tipo_documento}' no soportado. "
                f"Formatos válidos: {', '.join(ValidacionesDocumento.FORMATOS_SOPORTADOS)}"
            )
            return False, error_def.codigo, str_mensaje_error
        
        return True, None, None
    
    def validar_limite_paginas_pdf(
        self,
        str_documento_base64: str,
        int_max_paginas: int,
        bln_lanzar_excepcion: bool = False
    ) -> Tuple[bool, Optional[int], Optional[str], Optional[str]]:
        """
        Valida que un PDF no exceda el limite de paginas antes de procesarlo.

        Esta validacion es optimizada y solo lee los metadatos del PDF sin convertir paginas a imagenes ni procesarlas con IA.

        Args:
            str_documento_base64 (str): Documento PDF codificado en base64.
            int_max_paginas (int): Numero maximo de paginas permitido.
            bln_lanzar_excepcion (bool): Si True, lanza ErrorDocumentoInvalido en lugar de retornar tupla.

        Returns:
            Tuple[bool, Optional[int], Optional[str], Optional[str]]: (True si es valido, False si excede; numero real de paginas; codigo de error; mensaje de error detallado).
            
        Raises:
            ErrorDocumentoInvalido: Si bln_lanzar_excepcion=True y la validación falla.
        """
        try:
            # Contar páginas del PDF sin procesarlo
            int_paginas_reales = self._contar_paginas_pdf_rapido(str_documento_base64)
            
            # Validar límite
            if int_paginas_reales <= int_max_paginas:
                self._logger.debug(
                    f"Validación de páginas OK: {int_paginas_reales}/{int_max_paginas}"
                )
                return True, int_paginas_reales, None, None
            
            # Excede el límite
            error_def = ErrorCatalog.DOCUMENTO_EXCEDE_PAGINAS
            str_mensaje_error = ErrorCatalog.generar_info_adicional(
                error_def,
                int_paginas_reales=int_paginas_reales,
                max_paginas=int_max_paginas
            )
            
            self._logger.warning(
                f"Documento rechazado: {int_paginas_reales} páginas excede límite de {int_max_paginas}"
            )
            
            if bln_lanzar_excepcion:
                raise ErrorDocumentoInvalido(
                    str_mensaje=str_mensaje_error,
                    str_codigo_error=error_def.codigo
                )
            
            return False, int_paginas_reales, error_def.codigo, str_mensaje_error
            
        except ErrorDocumentoInvalido:
            # Re-lanzar excepciones de dominio
            raise
        except Exception as exc:
            self._logger.error(f"Error validando límite de páginas del PDF: {exc}")
            # Si falla la validación por error técnico
            error_def = ErrorCatalog.ARCHIVO_CORRUPTO
            str_mensaje_error = f"Error al validar el documento PDF: {str(exc)}"
            
            if bln_lanzar_excepcion:
                raise ErrorDocumentoInvalido(
                    str_mensaje=str_mensaje_error,
                    str_codigo_error=error_def.codigo
                )
            
            return False, None, error_def.codigo, str_mensaje_error
    
    def validar_documento_completo(
        self,
        str_documento_base64: str,
        str_tipo_documento: str,
        int_max_paginas: Optional[int] = None
    ) -> int:
        """
        Valida completamente un documento antes de procesarlo.
        Lanza excepciones de dominio si hay errores de validación.

        Args:
            str_documento_base64 (str): Documento codificado en base64.
            str_tipo_documento (str): Tipo de documento (PDF, JPEG, etc.).
            int_max_paginas (Optional[int]): Número máximo de páginas permitido (solo PDFs).

        Returns:
            int: Número de páginas del documento (0 para imágenes).

        Raises:
            ErrorDocumentoInvalido: Si el documento no pasa las validaciones.
        """
        # Validar límite de páginas para PDFs
        if int_max_paginas is not None and self.es_pdf(str_tipo_documento):
            bln_valido, int_paginas_reales, str_codigo_error, str_mensaje_error = self.validar_limite_paginas_pdf(
                str_documento_base64,
                int_max_paginas
            )
            
            if not bln_valido:
                # Lanzar excepción con el mensaje y código de error
                raise ErrorDocumentoInvalido(
                    str_mensaje=str_mensaje_error,
                    str_codigo_error=str_codigo_error
                )
            
            return int_paginas_reales
        
        # Para imágenes u otros formatos sin límite de páginas
        return 0
    
    def _contar_paginas_pdf_rapido(self, str_documento_base64: str) -> int:
        """
        Cuenta paginas de un PDF sin procesarlo completamente (optimizacion).

        Solo lee los metadatos del PDF para obtener el numero de paginas, sin renderizar ni convertir a imagenes.

        Args:
            str_documento_base64 (str): Documento PDF en base64.

        Returns:
            int: Numero de paginas del PDF.

        Raises:
            Exception: Si hay error decodificando o abriendo el PDF.
        """
        try:
            # Decodificar base64
            pdf_bytes = base64.b64decode(str_documento_base64)
            
            # Abrir PDF solo para leer metadatos (sin renderizar)
            doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            num_paginas = len(doc)
            doc.close()
            
            self._logger.debug(f"PDF contiene {num_paginas} página(s)")
            return num_paginas
            
        except Exception as exc:
            self._logger.error(f"Error contando páginas del PDF: {exc}")
            raise
    
    @staticmethod
    def es_pdf(str_tipo_documento: str) -> bool:
        """
        Verifica si el tipo de documento es PDF.

        Args:
            str_tipo_documento (str): Tipo o extension del documento.

        Returns:
            bool: True si es PDF, False en caso contrario.
        """
        return str_tipo_documento.upper() == 'PDF'
    
    @staticmethod
    def es_imagen(str_tipo_documento: str) -> bool:
        """
        Verifica si el tipo de documento es una imagen.

        Args:
            str_tipo_documento (str): Tipo o extension del documento.

        Returns:
            bool: True si es imagen, False en caso contrario.
        """
        str_tipo_upper = str_tipo_documento.upper()
        return str_tipo_upper in ['JPEG', 'JPG', 'PNG', 'TIFF', 'TIF', 'BMP']
    
    @staticmethod
    def validar_magic_numbers(
        str_documento_base64: str,
        str_tipo_documento: str
    ) -> Tuple[bool, Optional[str]]:
        """
        Valida que el contenido base64 corresponda al tipo de documento declarado verificando los magic numbers (primeros bytes del archivo).

        Esta validacion previene que usuarios envien archivos con tipo incorrecto (ej: enviar un JPEG declarado como PDF).

        Args:
            str_documento_base64 (str): Documento codificado en base64.
            str_tipo_documento (str): Tipo declarado del documento (PDF, JPEG, PNG, etc.).

        Returns:
            Tuple[bool, Optional[str]]: (True si el tipo coincide, False si no; mensaje de error si no coincide).
        """
        if not str_documento_base64 or len(str_documento_base64) < 100:
            return False, "El documento base64 está vacío o es demasiado corto"
        
        try:
            # Decodificar los primeros bytes para verificar magic numbers
            decoded_bytes = base64.b64decode(str_documento_base64[:500])
            str_tipo_upper = str_tipo_documento.upper()
            
            # Delegar verificación a método específico
            return ValidacionesDocumento._verificar_magic_number_especifico(
                decoded_bytes, str_tipo_upper, str_tipo_documento
            )
            
        except base64.binascii.Error:
            return False, "El documento base64 no está codificado correctamente"
        except Exception as exc:
            return False, f"Error validando tipo de documento: {str(exc)}"
    
    @staticmethod
    def _verificar_magic_number_especifico(
        decoded_bytes: bytes,
        str_tipo_upper: str,
        str_tipo_original: str
    ) -> Tuple[bool, Optional[str]]:
        """
        Verifica magic numbers especificos por tipo de archivo usando filetype.

        Args:
            decoded_bytes (bytes): Bytes decodificados del archivo.
            str_tipo_upper (str): Tipo en mayusculas.
            str_tipo_original (str): Tipo original (para mensajes de error).

        Returns:
            Tuple[bool, Optional[str]]: (True si es valido, False si no; mensaje de error).
        """
        # Detectar el tipo real usando filetype
        kind = filetype.guess(decoded_bytes)
        formato_detectado = kind.mime if kind else "unknown"
        
        # Mapeo de tipos declarados a MIME esperados
        mapeo_mime = {
            'PDF': 'application/pdf',
            'JPEG': ValidacionesDocumento.MIME_IMAGE_JPEG,
            'JPG': ValidacionesDocumento.MIME_IMAGE_JPEG,
            'PNG': 'image/png',
            'BMP': 'image/bmp',
            'TIFF': ValidacionesDocumento.MIME_IMAGE_TIFF,
            'TIF': ValidacionesDocumento.MIME_IMAGE_TIFF
        }
        
        # Obtener MIME esperado
        mime_esperado = mapeo_mime.get(str_tipo_upper)
        
        if not mime_esperado:
            # Tipo no reconocido, permitir (para compatibilidad con código existente)
            return True, None
        
        # Verificar coincidencia
        if formato_detectado == mime_esperado:
            return True, None
        
        # Construir mensaje de error detallado
        formato_real_amigable = ValidacionesDocumento._mime_a_formato_amigable(formato_detectado)
        formato_esperado_amigable = ValidacionesDocumento._mime_a_formato_amigable(mime_esperado)
        
        return False, (
            f"Se esperaba un archivo en formato {formato_esperado_amigable} pero se recibió "
            f"un archivo en formato {formato_real_amigable}. "
            f"Por favor verifique que está cargando el tipo de archivo correcto."
        )
    
    @staticmethod
    def _mime_a_formato_amigable(mime_type: str) -> str:
        """
        Convierte un tipo MIME a un nombre de formato amigable.

        Args:
            mime_type (str): Tipo MIME (ej: "application/pdf").

        Returns:
            str: Formato en lenguaje amigable (ej: "PDF").
        """
        mapeo = {
            'application/pdf': 'PDF',
            ValidacionesDocumento.MIME_IMAGE_JPEG: 'JPEG/JPG',
            'image/png': 'PNG',
            'image/bmp': 'BMP',
            ValidacionesDocumento.MIME_IMAGE_TIFF: 'TIFF',
            'application/x-msdownload': 'ejecutable (no permitido)',
            'unknown': 'desconocido o corrupto'
        }
        return mapeo.get(mime_type, mime_type)

    @staticmethod
    def _detectar_formato_real(decoded_bytes: bytes) -> str:
        """
        Detecta el formato real del archivo usando filetype.

        Args:
            decoded_bytes (bytes): Primeros bytes del archivo.

        Returns:
            str: Formato detectado en lenguaje amigable.
        """
        kind = filetype.guess(decoded_bytes)
        if kind:
            return ValidacionesDocumento._mime_a_formato_amigable(kind.mime)
        return "desconocido o corrupto"
    
    @staticmethod
    def validar_parametros_solo_pdf(
        str_tipo_documento: str,
        str_paginas: Optional[str] = None,
        str_max_num_paginas: Optional[str] = None
    ) -> Tuple[bool, Optional[str]]:
        """
        Valida que parametros especificos de PDF solo se usen con documentos PDF.

        Parametros como str_paginas (ej: "1-3") y str_max_num_paginas solo tienen sentido para PDFs multipagina, no para imagenes.

        Args:
            str_tipo_documento (str): Tipo del documento.
            str_paginas (Optional[str]): Parametro de paginas a procesar (opcional).
            str_max_num_paginas (Optional[str]): Limite maximo de paginas (opcional).

        Returns:
            Tuple[bool, Optional[str]]: (True si es valido, False si no; mensaje de error si no es valido).
        """
        if not ValidacionesDocumento.es_pdf(str_tipo_documento):
            # No es PDF - verificar que no se usen parámetros de páginas
            
            if str_paginas and str_paginas != "-1":
                return False, (
                    "El parámetro 'str_paginas' solo puede usarse con documentos PDF. "
                    "Para imágenes debe ser '-1' (procesar imagen completa)"
                )
            
            if str_max_num_paginas and str_max_num_paginas != "":
                return False, (
                    "El parámetro 'str_max_num_paginas' solo puede usarse con documentos PDF. "
                    "Las imágenes tienen una sola página por definición"
                )
        
        return True, None
    
    @staticmethod
    def validar_tamano_archivo(
        str_documento_base64: str,
        int_tamano_minimo: int = None,
        int_tamano_maximo: int = None
    ) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Valida que el tamano del archivo este dentro de los limites permitidos.

        Esta validacion se ejecuta antes de decodificar el archivo completo, calculando el tamano aproximado desde el Base64.

        Args:
            str_documento_base64 (str): Documento codificado en base64.
            int_tamano_minimo (int): Tamano minimo en bytes (usa constante si es None).
            int_tamano_maximo (int): Tamano maximo en bytes (usa constante si es None).

        Returns:
            Tuple[bool, Optional[str], Optional[str]]: (True si es valido, False si no; codigo de error; mensaje de error detallado).
        """
        if int_tamano_minimo is None:
            int_tamano_minimo = ValidacionesDocumento.TAMANO_MINIMO_BYTES
        
        if int_tamano_maximo is None:
            int_tamano_maximo = ValidacionesDocumento.TAMANO_MAXIMO_BYTES
        
        # Calcular tamaño aproximado del archivo desde Base64
        # Fórmula: tamaño_real ≈ (len(base64) * 3) / 4
        # Restamos padding ('=' al final)
        str_base64_limpio = str_documento_base64.rstrip('=')
        int_tamano_aproximado = (len(str_base64_limpio) * 3) // 4
        
        # Validar tamaño mínimo
        if int_tamano_aproximado < int_tamano_minimo:
            error_def = ErrorCatalog.TAMANO_ARCHIVO_INVALIDO
            tamano_kb = int_tamano_minimo / 1024
            str_mensaje_error = (
                f"El archivo es demasiado pequeño ({int_tamano_aproximado} bytes). "
                f"El tamaño mínimo permitido es {tamano_kb:.1f} KB. "
                "Verifique que el archivo esté completo y no esté dañado"
            )
            return False, error_def.codigo, str_mensaje_error
        
        # Validar tamaño máximo
        if int_tamano_aproximado > int_tamano_maximo:
            error_def = ErrorCatalog.TAMANO_ARCHIVO_INVALIDO
            tamano_mb_actual = int_tamano_aproximado / (1024 * 1024)
            tamano_mb_maximo = int_tamano_maximo / (1024 * 1024)
            str_mensaje_error = (
                f"El archivo es demasiado grande ({tamano_mb_actual:.2f} MB). "
                f"El tamaño máximo permitido es {tamano_mb_maximo:.1f} MB. "
                "Por favor comprima o reduzca el tamaño del archivo."
            )
            return False, error_def.codigo, str_mensaje_error
        
        return True, None, None
    
    @staticmethod
    def validar_integridad_base64(str_documento_base64: str) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Valida que el string Base64 sea valido y pueda decodificarse correctamente.

        Esta validacion previene errores de decodificacion en etapas posteriores y es optimizada: solo decodifica una muestra pequena para verificar integridad sin procesar todo el archivo.

        Args:
            str_documento_base64 (str): Cadena supuestamente en base64.

        Returns:
            Tuple[bool, Optional[str], Optional[str]]: (True si es valido, False si no; codigo de error; mensaje de error detallado).
        """
        # Validar que no esté vacío
        if not str_documento_base64 or not str_documento_base64.strip():
            error_def = ErrorCatalog.BASE64_INVALIDO
            return False, error_def.codigo, "El documento está vacío. Por favor proporcione un archivo válido"
        
        # Validar caracteres permitidos en Base64
        # Base64 usa: A-Z, a-z, 0-9, +, /, = (padding)
        if not re.match(r'^[A-Za-z0-9+/]*={0,2}$', str_documento_base64):
            error_def = ErrorCatalog.BASE64_INVALIDO
            return False, error_def.codigo, (
                "El documento contiene caracteres inválidos. "
                "Debe estar codificado en Base64 estándar"
            )
        
        int_muestra_size = min(400, len(str_documento_base64))
        str_muestra = str_documento_base64[:int_muestra_size]
        
        # Ajustar muestra a múltiplo de 4 (requisito de Base64)
        str_muestra = str_muestra[:len(str_muestra) - (len(str_muestra) % 4)]
        
        # Intentar decodificar muestra para verificar integridad
        try:
            decoded_bytes = base64.b64decode(str_muestra, validate=True)
            
            # Validar que tenga contenido después de decodificar
            if len(decoded_bytes) == 0:
                error_def = ErrorCatalog.BASE64_INVALIDO
                return False, error_def.codigo, "El archivo decodificado está vacío"
            
            return True, None, None
            
        except Exception as exc:
            error_def = ErrorCatalog.BASE64_INVALIDO
            return False, error_def.codigo, (
                f"No se pudo decodificar el documento. "
                f"Verifique que esté correctamente codificado en Base64. Error: {str(exc)}"
            )
    
    @staticmethod
    def validar_archivo_corrupto(
        str_documento_base64: str,
        str_tipo_documento: str
    ) -> Tuple[bool, Optional[str], Optional[str]]:
        """
        Valida que el archivo no este corrupto o truncado verificando marcadores de fin.

        Esta validacion detecta archivos incompletos antes de intentar procesarlos.

        Args:
            str_documento_base64 (str): Documento codificado en base64.
            str_tipo_documento (str): Tipo del documento (PDF, JPEG, etc.).

        Returns:
            Tuple[bool, Optional[str], Optional[str]]: (True si es valido, False si no; codigo de error; mensaje de error detallado).
        """
        str_tipo_upper = str_tipo_documento.upper()
        
        # Solo validar tipos que tienen marcador de fin conocido
        if str_tipo_upper not in ValidacionesDocumento.MARCADORES_FIN:
            # No hay forma de validar este tipo, asumir válido
            return True, None, None
        
        try:
            # Decodificar para obtener bytes
            decoded_bytes = base64.b64decode(str_documento_base64)
            
            # Obtener marcador de fin esperado
            marcador_fin = ValidacionesDocumento.MARCADORES_FIN[str_tipo_upper]
            
            # Buscar el marcador en los últimos bytes del archivo
            # PDF: %%EOF puede tener espacios después
            # JPEG: FFD9 debe estar al final
            # PNG: IEND tiene estructura más compleja pero IEND es suficiente
            
            if str_tipo_upper == 'PDF':
                # Para PDF buscar %%EOF en los últimos 1024 bytes
                ultimos_bytes = decoded_bytes[-1024:] if len(decoded_bytes) > 1024 else decoded_bytes
                if marcador_fin not in ultimos_bytes:
                    error_def = ErrorCatalog.ARCHIVO_CORRUPTO
                    return False, error_def.codigo, (
                        "El archivo PDF está incompleto o corrupto. "
                        "No se encontró el marcador de fin de archivo esperado. "
                        "Por favor verifique que el archivo esté completo"
                    )
            
            elif str_tipo_upper in ['JPEG', 'JPG']:
                # Para JPEG el marcador debe estar al final (últimos 2 bytes)
                if not decoded_bytes.endswith(marcador_fin):
                    error_def = ErrorCatalog.ARCHIVO_CORRUPTO
                    return False, error_def.codigo, (
                        "El archivo JPEG está incompleto o corrupto. "
                        "No se encontró el marcador de fin de imagen. "
                        "Por favor verifique que el archivo esté completo"
                    )
            
            elif str_tipo_upper == 'PNG':
                # Para PNG buscar IEND en los últimos bytes
                ultimos_bytes = decoded_bytes[-100:] if len(decoded_bytes) > 100 else decoded_bytes
                if marcador_fin not in ultimos_bytes:
                    error_def = ErrorCatalog.ARCHIVO_CORRUPTO
                    return False, error_def.codigo, (
                        "El archivo PNG está incompleto o corrupto. "
                        "No se encontró el marcador de fin esperado. "
                        "Por favor verifique que el archivo esté completo"
                    )
            
            return True, None, None
            
        except Exception:
            # Si falla la decodificación, es un problema de Base64, no de corrupción
            # Este error será capturado por validar_integridad_base64
            return True, None, None
    
    @staticmethod
    def validar_base64(str_documento_base64: str) -> Tuple[bool, Optional[str]]:
        """
        Valida que una cadena sea un base64 valido.

        Args:
            str_documento_base64 (str): Cadena supuestamente en base64.

        Returns:
            Tuple[bool, Optional[str]]: (True si es valido, False si no; mensaje de error si es invalido).
        """
        if not str_documento_base64 or not str_documento_base64.strip():
            return False, "El documento base64 está vacío"
        
        try:
            # Intentar decodificar
            base64.b64decode(str_documento_base64, validate=True)
            return True, None
        except Exception as exc:
            logging.getLogger(__name__).warning(f"Base64 inválido: {exc}")
            return False, f"El documento no está codificado correctamente en base64: {str(exc)}"

    # ==========================================
    # Métodos adicionales de validación
    # ==========================================

    @staticmethod
    def validate_base64_input(
        str_documento_base64: str,
        str_tipo_documento: str,
        max_size_bytes: Optional[int] = None
    ) -> None:
        """
        Valida parámetros de entrada para documento en base64.
        
        Args:
            str_documento_base64: Documento codificado en base64
            str_tipo_documento: Tipo de documento (PDF, JPEG, PNG, etc.)
            max_size_bytes: Tamaño máximo permitido en bytes (default: 100MB)
            
        Raises:
            ErrorDocumentoInvalido: Si algún parámetro es inválido
        """
        # Validar que no estén vacíos
        if not str_documento_base64 or not str_documento_base64.strip():
            raise ErrorDocumentoInvalido("El documento base64 no puede estar vacío")
        
        if not str_tipo_documento or not str_tipo_documento.strip():
            raise ErrorDocumentoInvalido("El tipo de documento no puede estar vacío")
        
        # SEGURIDAD: Validar tamaño ANTES de decodificar (prevenir DoS)
        max_size = max_size_bytes or ValidacionesDocumento.MAX_BASE64_SIZE_BYTES
        if len(str_documento_base64) > max_size:
            size_mb = len(str_documento_base64) / (1024 * 1024)
            max_mb = max_size / (1024 * 1024)
            raise ErrorDocumentoInvalido(
                f"Documento excede tamaño máximo permitido: "
                f"{size_mb:.2f} MB > {max_mb:.2f} MB"
            )
        
        # Validar tipo de documento
        tipo_upper = str_tipo_documento.upper().strip()
        if tipo_upper not in ValidacionesDocumento.FORMATOS_SOPORTADOS:
            raise ErrorDocumentoInvalido(
                f"Tipo de documento no soportado: '{str_tipo_documento}'. "
                f"Tipos válidos: {', '.join(ValidacionesDocumento.FORMATOS_SOPORTADOS)}"
            )
    
    @staticmethod
    def validate_confidence_threshold(
        flt_umbral_confianza: float,
        param_name: str = "umbral de confianza"
    ) -> None:
        """
        Valida que el umbral de confianza esté en el rango válido.
        
        Args:
            flt_umbral_confianza: Umbral de confianza (0.0 - 1.0)
            param_name: Nombre del parámetro para mensajes de error
            
        Raises:
            ErrorValidacion: Si el umbral está fuera del rango válido
        """
        if not (ValidacionesDocumento.MIN_CONFIDENCE_THRESHOLD <= 
                flt_umbral_confianza <= 
                ValidacionesDocumento.MAX_CONFIDENCE_THRESHOLD):
            raise ErrorValidacion(
                f"El {param_name} debe estar entre "
                f"{ValidacionesDocumento.MIN_CONFIDENCE_THRESHOLD} y "
                f"{ValidacionesDocumento.MAX_CONFIDENCE_THRESHOLD}. "
                f"Valor recibido: {flt_umbral_confianza}"
            )
    
    @staticmethod
    def validate_page_range(
        str_paginas: Optional[str],
        int_total_paginas: int
    ) -> None:
        """
        Valida que el rango de páginas sea válido.
        
        Args:
            str_paginas: String con páginas ("-1", "1", "1-3", "1,3,5")
            int_total_paginas: Total de páginas del documento
            
        Raises:
            ErrorValidacion: Si el rango de páginas es inválido
        """
        if not str_paginas:
            return  # Rango vacío es válido (procesar todas)
        
        if int_total_paginas <= 0:
            raise ErrorValidacion("El total de páginas debe ser mayor a 0")
        
        # Validar formato básico
        if not str_paginas.strip():
            return
        
        # Validar que solo contenga números, comas, guiones y espacios
        if not re.match(r'^[\d,\-\s]+$', str_paginas.strip()):
            raise ErrorValidacion(
                f"Formato de páginas inválido: '{str_paginas}'. "
                f"Usar formato: '-1' (todas), '1' (una), '1-3' (rango), '1,3,5' (lista)"
            )
    
    @staticmethod
    def validate_file_size(
        int_tamanio_bytes: int,
        max_size_mb: int = 50
    ) -> None:
        """
        Valida que el tamaño del archivo esté dentro de los límites.
        
        Args:
            int_tamanio_bytes: Tamaño del archivo en bytes
            max_size_mb: Tamaño máximo permitido en MB
            
        Raises:
            ErrorValidacion: Si el archivo excede el tamaño máximo
        """
        if int_tamanio_bytes <= 0:
            raise ErrorValidacion("El tamaño del archivo debe ser mayor a 0")
        
        max_bytes = max_size_mb * 1024 * 1024
        if int_tamanio_bytes > max_bytes:
            size_mb = int_tamanio_bytes / (1024 * 1024)
            raise ErrorValidacion(
                f"Archivo excede tamaño máximo: {size_mb:.2f} MB > {max_size_mb} MB"
            )
    
    @staticmethod
    def sanitize_filename(filename: str, max_length: int = 255) -> str:
        """
        Sanitiza nombre de archivo para prevenir path traversal y otros ataques.
        
        Args:
            filename: Nombre de archivo original
            max_length: Longitud máxima del nombre
            
        Returns:
            Nombre de archivo sanitizado
        """
        # Eliminar path separators
        safe_name = Path(filename).name
        
        # Eliminar caracteres peligrosos, mantener solo alfanuméricos, guiones, puntos, espacios
        safe_name = re.sub(r'[^\w. -]', '', safe_name)
        
        # Limitar longitud
        if len(safe_name) > max_length:
            name_part, ext = safe_name.rsplit('.', 1) if '.' in safe_name else (safe_name, '')
            name_part = name_part[:max_length - len(ext) - 1]
            safe_name = f"{name_part}.{ext}" if ext else name_part
        
        return safe_name or "documento"  # Fallback si queda vacío
    
    @staticmethod
    def validate_modelo_version(
        str_modelo: Optional[str],
        str_version: Optional[str]
    ) -> Tuple[str, str]:
        """
        Valida y proporciona valores por defecto para modelo y versión.
        
        Args:
            str_modelo: Nombre del modelo (opcional)
            str_version: Versión del modelo (opcional)
            
        Returns:
            Tupla (modelo, version) con valores validados
        """
        modelo = str_modelo.strip() if str_modelo else "detector_yolo_1cls"
        version = str_version.strip() if str_version else "1.0.0"
        
        # Validar que no estén vacíos después de strip
        if not modelo:
            modelo = "detector_yolo_1cls"
        if not version:
            version = "1.0.0"
        
        return modelo, version

    # ==========================================
    # Métodos para validación de UploadFile (FastAPI multipart)
    # ==========================================

    ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
    ALLOWED_MIME_TYPES = {
        "application/pdf",
        MIME_IMAGE_JPEG,
        "image/png"
    }
    MAX_FILE_SIZE_MB = 50
    MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024

    @classmethod
    def _validate_file_exists(cls, file: UploadFile) -> None:
        """
        Valida que el archivo exista y tenga nombre.

        Args:
            file (UploadFile): Archivo subido.

        Raises:
            HTTPException: Si el archivo no existe o no tiene nombre.
        """
        if not file or not file.filename:
            logging.warning("Intento de subir archivo sin nombre")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No se proporciono un archivo valido"
            )

    @classmethod
    def _validate_extension(cls, filename: str, extensions: set) -> str:
        """
        Valida la extension del archivo.

        Args:
            filename (str): Nombre del archivo.
            extensions (set): Extensiones permitidas.

        Returns:
            str: Extension validada.

        Raises:
            HTTPException: Si la extension no es permitida.
        """
        file_ext = Path(filename).suffix.lower()
        if file_ext not in extensions:
            logging.warning(
                f"Extension no permitida: {file_ext}",
                extra={
                    "filename": filename,
                    "extension": file_ext,
                    "allowed_extensions": list(extensions)
                }
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Extension de archivo no permitida: {file_ext}. "
                       f"Extensiones permitidas: {', '.join(extensions)}"
            )
        return file_ext

    @staticmethod
    async def _read_file_content(file: UploadFile) -> bytes:
        """
        Lee el contenido del archivo.

        Args:
            file (UploadFile): Archivo subido.

        Returns:
            bytes: Contenido del archivo.

        Raises:
            HTTPException: Si ocurre un error al leer el archivo.
        """
        try:
            return await file.read()
        except Exception as e:
            logging.error(f"Error leyendo archivo: {str(e)}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Error al leer el archivo"
            )

    @classmethod
    def _validate_file_size(cls, file_content: bytes, filename: str, max_size_bytes: int) -> None:
        """
        Valida el tamano del archivo.

        Args:
            file_content (bytes): Contenido del archivo.
            filename (str): Nombre del archivo.
            max_size_bytes (int): Tamano maximo permitido en bytes.

        Raises:
            HTTPException: Si el archivo excede el tamano maximo permitido.
        """
        file_size = len(file_content)
        if file_size > max_size_bytes:
            logging.warning(
                f"Archivo excede tamano maximo: {file_size / 1024 / 1024:.2f}MB",
                extra={
                    "filename": filename,
                    "size_mb": file_size / 1024 / 1024,
                    "max_size_mb": max_size_bytes / 1024 / 1024
                }
            )
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"El archivo excede el tamano maximo permitido de "
                       f"{max_size_bytes / 1024 / 1024}MB. "
                       f"Tamano del archivo: {file_size / 1024 / 1024:.2f}MB"
            )

    @staticmethod
    def _check_mime_with_filetype(file_content: bytes) -> str:
        """
        Detecta el tipo MIME usando filetype (analisis de magic bytes).

        Args:
            file_content (bytes): Contenido del archivo.

        Returns:
            str: Tipo MIME detectado o "unknown" si no se puede determinar.
        """
        try:
            kind = filetype.guess(file_content)
            if kind is not None:
                return kind.mime
            return "unknown"
        except Exception as e:
            logging.warning(
                f"Error detectando MIME type con filetype: {str(e)}",
                exc_info=False
            )
            return "unknown"

    @classmethod
    def _validate_mime_type_upload(cls, file_content: bytes, filename: str, file_ext: str, mime_types: set) -> str:
        """
        Valida el tipo MIME del archivo usando analisis de magic bytes.

        Args:
            file_content (bytes): Contenido del archivo.
            filename (str): Nombre del archivo.
            file_ext (str): Extension del archivo.
            mime_types (set): Tipos MIME permitidos.

        Returns:
            str: Tipo MIME validado.

        Raises:
            HTTPException: Si el tipo MIME no es permitido o no se puede detectar.
        """
        detected_mime = cls._check_mime_with_filetype(file_content)

        if detected_mime == "unknown":
            logging.error(
                f"No se pudo detectar el tipo MIME del archivo: {filename}",
                extra={
                    "filename": filename,
                    "extension": file_ext
                }
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No se pudo validar el tipo de archivo. El archivo puede estar corrupto o no ser un formato valido."
            )

        if detected_mime not in mime_types:
            logging.warning(
                f"MIME type no permitido: {detected_mime}",
                extra={
                    "filename": filename,
                    "extension": file_ext,
                    "detected_mime": detected_mime,
                    "allowed_mimes": list(mime_types)
                }
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Tipo de archivo no permitido: {detected_mime}. "
                       f"El archivo debe ser uno de: {', '.join(mime_types)}"
            )

        return detected_mime

    @classmethod
    async def validate_file(
        cls,
        file: UploadFile,
        max_size_mb: Optional[int] = None,
        allowed_extensions: Optional[set] = None,
        allowed_mime_types: Optional[set] = None
    ) -> Tuple[bytes, str]:
        """
        Valida un archivo subido aplicando multiples capas de seguridad.

        Args:
            file (UploadFile): Archivo subido por el usuario.
            max_size_mb (int, opcional): Tamano maximo en MB.
            allowed_extensions (set, opcional): Extensiones permitidas.
            allowed_mime_types (set, opcional): Tipos MIME permitidos.

        Returns:
            tuple: Contenido del archivo y nombre sanitizado.

        Raises:
            HTTPException: Si la validacion falla en cualquier capa.
        """
        max_size_bytes = (max_size_mb or cls.MAX_FILE_SIZE_MB) * 1024 * 1024
        extensions = allowed_extensions or cls.ALLOWED_EXTENSIONS
        mime_types = allowed_mime_types or cls.ALLOWED_MIME_TYPES

        cls._validate_file_exists(file)
        file_ext = cls._validate_extension(file.filename, extensions)
        file_content = await cls._read_file_content(file)
        cls._validate_file_size(file_content, file.filename, max_size_bytes)
        detected_mime = cls._validate_mime_type_upload(file_content, file.filename, file_ext, mime_types)

        safe_filename = cls._sanitize_filename(file.filename, file_ext)

        logging.info(
            f"Archivo validado exitosamente: {safe_filename}",
            extra={
                "original_filename": file.filename,
                "safe_filename": safe_filename,
                "size_mb": len(file_content) / 1024 / 1024,
                "mime_type": detected_mime,
                "extension": file_ext
            }
        )

        return file_content, safe_filename

    @staticmethod
    def _sanitize_filename(original_filename: str, extension: str) -> str:
        """
        Sanitiza el nombre del archivo para prevenir path traversal.

        Args:
            original_filename (str): Nombre original del archivo.
            extension (str): Extension validada.

        Returns:
            str: Nombre de archivo sanitizado y unico.
        """
        unique_id = uuid.uuid4()
        safe_filename = f"{unique_id}{extension}"

        logging.debug(
            f"Nombre sanitizado: {original_filename} -> {safe_filename}",
            extra={
                "original": original_filename,
                "sanitized": safe_filename
            }
        )

        return safe_filename

    @staticmethod
    def validate_content_type_header(headers: Headers) -> None:
        """
        Valida el header Content-Type de la peticion.

        Args:
            headers (Headers): Headers de la peticion.

        Raises:
            HTTPException: Si Content-Type es invalido.
        """
        content_type = headers.get("content-type", "")

        if not content_type.startswith("multipart/form-data"):
            logging.warning(
                f"Content-Type invalido para upload: {content_type}",
                extra={"content_type": content_type}
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Content-Type debe ser multipart/form-data para uploads"
            )


# ==========================================
# Factory functions para validación de archivos UploadFile
# ==========================================

async def validate_pdf_file(file: UploadFile) -> Tuple[bytes, str]:
    """
    Valida un archivo PDF.

    Args:
        file (UploadFile): Archivo subido.

    Returns:
        tuple: Contenido y nombre sanitizado.
    """
    return await ValidacionesDocumento.validate_file(
        file=file,
        allowed_extensions={".pdf"},
        allowed_mime_types={"application/pdf"}
    )


async def validate_image_file(file: UploadFile) -> Tuple[bytes, str]:
    """
    Valida un archivo de imagen.

    Args:
        file (UploadFile): Archivo subido.

    Returns:
        tuple: Contenido y nombre sanitizado.
    """
    return await ValidacionesDocumento.validate_file(
        file=file,
        allowed_extensions={".jpg", ".jpeg", ".png"},
        allowed_mime_types={ValidacionesDocumento.MIME_IMAGE_JPEG, "image/png"}
    )


async def validate_document_file(file: UploadFile) -> Tuple[bytes, str]:
    """
    Valida un archivo de documento.

    Args:
        file (UploadFile): Archivo subido.

    Returns:
        tuple: Contenido y nombre sanitizado.
    """
    return await ValidacionesDocumento.validate_file(file=file)


# Instancia global para uso como singleton (opcional)
_validador_documentos = None


def get_validador_documentos() -> ValidacionesDocumento:
    """
    Obtiene la instancia singleton del validador de documentos.

    Returns:
        ValidacionesDocumento: Instancia del validador.
    """
    global _validador_documentos
    if _validador_documentos is None:
        _validador_documentos = ValidacionesDocumento()
    return _validador_documentos
