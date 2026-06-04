import re
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, ConfigDict, Field, field_validator
from src.Application.Common.MediaTr.Interfaces import IRequest
from src.Application.Common.ISO20022 import Header
from src.Application.Common.Validation.ValidacionesDocumento import ValidacionesDocumento


class DicDocumento(BaseModel):
    """Información del documento a procesar."""
    
    str_tipo_documento: str = Field(
        ...,
        description="Tipo de documento: PDF, JPEG, PNG",
        example="PDF"
    )
    
    str_documento_base64: str = Field(
        ...,
        description="Documento en base64 (PDF o imagen)",
        min_length=1
    )
    
    str_nombre_archivo: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Nombre del archivo original (opcional, para logs)"
    )
    
    str_max_num_paginas: Optional[str] = Field(
        default=None,
        description="Número máximo de páginas a procesar como string (SOLO PARA PDF)",
        example="10"
    )
    
    str_paginas: str = Field(
        default="-1",
        description="Páginas a procesar (SOLO PARA PDF): '-1' (todas), '1' (página 1), '1-3' (rango), '1,3,5' (específicas)",
        example="-1"
    )
    
    flt_max_tamano_mb: float = Field(
        ...,
        gt=0.0,
        le=50.0,
        description="Tamaño máximo permitido del archivo en MB (0.1 a 50.0). OBLIGATORIO",
        example=5.0
    )
    
    flt_umbral_validacion_promedio: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description=(
            "Umbral mínimo del score promedio ponderado (título + frases) para considerar documento válido (0.0-1.0). "
            "OBLIGATORIO. Ejemplo: 0.75 = documento válido si score total >= 75%"
        )
    )


class DicInfoSocio(BaseModel):
    """Información del socio para validación de identidad."""
    
    str_cedula_socio: Optional[str] = Field(
        default=None,
        max_length=20,
        description="Cédula del socio a buscar en el documento (opcional)"
    )
    
    str_nombre_socio: Optional[str] = Field(
        default=None,
        max_length=200,
        description="Nombre completo del socio a buscar en el documento (opcional)"
    )
    
    @field_validator('str_cedula_socio')
    @classmethod
    def validar_cedula_socio(cls, v: Optional[str]) -> Optional[str]:
        """Valida formato de cédula ecuatoriana si se proporciona."""
        if v is None or v == "":
            return None
        
        v_limpia = v.strip()
        v_solo_digitos = ''.join(c for c in v_limpia if c.isdigit())
        
        if len(v_solo_digitos) < 10:
            raise ValueError(
                f"str_cedula_socio debe tener al menos 10 dígitos (cédula ecuatoriana), "
                f"recibido: {len(v_solo_digitos)} dígitos"
            )
        
        if len(v_solo_digitos) > 13:
            raise ValueError(
                f"str_cedula_socio no puede tener más de 13 dígitos (RUC ecuatoriano), "
                f"recibido: {len(v_solo_digitos)} dígitos"
            )
        
        if len(v_solo_digitos) not in [10, 13]:
            raise ValueError(
                f"str_cedula_socio debe tener exactamente 10 dígitos (cédula) o 13 dígitos (RUC), "
                f"recibido: {len(v_solo_digitos)} dígitos"
            )
        
        return v_limpia
    
    @field_validator('str_nombre_socio')
    @classmethod
    def validar_nombre_socio(cls, v: Optional[str]) -> Optional[str]:
        """Valida nombre del socio si se proporciona."""
        if v is None or v == "":
            return None
        
        v_limpio = v.strip()
        
        if len(v_limpio) < 3:
            raise ValueError(
                f"str_nombre_socio debe tener al menos 3 caracteres, recibido: {len(v_limpio)}"
            )
        
        if not any(c.isalpha() for c in v_limpio):
            raise ValueError(
                "str_nombre_socio debe contener al menos una letra"
            )
        
        return v_limpio


class DicInfoContenido(BaseModel):
    """Información del contenido esperado del documento (título y frases clave)."""
    
    str_titulo_esperado: str = Field(
        ...,
        max_length=500,
        description="Título esperado del documento para validación. Se busca con matching difuso tolerante a errores OCR"
    )
    
    lst_frases_clave: List[str] = Field(
        ...,
        min_length=3,
        description="Lista de frases clave que deben aparecer en el documento. Se busca con matching difuso. Mínimo 3 frases requeridas para validación exitosa."
    )
    
    flt_umbral_frases: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description=(
            "Umbral mínimo de similitud para considerar cada frase como encontrada (0.0-1.0). "
            "OBLIGATORIO. Ejemplo: 0.80 = solo aceptar frases con 80% o más de similitud"
        )
    )
    
    flt_umbral_confianza_ocr: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description=(
            "Umbral mínimo de confianza para detecciones OCR (0.0-1.0). "
            "OBLIGATORIO. Ejemplo: 0.80 = solo aceptar texto con 80% o más de confianza del motor OCR"
        )
    )
    
    flt_umbral_titulo: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description=(
            "Umbral mínimo de similitud para considerar el título como válido (0.0-1.0). "
            "OBLIGATORIO. Ejemplo: 0.85 = solo aceptar títulos con 85% o más de similitud"
        )
    )
    
    str_paginas_titulo: str = Field(
        default="-1",
        description="Páginas donde buscar el título: '-1' (primera página), '1' (página 1), '1-3' (rango), '1,3,5' (específicas)",
        example="-1"
    )


