"""
Mappers
"""
from typing import Optional
from pydantic import BaseModel, Field


class VariablesOCRInternas(BaseModel):
    """Estructura plana interna usada por los handlers"""
    
    # Documento
    str_tipo_documento: str
    str_documento_base64: str
    flt_max_tamano_mb: float
    str_paginas: str = "-1"
    str_max_num_paginas: Optional[str] = None
    str_nombre_archivo: Optional[str] = None
    
    # Umbrales de validación
    flt_umbral_validacion_promedio: float
    flt_umbral_confianza_ocr: float
    flt_umbral_titulo: float
    flt_umbral_frases: float
    
    # Contenido esperado
    str_titulo_esperado: str
    lst_frases_clave: list
    str_paginas_titulo: str = "-1"
    
    # Datos del socio
    str_cedula_socio: Optional[str] = None
    str_nombre_socio: Optional[str] = None
    flt_umbral_datos_socio: float = 0.80
    int_pagina_busqueda_socio: int = 1
    flt_porcentaje_superior_socio: float = 0.35
    
    def get_max_num_paginas_as_int(self) -> Optional[int]:
        """Convierte str_max_num_paginas a entero. Retorna None si no está configurado."""
        if self.str_max_num_paginas is None or self.str_max_num_paginas.strip() == "":
            return None
        try:
            return int(self.str_max_num_paginas)
        except (ValueError, TypeError):
            return None


class VariablesValidacionCompletaOp1Internas(VariablesOCRInternas):
    """Estructura plana interna para validación completa (añade firmas)."""
    
    flt_umbral_confianza_firmas: float


# ========== MAPPERS ==========

def mapear_diccionario_a_variables_ocr(dic_variables_validacion: dict) -> dict:
    """
    Convierte estructura jerárquica nueva a diccionario plano para OCR.
    
    Entrada (jerárquica):
        {
            "dic_documento": {...},
            "dic_config_ocr": {
                "dic_info_contenido": {...},
                "dic_info_socio": {...},
                ...
            }
        }
    
    Salida (plana):
        {
            "str_tipo_documento": "PDF",
            "str_documento_base64": "...",
            "flt_umbral_titulo": 0.85,
            ...
        }
    """
    doc = dic_variables_validacion.get("dic_documento", {})
    config_ocr = dic_variables_validacion.get("dic_config_ocr", {})
    info_contenido = config_ocr.get("dic_info_contenido", {})
    info_socio = config_ocr.get("dic_info_socio", {})
    
    return {
        # Datos del documento
        "str_tipo_documento": doc.get("str_tipo_documento"),
        "str_documento_base64": doc.get("str_documento_base64"),
        "flt_max_tamano_mb": doc.get("flt_max_tamano_mb"),
        "str_paginas": doc.get("str_paginas", "-1"),
        "str_max_num_paginas": doc.get("str_max_num_paginas"),
        "str_nombre_archivo": doc.get("str_nombre_archivo"),
        "flt_umbral_validacion_promedio": doc.get("flt_umbral_validacion_promedio"),
        
        # Información de contenido
        "str_titulo_esperado": info_contenido.get("str_titulo_esperado"),
        "lst_frases_clave": info_contenido.get("lst_frases_clave", []),
        "flt_umbral_frases": info_contenido.get("flt_umbral_frases"),
        "flt_umbral_confianza_ocr": info_contenido.get("flt_umbral_confianza_ocr"),
        "flt_umbral_titulo": info_contenido.get("flt_umbral_titulo"),
        "str_paginas_titulo": info_contenido.get("str_paginas_titulo", "-1"),
        
        # Información del socio
        "str_cedula_socio": info_socio.get("str_cedula_socio"),
        "str_nombre_socio": info_socio.get("str_nombre_socio"),
        "flt_umbral_datos_socio": config_ocr.get("flt_umbral_datos_socio", 0.80),
        "int_pagina_busqueda_socio": config_ocr.get("int_pagina_busqueda_socio", 1),
        "flt_porcentaje_superior_socio": config_ocr.get("flt_porcentaje_superior_socio", 0.35),
    }


def mapear_diccionario_a_variables_completa_op1(dic_variables_validacion: dict) -> dict:
    """
    Convierte estructura jerárquica nueva a diccionario plano para validación completa.
    
    Entrada (jerárquica):
        {
            "dic_documento": {...},
            "dic_config_firmas": {...},
            "dic_config_ocr": {
                "dic_info_contenido": {...},
                "dic_info_socio": {...},
                ...
            }
        }
    
    Salida (plana):
        {
            "str_tipo_documento": "PDF",
            "flt_umbral_confianza_firmas": 0.60,
            ...
        }
    """
    # Primero obtener variables OCR base
    variables = mapear_diccionario_a_variables_ocr(dic_variables_validacion)
    
    # Agregar configuración de firmas
    config_firmas = dic_variables_validacion.get("dic_config_firmas", {})
    variables["flt_umbral_confianza_firmas"] = config_firmas.get("flt_umbral_confianza_firmas")
    
    return variables


def crear_objeto_variables_ocr(dic_variables_validacion: dict) -> VariablesOCRInternas:
    """Crea objeto VariablesOCRInternas desde diccionario jerárquico."""
    variables_planas = mapear_diccionario_a_variables_ocr(dic_variables_validacion)
    return VariablesOCRInternas(**variables_planas)


def crear_objeto_variables_completa_op1(dic_variables_validacion: dict) -> VariablesValidacionCompletaOp1Internas:
    """Crea objeto VariablesValidacionCompletaOp1Internas desde diccionario jerárquico."""
    variables_planas = mapear_diccionario_a_variables_completa_op1(dic_variables_validacion)
    return VariablesValidacionCompletaOp1Internas(**variables_planas)
