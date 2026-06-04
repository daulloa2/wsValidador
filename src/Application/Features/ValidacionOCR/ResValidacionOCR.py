from typing import Dict, Any, Optional
from pydantic import Field
from src.Application.Common.MediaTr.Interfaces import IResponse
from src.Application.Common.ISO20022 import ResComun

# Constantes para ejemplos de schema JSON
_EJEMPLO_NOMBRE_SOCIO_NORM = "JUAN PABLO GARCIA POLO"


class ResValidacionOCR(ResComun, IResponse):
    """
    Respuesta para la validacion OCR de documentos.
    Hereda de ResComun e implementa IResponse.
    """
    
    dic_metricas_ocr: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Metricas detalladas del motor Tesseract OCR: tiempo, idioma, DPI, texto completo, titulo y frases encontradas"
    )
    
    dic_mensajes_validacion: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Mensajes contextuales de validacion generados por GeneradorMensajesService: tipo alerta, titulo, mensaje detallado, recomendaciones, accion recomendada"
    )
    
    class Config:
        """Configuracion del modelo Pydantic"""
        from_attributes = True
        json_schema_extra = {
            "example": {
                "str_res_codigo": "000",
                "str_res_mensaje": "Procesamiento OCR completado exitosamente",
                "str_res_estado_transaccion": "OK",
                "str_res_original_id_servicio": "REQ_VALIDACION_OCR_DOCUMENTO",
                "dic_metricas_ocr": {
                    "str_resultado": "EXITOSO",
                    "flt_score_total_promedio_ocr": 0.92,
                    "flt_score_titulo_ocr": 0.95,
                    "flt_score_frases_ocr": 0.88,
                    "flt_tiempo_procesamiento_ocr": 2.35,
                    "int_total_frases_buscadas": 3,
                    "int_frases_encontradas": 2,
                    "str_texto_completo": "Este es el texto completo extraido del documento por OCR...",
                    "dic_titulo": {
                        "str_titulo_buscado": "Autorización de Tratamiento de Datos",
                        "bln_encontrado": True,
                        "str_texto_encontrado": "autorizacion de tratamiento de datos",
                        "flt_similitud": 0.95,
                        "int_pagina": 1,
                        "str_tipo_coincidencia": "ALTA"
                    },
                    "lst_frases_clave": [
                        {
                            "str_frase_buscada": "en calidad de Responsable realice el tratamiento de mis DATOS",
                            "bln_encontrada": True,
                            "str_texto_encontrado": "en calidad de responsable realice el tratamiento de mis datos",
                            "flt_similitud": 1.0,
                            "int_pagina": 1,
                            "str_tipo_coincidencia": "EXACTA",
                            "str_contexto": "...para que, en calidad de Responsable realice el tratamiento de mis DATOS (biométricos, genéticos..."
                        },
                        {
                            "str_frase_buscada": "Ley Orgánica de Protección de Datos Personales",
                            "bln_encontrada": True,
                            "str_texto_encontrado": "ley organica de proteccion de datos personales",
                            "flt_similitud": 1.0,
                            "int_pagina": 1,
                            "str_tipo_coincidencia": "EXACTA",
                            "str_contexto": "...que contemple la Ley Orgánica de Protección de Datos Personales y su Reglamento General..."
                        },
                        {
                            "str_frase_buscada": "Fútbol por canal center",
                            "bln_encontrada": False,
                            "str_texto_encontrado": None,
                            "flt_similitud": 0.0,
                            "int_pagina": None,
                            "str_tipo_coincidencia": "NO_ENCONTRADA",
                            "str_contexto": None
                        }
                    ],
                    "dic_datos_socio": {
                        "str_cedula_esperada": "1234567890",
                        "str_nombre_esperado": "Juan Pérez García",
                        "str_cedula_detectada": "1234567890",
                        "str_nombre_detectado": _EJEMPLO_NOMBRE_SOCIO_NORM,
                        "bln_cedula_encontrada": True,
                        "bln_nombre_encontrado": True,
                        "flt_similitud_cedula": 1.0,
                        "flt_similitud_nombre": 0.95,
                        "flt_score_combinado_socio": 0.98,
                        "str_metodo_validacion": "AMBOS_ALTA_PRECISION",
                        "bln_datos_socio_validos": True
                    }
                }
            }
        }
