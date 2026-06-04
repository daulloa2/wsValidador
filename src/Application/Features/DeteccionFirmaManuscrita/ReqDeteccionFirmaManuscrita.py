import re
import base64
from typing import Optional, Dict, Any
from pydantic import BaseModel, ConfigDict, Field, field_validator, ValidationError
from src.Application.Common.MediaTr.Interfaces import IRequest
from src.Application.Common.ISO20022 import Header
from src.Application.Common.Validation.ValidacionesDocumento import ValidacionesDocumento

class VariablesDeteccion(BaseModel):
    """
    Variables específicas para la detección de firmas manuscritas.
    
    Estos son los campos del payload del request (dentro de dic_variables_deteccion).
    El header ISO20022 está en la clase DeteccionFirmaManuscritaCommand que contiene esta clase.
    """
    
    # IMPORTANTE: str_tipo_documento debe ir ANTES de str_documento_base64
    # porque el validator de base64 necesita acceder al tipo de documento
    
    str_tipo_documento: str = Field(
        ...,  # OBLIGATORIO
        description="Tipo de documento: PDF, JPEG, PNG",
        example="PDF"
    )
    
    str_documento_base64: str = Field(
        ...,  # OBLIGATORIO
        description="Documento en base64 (PDF o imagen)",
        min_length=1
    )
    
    flt_max_tamano_mb: float = Field(
        ...,
        gt=0.0,
        le=50.0,
        description="Tamaño máximo permitido del archivo en MB (0.1 a 50.0). OBLIGATORIO",
        example=5.0
    )
    
    str_paginas: str = Field(
        default="-1",  # OBLIGATORIO pero con default
        description="Paginas a procesar (SOLO PARA PDF): '-1' (todas), '1' (pagina 1), '1-3' (rango), '1,3,5' (especificas)",
        example="-1"
    )
    
    str_max_num_paginas: Optional[str] = Field(
        default=None,
        description="Numero maximo de paginas a procesar como string (SOLO PARA PDF, validacion adicional)",
        example="10"
    )
    
    str_nombre_archivo: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Nombre del archivo original (opcional, para logs)"
    )
    
    flt_umbral_confianza: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description=(
            "Umbral mínimo de confianza para detecciones (0.0-1.0). "
            "Si no se especifica (None), se usa el valor configurado en DETECCION_CONFIDENCE_THRESHOLD del .env. "
            "Ejemplo: 0.60 = solo detectar firmas con 60% o más de confianza"
        )
    )
    
    # ========== VALIDADORES PYDANTIC (FAIL-FAST) ==========
    # Los validadores se ejecutan en orden de declaración del campo
    
    @field_validator('flt_umbral_confianza', mode='before')
    @classmethod
    def validar_umbral_confianza(cls, v) -> Optional[float]:
        """
        Valida y convierte el umbral de confianza.
        
        Acepta None, string numérico o float.
        Si es string, lo convierte a float.
        
        Args:
            v: Valor del umbral (None, str o float)
            
        Returns:
            Optional[float]: Umbral como float o None
            
        Raises:
            ValueError: Si el string no puede convertirse a float válido
        """
        # Si es None, está bien (se usará el del .env)
        if v is None or v == "":
            return None
        
        # Si es string, convertir a float
        if isinstance(v, str):
            try:
                v = float(v)
            except ValueError as error:
                raise ValueError(
                    f"flt_umbral_confianza debe ser un número válido entre 0.0 y 1.0, recibido: '{v}'"
                ) from error
        
        # Validar rango
        if not isinstance(v, (int, float)):
            raise ValueError(
                f"flt_umbral_confianza debe ser un número, recibido tipo: {type(v).__name__}"
            )
        
        if not (0.0 <= v <= 1.0):
            raise ValueError(
                f"flt_umbral_confianza debe estar entre 0.0 y 1.0, recibido: {v}"
            )
        
        return float(v)
    
    
    @field_validator('str_tipo_documento')
    @classmethod
    def validar_tipo_documento(cls, v: str) -> str:
        """
        Valida que el tipo de documento sea soportado usando la clase generica.

        Args:
            v (str): Tipo de documento.

        Returns:
            str: Tipo de documento en mayusculas si es valido.

        Raises:
            ValueError: Si el tipo de documento no es soportado.
        """
        bln_valido, _, str_mensaje_error = ValidacionesDocumento.validar_formato_documento(v)
        if not bln_valido:
            raise ValueError(str_mensaje_error)
        return v.upper()
    
    @field_validator('str_documento_base64')
    @classmethod
    def validar_documento_base64(cls, v: str, info) -> str:
        """
        Realiza validaciones tempranas del documento Base64.
        
         ACTUALIZADO para usar Base64Handler y DocumentoValidator (evitar duplicación).
        
        Validaciones:
        1. Tamano del archivo (prevención DoS)
        2. Integridad del Base64
        3. Magic numbers (tipo real vs declarado)
        4. Archivo corrupto/truncado

        Args:
            v (str): Documento en base64.
            info: Informacion contextual del validador.

        Returns:
            str: Documento en base64 si es valido.

        Raises:
            ValueError: Si alguna validacion falla.
        """
        from src.Application.Common.Helpers.Base64Handler import Base64Handler
        
        # VALIDACIÓN 1: Integridad Base64 - usar Base64Handler
        if not Base64Handler.is_valid_base64(v, strict=True):
            raise ValueError("El documento Base64 es invalido o esta corrupto")
        
        # VALIDACIÓN 2: Archivo corrupto/truncado
        tipo_documento = info.data.get('str_tipo_documento', '')
        if tipo_documento:
            bln_valido, _, str_mensaje = ValidacionesDocumento.validar_archivo_corrupto(v, tipo_documento)
            if not bln_valido:
                raise ValueError(str_mensaje)
        
        return v
    
    @field_validator('str_paginas')
    @classmethod
    def validar_paginas(cls, v: str, info) -> str:
        """
        Valida el formato de paginas y que solo se use con PDFs.

        Args:
            v (str): Valor de paginas.
            info: Informacion contextual del validador.

        Returns:
            str: Valor de paginas si es valido.

        Raises:
            ValueError: Si el formato es invalido o se usa incorrectamente.
        """
        # Obtener tipo de documento del contexto
        tipo_documento = info.data.get('str_tipo_documento', '').upper()
        
        # Si no es PDF y se especificó algo diferente a "-1", es error
        if tipo_documento != 'PDF' and v != '-1':
            raise ValueError(
                'str_paginas solo puede usarse con documentos PDF. '
                'Para imágenes debe ser "-1" (procesar imagen completa)'
            )
        
        if v == '-1':
            return v
        
        # Validar formato: números separados por comas o guiones
        if not re.match(r'^(\d+(-\d+)?)(,\d+(-\d+)?)*$', v):
            raise ValueError(
                'Formato de páginas inválido. Use: "-1" (todas), "1" (una), "1-3" (rango), "1,3,5" (específicas)'
            )
        return v
    
    @field_validator('str_max_num_paginas')
    @classmethod
    def validar_max_num_paginas(cls, v: Optional[str], info) -> Optional[str]:
        """
        Valida que str_max_num_paginas sea un numero valido y solo para PDFs.

        Args:
            v (Optional[str]): Valor de maximo numero de paginas.
            info: Informacion contextual del validador.

        Returns:
            Optional[str]: Valor si es valido, None si no aplica.

        Raises:
            ValueError: Si el valor es invalido o se usa incorrectamente.
        """
        if v is None or v == "":
            return None
        
        # Obtener tipo de documento del contexto
        tipo_documento = info.data.get('str_tipo_documento', '').upper()
        
        # Si no es PDF, no se permite especificar límite de páginas
        if tipo_documento != 'PDF':
            raise ValueError(
                'str_max_num_paginas solo puede usarse con documentos PDF. '
                'Las imágenes tienen una sola página por definición'
            )
        
        try:
            num = int(v)
            if num < 1 or num > 100:
                raise ValueError('str_max_num_paginas debe estar entre 1 y 100')
            return v
        except ValueError as error:
            if 'debe estar entre' in str(error):
                raise
            raise ValueError('str_max_num_paginas debe ser un número entero válido') from error
    
    # NOTA: Las validaciones de Base64, Magic Numbers y Archivo Corrupto
    # ahora están en el validator validar_documento_base64 usando ValidacionesDocumento
    
    def get_max_num_paginas_as_int(self) -> Optional[int]:
        """
        Convierte str_max_num_paginas a entero.

        Returns:
            Optional[int]: Valor entero si es valido, None si no aplica.
        """
        if self.str_max_num_paginas is None or self.str_max_num_paginas == "":
            return None
        try:
            return int(self.str_max_num_paginas)
        except ValueError:
            return None


