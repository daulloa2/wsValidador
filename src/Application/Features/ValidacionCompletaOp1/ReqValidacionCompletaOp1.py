import re
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, ConfigDict, Field, field_validator
from src.Application.Common.MediaTr.Interfaces import IRequest
from src.Application.Common.ISO20022 import Header
from src.Application.Common.Validation.ValidacionesDocumento import ValidacionesDocumento


# Reutilizar modelos del endpoint 2
from src.Application.Features.ValidacionOCR.ReqValidacionOCR import (
    DicDocumento,
    DicInfoSocio,
    DicInfoContenido
)


class DicConfigFirmas(BaseModel):
    """Configuración para detección de firmas manuscritas."""
    
    flt_umbral_confianza_firmas: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description=(
            "Umbral mínimo de confianza para detecciones de firmas (0.0-1.0). "
            "OBLIGATORIO. Ejemplo: 0.60 = solo detectar firmas con 60% o más de confianza"
        )
    )


class DicConfigOCRCompleta(BaseModel):
    """Configuración de validación OCR y contenido para endpoint completo."""
    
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


class DicVariablesValidacionCompleta(BaseModel):
    """Variables de validación reestructuradas para endpoint completo (firmas + OCR)."""
    
    dic_documento: DicDocumento = Field(
        ...,
        description="Información del documento a procesar"
    )
    
    dic_config_firmas: DicConfigFirmas = Field(
        ...,
        description="Configuración para detección de firmas manuscritas"
    )
    
    dic_config_ocr: DicConfigOCRCompleta = Field(
        ...,
        description="Configuración de validación OCR y contenido"
    )


class ValidacionCompletaOp1Command(Header, IRequest):
    """
    Comando para validación completa de documentos (Endpoint 3).
    Combina detección de firmas + OCR en paralelo.
    Hereda de Header (BaseModel) e IRequest para compatibilidad con FastAPI y Mediatr.
    
    Estructura jerárquica:
    - dic_variables_validacion
      - dic_documento (información del archivo)
      - dic_config_firmas (umbral de confianza)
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
            "str_id_servicio": "REQ_VALIDACION_DOCUMENTO_COMPLETO_OP1",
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
                "dic_config_firmas": {
                    "flt_umbral_confianza_firmas": 0.60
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

    dic_variables_validacion: DicVariablesValidacionCompleta = Field(
        ...,
        description="Variables de validación completa organizadas jerárquicamente"
    )
    
    def get_variables_planas(self):
        """Retorna variables en formato plano (estructura anterior) para handlers."""
        from src.Application.Common.Helpers.RequestMappers import crear_objeto_variables_completa_op1
        return crear_objeto_variables_completa_op1(
            self.dic_variables_validacion.model_dump()
        )
    
    @property
    def dic_variables_ocr(self):
        """
        Permite que BaseDocumentHandler acceda a atributos planos via getattr().
        """
        return self.get_variables_planas()
    
    @field_validator('dic_variables_validacion')
    @classmethod
    def validar_estructura(cls, v: DicVariablesValidacionCompleta) -> DicVariablesValidacionCompleta:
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


class ReqValidacionCompletaOp1(Header):
    """
    Request completo para validación completa Op1 (Endpoint 3).
    Incluye cabecera ISO20022 + comando de validación.
    """
    
    dic_variables_validacion: DicVariablesValidacionCompleta = Field(
        ...,
        description="Variables de validación completa (firmas + OCR)",
        alias="dic_variables_validacion"
    )
    
    @property
    def dic_variables_ocr(self):
        """
        Permite que BaseDocumentHandler acceda a atributos planos via getattr().
        """
        from src.Application.Common.Helpers.RequestMappers import crear_objeto_variables_completa_op1
        return crear_objeto_variables_completa_op1(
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
                "str_id_servicio": "REQ_VALIDACION_DOCUMENTO_COMPLETO_OP1",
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
                    "dic_config_firmas": {
                        "flt_umbral_confianza_firmas": 0.60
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
