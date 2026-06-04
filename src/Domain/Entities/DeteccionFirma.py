from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Tuple, Dict, Any
from uuid import uuid4
from src.Domain.Exceptions import ErrorDeteccionFirma, ErrorValidacion
from src.Domain.Constants import ConstantesValidacion, ConstantesModelo, MensajesValidacion


@dataclass
class DeteccionFirma:
    """
    Representa una firma detectada en un documento.

    Encapsula informacion sobre coordenadas, confianza y estado de validacion.
    """

    str_id: str = field(default_factory=lambda: str(uuid4()))
    str_id_documento: str = ""
    str_firma_id: Optional[str] = None  # ID de grupo para firmas similares (asignado en agrupación)
    flt_x1: float = 0.0
    flt_y1: float = 0.0
    flt_x2: float = 0.0
    flt_y2: float = 0.0
    flt_confianza: float = 0.0
    int_clase_detectada: int = ConstantesModelo.INT_CLASE_FIRMA_PREDETERMINADA
    str_nombre_clase: str = ConstantesModelo.STR_NOMBRE_CLASE_PREDETERMINADO
    int_pagina: int = 1
    flt_ancho_bbox: float = 0.0
    flt_alto_bbox: float = 0.0
    flt_area_bbox: float = 0.0
    flt_aspecto_ratio: float = 0.0
    dtt_detectada: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    str_modelo_usado: str = ""
    str_version_modelo: str = ""
    bln_validada_manualmente: bool = False
    bln_es_falso_positivo: bool = False
    str_notas_validacion: str = ""

    def __post_init__(self) -> None:
        """
        Realiza calculos y validaciones despues de la inicializacion.
        """
        self._calcular_caracteristicas()
        self._validar_deteccion()

    def _calcular_caracteristicas(self) -> None:
        """
        Calcula caracteristicas derivadas de la deteccion.
        """
        self.flt_ancho_bbox = abs(self.flt_x2 - self.flt_x1)
        self.flt_alto_bbox = abs(self.flt_y2 - self.flt_y1)
        self.flt_area_bbox = self.flt_ancho_bbox * self.flt_alto_bbox

        if self.flt_alto_bbox > 0:
            self.flt_aspecto_ratio = self.flt_ancho_bbox / self.flt_alto_bbox
        else:
            self.flt_aspecto_ratio = 0.0

    def _validar_deteccion(self) -> None:
        """
        Valida la consistencia y reglas de negocio de la deteccion.
        """
        if not self.str_id_documento or not self.str_id_documento.strip():
            raise ErrorDeteccionFirma("El ID del documento no puede estar vacio")

        if not (ConstantesValidacion.FLT_CONFIANZA_MINIMA <= self.flt_confianza <= ConstantesValidacion.FLT_CONFIANZA_MAXIMA):
            raise ErrorValidacion(MensajesValidacion.MSG_UMBRAL_INVALIDO)

        if self.flt_x1 > self.flt_x2 or self.flt_y1 > self.flt_y2:
            raise ErrorValidacion(MensajesValidacion.MSG_COORDENADAS_INVALIDAS)

        if self.flt_area_bbox <= 0:
            raise ErrorValidacion(MensajesValidacion.MSG_AREA_INVALIDA)

        if self.int_clase_detectada < 0:
            raise ErrorValidacion("La clase detectada no puede ser negativa")

    def add_marcar_falso_positivo(self, str_razon: str = "") -> None:
        """
        Marca la deteccion como falso positivo.

        Args:
            str_razon (str, opcional): Razon por la cual se considera falso positivo.
        """
        self.bln_es_falso_positivo = True
        self.bln_validada_manualmente = True
        str_razon_limpia = str_razon.strip() if str_razon else "No especificada"
        self.str_notas_validacion = f"Falso positivo: {str_razon_limpia}"

    def get_coordenadas_centro(self) -> Tuple[float, float]:
        """
        Obtiene las coordenadas del centro de la deteccion.

        Returns:
            Tuple[float, float]: Coordenadas (x, y) del centro del bounding box.
        """
        flt_centro_x = (self.flt_x1 + self.flt_x2) / 2
        flt_centro_y = (self.flt_y1 + self.flt_y2) / 2
        return (flt_centro_x, flt_centro_y)
    
    def get_perimetro(self) -> float:
        """
        Calcula el perímetro del bounding box.
        
        Returns:
            float: Perímetro en píxeles (2 * (ancho + alto))
        """
        return 2 * (self.flt_ancho_bbox + self.flt_alto_bbox)

    def get_es_deteccion_valida(self) -> bool:
        """
        Verifica si la deteccion es valida (no es falso positivo).

        Returns:
            bool: True si la deteccion no es un falso positivo.
        """
        return not self.bln_es_falso_positivo

    def get_informacion_deteccion(self) -> Dict[str, Any]:
        """
        Obtiene informacion completa de la deteccion en formato diccionario.

        Returns:
            Dict[str, Any]: Informacion estructurada de la deteccion.
        """
        return {
            "str_id": self.str_id,
            "str_id_documento": self.str_id_documento,
            "int_pagina": self.int_pagina,
            "dic_coordenadas": {
                "flt_x1": self.flt_x1,
                "flt_y1": self.flt_y1,
                "flt_x2": self.flt_x2,
                "flt_y2": self.flt_y2,
                "dic_centro": {
                    "flt_x": self.get_coordenadas_centro()[0],
                    "flt_y": self.get_coordenadas_centro()[1]
                }
            },
            "dic_metricas": {
                "flt_confianza": self.flt_confianza,
                "flt_ancho": self.flt_ancho_bbox,
                "flt_alto": self.flt_alto_bbox,
                "flt_area": self.flt_area_bbox,
                "flt_aspecto_ratio": self.flt_aspecto_ratio
            },
            "dic_validacion": {
                "bln_validada_manualmente": self.bln_validada_manualmente,
                "bln_es_falso_positivo": self.bln_es_falso_positivo,
                "str_notas": self.str_notas_validacion
            },
            "dic_modelo": {
                "str_nombre": self.str_modelo_usado,
                "str_version": self.str_version_modelo,
                "int_clase_detectada": self.int_clase_detectada,
                "str_nombre_clase": self.str_nombre_clase
            },
            "str_dtt_detectada": self.dtt_detectada.isoformat()
        }

    def __str__(self) -> str:
        """
        Devuelve una representacion string concisa de la deteccion.
        """
        return f"DeteccionFirma(conf={self.flt_confianza:.3f}, area={self.flt_area_bbox:.1f})"

    def __repr__(self) -> str:
        """
        Devuelve una representacion detallada de la deteccion para debugging.
        """
        return (
            f"DeteccionFirma(id={self.str_id}, "
            f"doc_id={self.str_id_documento}, "
            f"confianza={self.flt_confianza:.3f}, "
            f"bbox=({self.flt_x1:.1f},{self.flt_y1:.1f},{self.flt_x2:.1f},{self.flt_y2:.1f}))"
        )
