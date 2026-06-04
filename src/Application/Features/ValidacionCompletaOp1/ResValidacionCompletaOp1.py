from typing import Dict, Any, Optional
from pydantic import Field
from src.Application.Common.MediaTr.Interfaces import IResponse
from src.Application.Common.ISO20022 import ResComun

_EJEMPLO_NOMBRE_SOCIO_NORM = "JUAN PABLO GARCIA POLO"


class ResValidacionCompletaOp1(ResComun, IResponse):
    """
    Respuesta para validación completa Op1: Detección de firmas manustritas + OCR en paralelo.
    
    Combina resultados de ambos procesos ejecutados simultáneamente,
    incluyendo métricas de eficiencia del paralelismo.
    """
    
    dic_metricas_firmas: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Metricas detalladas del modelo YOLO: confianza modelo, tiempo de inferencia, dispositivo usado"
    )
    
    dic_metricas_ocr: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Metricas detalladas del motor Tesseract OCR: tiempo, idioma, DPI, texto completo, titulo y frases encontradas"
    )
    
    dic_mensajes_validacion: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Mensajes contextuales de validacion generados por GeneradorMensajesService: tipo alerta, titulo, mensaje detallado, recomendaciones, accion recomendada"
    )
    
    dic_metricas_combinadas: Dict[str, Any] = Field(
        default_factory=lambda: {
            "flt_tiempo_total_paralelo_segundos": 0.0,
            "flt_tiempo_deteccion_firmas_segundos": 0.0,
            "flt_tiempo_validacion_ocr_segundos": 0.0,
            "int_total_paginas_procesadas": 0,
            "bln_deteccion_firmas_exitoso": False,
            "bln_validacion_ocr_exitoso": False
        },
        description="Metricas de ejecucion paralela: tiempos y estado de ambos procesos"
    )
    
    class Config:
        """Configuracion del modelo Pydantic"""
        from_attributes = True
        json_schema_extra = {
            "example": {
                "str_res_codigo": "000",
                "str_res_mensaje": "Validacion completa procesada exitosamente",
                "str_res_estado_transaccion": "OK",
                "str_res_original_id_servicio": "REQ_VALIDACION_COMPLETA_OP1",
                "str_res_id_transaccion": "TXN20241203001",
                "str_res_nemonico_canal": "CANVEN",
                "str_res_id_sistema": "149",
                "dic_metricas_firmas": {
                    "detecciones": [
                        {
                            "str_firma_id": "FIRMA_001",
                            "flt_x1": 100.5,
                            "flt_y1": 200.3,
                            "flt_x2": 300.8,
                            "flt_y2": 350.1,
                            "flt_confianza": 0.85,
                            "int_pagina": 1
                        }
                    ],
                    "firmas_agrupadas": {
                        "total_grupos": 2,
                        "total_detecciones": 2,
                        "ratio_repeticion": 1.0,
                        "grupos": [
                            {
                                "str_firma_id": "FIRMA_001",
                                "int_apariciones": 1,
                                "int_pagina": 1
                            }
                        ]
                    },
                    "metadatos": {
                        "umbral_confianza_usado": 0.60,
                        "dispositivo": "GPU"
                    }
                },
                "dic_metricas_ocr": {
                    "str_resultado": "EXITOSO",
                    "flt_score_total_promedio_ocr": 0.87,
                    "bln_documento_valido": True,
                    "flt_tiempo_procesamiento_ocr": 2.3,
                    "int_total_frases_buscadas": 3,
                    "int_frases_encontradas": 3,
                    "str_texto_completo": "Texto completo extraido del documento...",
                    "dic_titulo": {
                        "str_titulo_buscado": "Contrato de Prestamo",
                        "bln_encontrado": True,
                        "str_texto_encontrado": "contrato de prestamo",
                        "flt_similitud": 0.92,
                        "int_pagina": 1,
                        "str_tipo_coincidencia": "ALTA"
                    },
                    "lst_frases_clave": [
                        {
                            "str_frase_buscada": "autorizo el tratamiento de datos",
                            "bln_encontrada": True,
                            "str_texto_encontrado": "autorizo el tratamiento de datos",
                            "flt_similitud": 1.0,
                            "int_pagina": 1,
                            "str_tipo_coincidencia": "EXACTA",
                            "str_contexto": "...autorizo el tratamiento de datos personales..."
                        }
                    ],
                    "dic_datos_socio": {
                        "str_cedula_esperada": "1234567890",
                        "str_nombre_esperado": "María Rodríguez López",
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
                },
                "dic_metricas_combinadas": {
                    "flt_tiempo_total_paralelo_segundos": 2.5,
                    "flt_tiempo_deteccion_firmas_segundos": 1.8,
                    "flt_tiempo_validacion_ocr_segundos": 2.3,
                    "int_total_paginas_procesadas": 3,
                    "bln_deteccion_firmas_exitoso": True,
                    "bln_validacion_ocr_exitoso": True
                }
            }
        }
