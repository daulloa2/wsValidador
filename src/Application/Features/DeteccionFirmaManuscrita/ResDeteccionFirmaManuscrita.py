from typing import Dict, Any, Optional
from pydantic import Field
from src.Application.Common.MediaTr.Interfaces import IResponse
from src.Application.Common.ISO20022 import ResComun


class ResDeteccionFirmaManuscrita(ResComun, IResponse):
    """
    Respuesta para la deteccion de firmas manuscritas.

    Hereda de ResComun e implementa IResponse.
    """

    dic_metricas_deteccion: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Metricas detalladas: detecciones por pagina, firmas agrupadas, metadatos del analisis",
    )

    dic_mensajes_validacion: Optional[Dict[str, Any]] = Field(
        default=None,
        description="Mensajes contextuales de validacion generados por GeneradorMensajesService: tipo alerta, titulo, mensaje detallado, recomendaciones, accion recomendada",
    )

    class Config:
        """
        Configuracion del modelo Pydantic.
        """

        from_attributes = True
        json_schema_extra = {
            "example": {
                "str_res_codigo": "000",
                "str_res_mensaje": "Deteccion completada exitosamente",
                "str_res_estado_transaccion": "OK",
                "str_res_original_id_servicio": "DETECTAR_FIRMAS_MANUSCRITAS",
                "dic_metricas_deteccion": {
                    "detecciones": [
                        {
                            "str_firma_id": "firma_cacb3f52",
                            "flt_x1": 1038.6981201171875,
                            "flt_y1": 2628.15771484375,
                            "flt_x2": 1410.896240234375,
                            "flt_y2": 2884.463623046875,
                            "flt_confianza": 0.8372654318809509,
                            "int_pagina": 1,
                        }
                    ],
                    "imagenes_por_pagina": [
                        {
                            "int_pagina": 1,
                            "str_imagen_base64": "[img_en_wsLogs: 134672 bytes]",
                        }
                    ],
                    "firmas_agrupadas": {
                        "total_grupos": 1,
                        "total_detecciones": 1,
                        "ratio_repeticion": 1.0,
                        "grupos": [
                            {
                                "str_firma_id": "firma_cacb3f52",
                                "int_apariciones": 1,
                                "int_pagina": 0,
                            }
                        ],
                    },
                    "str_resultado": "EXITOSO",
                    "bln_tiene_firmas_manuscritas": True,
                    "flt_confianza_promedio_firmas_manuscritas": 0.8372654318809509,
                    "int_total_firmas_manuscritas": 1,
                    "int_firmas_manuscritas_distintas": 1,
                    "flt_tiempo_procesamiento": 0.251816,
                },
                "dic_mensajes_validacion": {
                    "str_tipo_alerta": "success",
                    "str_titulo_principal": "Documento verificado correctamente",
                    "lst_validaciones": [
                        {
                            "str_validacion": "Firmas manuscritas",
                            "str_resultado": "Se detectaron 1 firma con 83% de confianza",
                            "bln_aprobado": True,
                        }
                    ],
                    "bln_puede_continuar": True,
                    "str_accion_recomendada": "continuar",
                    "bln_firmas_aprobadas": True,
                },
            }
        }
