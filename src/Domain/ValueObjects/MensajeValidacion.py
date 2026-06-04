"""
Value Object para mensajes de validación contextuales.

lst_validaciones contiene una lista de validaciones individuales,
cada una con str_validacion (etiqueta), str_resultado (descripción)
y bln_aprobado (si la validación fue exitosa), pensado para
renderizar viñetas en el frontend.
"""
from dataclasses import dataclass, field
from typing import List, Optional
from .TipoAlerta import TipoAlerta
from .AccionRecomendada import AccionRecomendada


@dataclass(frozen=True)
class MensajeValidacion:
    """
    Value Object inmutable que encapsula toda la información
    de mensajes de validación para el usuario final.

    lst_validaciones: lista de dicts con
        - str_validacion: etiqueta corta (ej: "Firmas manuscritas")
        - str_resultado:  descripción amigable del resultado
        - bln_aprobado:   True/False para icono check/X en el frontend
    """
    str_tipo_alerta: TipoAlerta
    str_titulo_principal: str
    lst_validaciones: List[dict]
    bln_puede_continuar: bool
    str_accion_recomendada: AccionRecomendada

    # Banderas de aprobación
    bln_firmas_aprobadas: Optional[bool] = None

    # Contexto global
    int_total_paginas: Optional[int] = None
    flt_score_validacion_combinada: Optional[float] = None

    def to_dict(self) -> dict:
        """Convierte el value object a diccionario para serialización JSON."""
        result = {
            "str_tipo_alerta": self.str_tipo_alerta.value,
            "str_titulo_principal": self.str_titulo_principal,
            "lst_validaciones": self.lst_validaciones,
            "bln_puede_continuar": self.bln_puede_continuar,
            "str_accion_recomendada": self.str_accion_recomendada.value
        }

        if self.bln_firmas_aprobadas is not None:
            result["bln_firmas_aprobadas"] = self.bln_firmas_aprobadas
        if self.int_total_paginas is not None:
            result["int_total_paginas"] = self.int_total_paginas
        if self.flt_score_validacion_combinada is not None:
            result["flt_score_validacion_combinada"] = round(self.flt_score_validacion_combinada, 2)

        return result