class DicConfigOCR(BaseModel):
    """Configuración de validación OCR y contenido."""
    
    dic_info_contenido: DicInfoContenido = Field(
        ...,
        description="Información del contenido esperado (título, frases clave, umbrales)"
    )
    
    dic_info_socio: DicInfoSocio = Field(
        default_factory=DicInfoSocio,
        description="Información del socio para validación de identidad (opcional)"
    )
    
    # Parámetros adicionales para búsqueda de socio
    flt_umbral_datos_socio: float = Field(
        default=0.80,
        ge=0.0,
        le=1.0,
        description=(
            "Umbral mínimo de similitud para validar datos del socio (0.0-1.0). "
            "Ejemplo: 0.80 = datos válidos si similitud >= 80%"
        )
    )
    
    int_pagina_busqueda_socio: int = Field(
        default=1,
        ge=1,
        description="Página donde buscar los datos del socio (default: 1 = primera página)"
    )
    
    flt_porcentaje_superior_socio: float = Field(
        default=0.35,
        ge=0.0,
        le=1.0,
        description=(
            "Porcentaje del texto superior de la página donde buscar datos del socio. "
            "Ejemplo: 0.35 = buscar en el 35% superior del texto de la página"
        )
    )


class DicVariablesValidacion(BaseModel):
    """Variables de validación reestructuradas para endpoint OCR."""
    
    dic_documento: DicDocumento = Field(
        ...,
        description="Información del documento a procesar"
    )
    
    dic_config_ocr: DicConfigOCR = Field(
        ...,
        description="Configuración de validación OCR y contenido"
    )


class ValidacionOCRCommand(Header, IRequest):
    """
    Comando para validación OCR de documentos (Endpoint 2).
    Hereda de Header (BaseModel) e IRequest para compatibilidad con FastAPI y Mediatr.
    
    Estructura jerárquica:
    - dic_variables_validacion
      - dic_documento (información del archivo)
      - dic_config_ocr
        - dic_info_contenido (título, frases, umbrales)
        - dic_info_socio (cédula, nombre)
    """
    
    model_config = ConfigDict(json_schema_extra={
        "example": {
            "str_id_transaccion": "TXN20241006001",
            "str_ente": "COOPMEGO",
            "str_nemonico_canal": "CANVEN",
            "str_id_sistema": "74",
            "str_app": "MEGONLINE",
            "str_id_servicio": "REQ_VALIDAR_OCR_DOCUMENTO",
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
            "dic_variables_validacion": {
                "dic_documento": {
                    "str_tipo_documento": "PDF",
                    "str_documento_base64": "JVBERi0xLjQKJeLjz9...",
                    "str_nombre_archivo": "autorizacion_datos.pdf",
                    "str_max_num_paginas": "1",
                    "str_paginas": "-1",
                    "flt_max_tamano_mb": 5.0,
                    "flt_umbral_validacion_promedio": 0.75
                },
                "dic_config_ocr": {
                    "dic_info_contenido": {
                        "str_titulo_esperado": "Autorización para el Tratamiento de Datos Personales",
                        "lst_frases_clave": [
                            "en calidad de Responsable realice el tratamiento de mis DATOS",
                            "Ley Orgánica de Protección de Datos Personales y su Reglamento General",
                            "no será responsable de los resultados derivados del procesamiento de DATOS erróneos"
                        ],
                        "flt_umbral_frases": 0.80,
                        "flt_umbral_confianza_ocr": 0.80,
                        "flt_umbral_titulo": 0.85,
                        "str_paginas_titulo": "-1"
                    },
                    "dic_info_socio": {
                        "str_cedula_socio": "1234567890",
                        "str_nombre_socio": "JUAN PEREZ GOMEZ"
                    },
                    "flt_umbral_datos_socio": 0.80,
                    "int_pagina_busqueda_socio": 1,
                    "flt_porcentaje_superior_socio": 0.35
                }
            }
        }
    })

    dic_variables_validacion: DicVariablesValidacion = Field(
        ...,
        description="Variables de validación OCR organizadas jerárquicamente"
    )
    
    @property
    def dic_variables_ocr(self):
        """
        Mapea la estructura jerárquica a la estructura plana esperada por los handlers.
        """
        from src.Application.Common.Helpers.RequestMappers import crear_objeto_variables_ocr
        return crear_objeto_variables_ocr(
            self.dic_variables_validacion.model_dump()
        )
    
    @field_validator('dic_variables_validacion')
    @classmethod
    def validar_estructura(cls, v: DicVariablesValidacion) -> DicVariablesValidacion:
        """Validaciones cruzadas de la estructura completa."""
        # Validar base64
        doc = v.dic_documento
        
        if not doc.str_documento_base64:
            raise ValueError("str_documento_base64 no puede estar vacío")
        
        ValidacionesDocumento.validar_base64(doc.str_documento_base64)
        
        # Validar tipo de documento
        tipo_doc_upper = doc.str_tipo_documento.upper()
        if tipo_doc_upper not in ['PDF', 'JPEG', 'JPG', 'PNG']:
            raise ValueError(
                f"str_tipo_documento debe ser PDF, JPEG, JPG o PNG. Recibido: {doc.str_tipo_documento}"
            )
        
        # Validar tamaño (estimación ligera sin decodificar base64)
        int_estimated_bytes = (len(doc.str_documento_base64) * 3) // 4
        tamano_mb = int_estimated_bytes / (1024 * 1024)
        
        if tamano_mb > doc.flt_max_tamano_mb:
            raise ValueError(
                f"Documento excede tamaño máximo permitido: {tamano_mb:.2f} MB > {doc.flt_max_tamano_mb} MB"
            )
        
        # Validar que al menos una frase clave esté configurada
        if len(v.dic_config_ocr.dic_info_contenido.lst_frases_clave) < 3:
            raise ValueError(
                f"Se requieren al menos 3 frases clave para validación. "
                f"Recibidas: {len(v.dic_config_ocr.dic_info_contenido.lst_frases_clave)}"
            )
        
        return v