class DeteccionFirmaManuscritaCommand(Header, IRequest):
    """
    Comando para detectar firmas manuscritas en documentos.

    Hereda de Header e implementa IRequest.
    """

    model_config = ConfigDict(from_attributes=True, json_schema_extra={
        "example": {
            "str_id_transaccion": "TXN20241006001",
            "str_ente": "COOPMEGO",
            "str_nemonico_canal": "CANVEN",
            "str_id_sistema": "74",
            "str_app": "MEGONLINE",
            "str_id_servicio": "REQ_DETECTAR_FIRMAS_MANUSCRITAS",
            "str_version_servicio": "1.0",
            "str_id_usuario": "USER123",
            "str_mac_dispositivo": "AA:BB:CC:DD:EE:FF",
            "str_ip_dispositivo": "10.0.0.1",
            "str_remitente": "MEGO",
            "str_receptor": "COOPMEGO",
            "str_tipo_peticion": "REQ",
            "str_login": "usuario_ejemplo",
            "str_latitud": "-0.1807",
            "str_longitud": "-78.4678",
            "str_pais": "EC",
            "str_sesion": "SES123456789",
            "str_id_oficina": "1",
            "dic_variables_deteccion": {
                "str_documento_base64": "JVBERi0xLjQKJeLjz9MKMSAwIG9iago8PC9UeXBlL...",
                "str_tipo_documento": "PDF",
                "str_paginas": "-1",
                "str_max_num_paginas": "10",
                "str_nombre_archivo": "contrato_firmado.pdf",
                "flt_umbral_confianza": 0.25
            }
        }
    })

    dic_variables_deteccion: VariablesDeteccion = Field(
        ...,
        description="Variables especificas para la deteccion de firmas"
    )