class ReqValidacionOCR(Header):
    """
    Request completo para validación OCR (Endpoint 2).
    Incluye cabecera ISO20022 + comando de validación.
    """
    
    dic_variables_validacion: DicVariablesValidacion = Field(
        ...,
        description="Variables de validación OCR",
        alias="dic_variables_validacion"
    )
    
    @property
    def dic_variables_ocr(self):
        """
        Property de compatibilidad para acceso interno con estructura plana.
        Mapea la estructura jerárquica a la estructura plana esperada por los handlers.
        """
        from src.Application.Common.Helpers.RequestMappers import crear_objeto_variables_ocr
        return crear_objeto_variables_ocr(
            self.dic_variables_validacion.model_dump()
        )
    
    class Config:
        json_schema_extra = {
            "example": {
                "str_id_transaccion": "TXN20241006001",
                "str_ente": "COOPMEGO",
                "str_nemonico_canal": "CANVEN",
                "str_id_sistema": "74",
                "str_app": "MEGONLINE",
                "str_id_servicio": "REQ_VALIDAR_OCR_DOCUMENTO",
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
                "dic_variables_validacion": {
                    "dic_documento": {
                        "str_tipo_documento": "PDF",
                        "str_documento_base64": "JVBERi0xLjQKJeLjz9...",
                        "str_nombre_archivo": "autorizacion_datos.pdf",
                        "str_max_num_paginas": "1",
                        "str_paginas": "-1",
                        "flt_max_tamano_mb": 5.0,
                        "flt_umbral_validacion_promedio": 0.75
                    },
                    "dic_config_ocr": {
                        "dic_info_contenido": {
                            "str_titulo_esperado": "Autorización para el Tratamiento de Datos Personales",
                            "lst_frases_clave": [
                                "en calidad de Responsable realice el tratamiento de mis DATOS",
                                "Ley Orgánica de Protección de Datos Personales y su Reglamento General",
                                "no será responsable de los resultados derivados del procesamiento de DATOS erróneos"
                            ],
                            "flt_umbral_frases": 0.80,
                            "flt_umbral_confianza_ocr": 0.80,
                            "flt_umbral_titulo": 0.85,
                            "str_paginas_titulo": "-1"
                        },
                        "dic_info_socio": {
                            "str_cedula_socio": "1234567890",
                            "str_nombre_socio": "JUAN PEREZ GOMEZ"
                        },
                        "flt_umbral_datos_socio": 0.80,
                        "int_pagina_busqueda_socio": 1,
                        "flt_porcentaje_superior_socio": 0.35
                    }
                }
            }
        }
