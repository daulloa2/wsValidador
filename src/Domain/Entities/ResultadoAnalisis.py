from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from uuid import uuid4
from src.Domain.Entities.DeteccionFirma import DeteccionFirma
from src.Domain.Exceptions import ErrorAnalisisDocumento, ErrorValidacion
from src.Domain.Constants import ConstantesValidacion, ConstantesDocumento, ConstantesModelo, MensajesValidacion

@dataclass
class ResultadoAnalisis:
    """Representa el resultado completo del analisis de un documento.

    Gestiona las detecciones de firmas, metricas de rendimiento y estadisticas del procesamiento realizado por los modelos de IA.
    """

    str_id: str = field(default_factory=lambda: str(uuid4()))
    str_id_documento: str = ""
    str_nombre_archivo: str = ""
    str_modelo_usado: str = ""
    str_version_modelo: str = ConstantesModelo.STR_VERSION_MODELO_PREDETERMINADA
    flt_umbral_confianza: float = ConstantesValidacion.FLT_CONFIANZA_PREDETERMINADA
    dtt_inicio_analisis: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    dtt_fin_analisis: Optional[datetime] = None
    flt_tiempo_procesamiento_segundos: float = ConstantesValidacion.FLT_CONFIANZA_MINIMA
    lst_detecciones: List[DeteccionFirma] = field(default_factory=list)
    int_total_detecciones: int = 0
    int_detecciones_validas: int = 0
    int_falsos_positivos: int = 0
    int_total_firmas_distintas: int = 0
    dic_firmas_agrupadas: Dict[str, Any] = field(default_factory=dict)
    flt_confianza_promedio: float = ConstantesValidacion.FLT_CONFIANZA_MINIMA
    flt_confianza_maxima: float = ConstantesValidacion.FLT_CONFIANZA_MINIMA
    flt_confianza_minima: float = ConstantesValidacion.FLT_CONFIANZA_MINIMA
    int_ancho_imagen: int = ConstantesValidacion.INT_DIMENSION_CERO
    int_alto_imagen: int = ConstantesValidacion.INT_DIMENSION_CERO
    int_total_paginas: int = ConstantesDocumento.INT_PAGINA_PREDETERMINADA
    int_pagina_analizada: int = ConstantesDocumento.INT_PAGINA_PREDETERMINADA
    bln_analisis_exitoso: bool = False
    str_mensaje_error: str = ""
    str_ruta_imagen_resultado: str = ""
    dic_metadatos: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Realiza calculos y validaciones iniciales."""
        self._validar_resultado()
        if self.lst_detecciones:
            self._calcular_metricas()

    def _validar_resultado(self) -> None:
        """Valida la consistencia y reglas de negocio del resultado.

        Raises:
            ErrorAnalisisDocumento: Si el ID del documento es vacio.
            ErrorValidacion: Si los parametros de confianza o dimensiones son invalidos.
        """
        if not self.str_id_documento or not self.str_id_documento.strip():
            raise ErrorAnalisisDocumento("El ID del documento no puede estar vacio")

        if not (ConstantesValidacion.FLT_CONFIANZA_MINIMA <= self.flt_umbral_confianza <= ConstantesValidacion.FLT_CONFIANZA_MAXIMA):
            raise ErrorValidacion(MensajesValidacion.MSG_UMBRAL_INVALIDO)

        if self.int_ancho_imagen < ConstantesValidacion.INT_DIMENSION_CERO or self.int_alto_imagen < ConstantesValidacion.INT_DIMENSION_CERO:
            raise ErrorValidacion(MensajesValidacion.MSG_DIMENSIONES_INVALIDAS)

        if self.int_total_paginas < ConstantesDocumento.INT_PAGINA_MINIMA:
            raise ErrorValidacion(f"El total de paginas debe ser al menos {ConstantesDocumento.INT_PAGINA_MINIMA}")

        if not (ConstantesDocumento.INT_PAGINA_MINIMA <= self.int_pagina_analizada <= self.int_total_paginas):
            raise ErrorValidacion("La pagina analizada debe estar en el rango valido")

        self.str_id_documento = self.str_id_documento.strip()
        self.str_nombre_archivo = self.str_nombre_archivo.strip() if self.str_nombre_archivo else ""

    def add_deteccion(self, deteccion: DeteccionFirma) -> None:
        """Agrega una nueva deteccion al resultado.

        Args:
            deteccion (DeteccionFirma): Deteccion de firma a agregar al resultado.

        Raises:
            ErrorValidacion: Si la deteccion es None.
            ErrorAnalisisDocumento: Si la deteccion no corresponde a este documento.
        """
        if not deteccion:
            raise ErrorValidacion("La deteccion no puede ser None")

        if deteccion.str_id_documento != self.str_id_documento:
            raise ErrorAnalisisDocumento(
                f"La deteccion no corresponde a este documento: "
                f"esperado {self.str_id_documento}, recibido {deteccion.str_id_documento}"
            )

        self.lst_detecciones.append(deteccion)
        self._calcular_metricas()

    def add_detecciones_lote(self, lst_detecciones: List[DeteccionFirma]) -> None:
        """Agrega multiples detecciones de una vez.

        Args:
            lst_detecciones (List[DeteccionFirma]): Lista de detecciones a agregar.

        Raises:
            ErrorValidacion: Si alguna deteccion es None.
            ErrorAnalisisDocumento: Si alguna deteccion no corresponde a este documento.
        """
        if not lst_detecciones:
            return

        for deteccion in lst_detecciones:
            if not deteccion:
                raise ErrorValidacion("No se permiten detecciones None en la lista")

            if deteccion.str_id_documento != self.str_id_documento:
                raise ErrorAnalisisDocumento(
                    f"Deteccion {deteccion.str_id} no corresponde a este documento"
                )

        self.lst_detecciones.extend(lst_detecciones)
        self._calcular_metricas()

    def add_finalizar_analisis(self, bln_exitoso: bool = True, str_error: str = "") -> None:
        """Finaliza el analisis y calcula metricas finales.

        Args:
            bln_exitoso (bool): Indica si el analisis fue exitoso.
            str_error (str, opcional): Mensaje de error si el analisis fallo.
        """
        self.dtt_fin_analisis = datetime.now(timezone.utc)
        self.bln_analisis_exitoso = bln_exitoso
        self.str_mensaje_error = str_error.strip() if str_error else ""

        if self.dtt_inicio_analisis:
            self.flt_tiempo_procesamiento_segundos = (
                self.dtt_fin_analisis - self.dtt_inicio_analisis
            ).total_seconds()

        self._calcular_metricas()

    def _calcular_metricas(self) -> None:
        """Calcula todas las metricas derivadas de las detecciones.

        Establece los valores de total de detecciones, detecciones validas, falsos positivos y estadisticas de confianza.
        """
        if not self.lst_detecciones:
            self.int_total_detecciones = 0
            self.int_detecciones_validas = 0
            self.int_falsos_positivos = 0
            self.flt_confianza_promedio = ConstantesValidacion.FLT_CONFIANZA_MINIMA
            self.flt_confianza_maxima = ConstantesValidacion.FLT_CONFIANZA_MINIMA
            self.flt_confianza_minima = ConstantesValidacion.FLT_CONFIANZA_MINIMA
            return

        self.int_total_detecciones = len(self.lst_detecciones)
        self.int_detecciones_validas = sum(
            1 for deteccion in self.lst_detecciones if deteccion.get_es_deteccion_valida()
        )
        self.int_falsos_positivos = self.int_total_detecciones - self.int_detecciones_validas

        # Calcular métricas solo de detecciones VÁLIDAS (no falsos positivos)
        lst_detecciones_validas = [d for d in self.lst_detecciones if d.get_es_deteccion_valida()]
        
        if lst_detecciones_validas:
            lst_confianzas = [d.flt_confianza for d in lst_detecciones_validas]
            self.flt_confianza_promedio = sum(lst_confianzas) / len(lst_confianzas)
            self.flt_confianza_maxima = max(lst_confianzas)
            self.flt_confianza_minima = min(lst_confianzas)
        else:
            # Sin detecciones válidas
            self.flt_confianza_promedio = ConstantesValidacion.FLT_CONFIANZA_MINIMA
            self.flt_confianza_maxima = ConstantesValidacion.FLT_CONFIANZA_MINIMA
            self.flt_confianza_minima = ConstantesValidacion.FLT_CONFIANZA_MINIMA

    def add_firmas_agrupadas(self, dic_firmas_distintas: Dict[str, Dict[str, Any]]) -> None:
        """Agrega la informacion de firmas agrupadas al resultado del analisis.

        Args:
            dic_firmas_distintas (Dict[str, Dict[str, Any]]): Diccionario con firmas agrupadas por similitud.
        """
        self.dic_firmas_agrupadas = dic_firmas_distintas
        self.int_total_firmas_distintas = len(dic_firmas_distintas)

    def get_resumen_firmas_distintas(self) -> Dict[str, Any]:
        """Obtiene un resumen de las firmas distintas detectadas en el analisis.

        Returns:
            Dict[str, Any]: Estadisticas de firmas distintas detectadas.
        """
        if not self.dic_firmas_agrupadas:
            return {
                "int_total_firmas_distintas": 0,
                "lst_firmas": []
            }

        lst_resumen_firmas = []
        for firma_id, firma_data in self.dic_firmas_agrupadas.items():
            deteccion_rep = firma_data["deteccion"]
            lst_det = firma_data.get("lst_detecciones", [])
            lst_resumen_firmas.append({
                "str_firma_id": firma_id,
                "int_apariciones": firma_data.get("apariciones", 1),
                "int_pagina": firma_data.get("pagina", 0),
                "flt_confianza_promedio": (
                    sum(d.flt_confianza for d in lst_det) / len(lst_det)
                    if lst_det else 0.0
                ),
                # Coordenadas del bbox representativo (ya no en sub-diccionario)
                "flt_x1": deteccion_rep.flt_x1,
                "flt_y1": deteccion_rep.flt_y1,
                "flt_x2": deteccion_rep.flt_x2,
                "flt_y2": deteccion_rep.flt_y2
            })

        return {
            "int_total_firmas_distintas": self.int_total_firmas_distintas,
            "int_total_detecciones": self.int_total_detecciones,
            "flt_ratio_repeticion": self.int_total_detecciones / self.int_total_firmas_distintas if self.int_total_firmas_distintas > 0 else 0,
            "lst_firmas": lst_resumen_firmas
        }

    def get_detecciones_por_confianza(self, flt_umbral_minimo: float = ConstantesValidacion.FLT_CONFIANZA_PREDETERMINADA) -> List[DeteccionFirma]:
        """Obtiene las detecciones que superan un umbral minimo de confianza y son validas.

        Args:
            flt_umbral_minimo (float, opcional): Confianza minima requerida.

        Returns:
            List[DeteccionFirma]: Lista de detecciones que cumplen el umbral especificado.

        Raises:
            ErrorValidacion: Si el umbral es invalido.
        """
        if not (ConstantesValidacion.FLT_CONFIANZA_MINIMA <= flt_umbral_minimo <= ConstantesValidacion.FLT_CONFIANZA_MAXIMA):
            raise ErrorValidacion(MensajesValidacion.MSG_UMBRAL_INVALIDO)

        return [
            deteccion for deteccion in self.lst_detecciones 
            if deteccion.flt_confianza >= flt_umbral_minimo and deteccion.get_es_deteccion_valida()
        ]

    def get_tasa_precision(self) -> float:
        """Calcula la tasa de precision del analisis (detecciones validas sobre el total).

        Returns:
            float: Valor entre 0.0 y 1.0 representando la precision del analisis.
        """
        if self.int_total_detecciones == 0:
            return ConstantesValidacion.FLT_CONFIANZA_MINIMA
        return self.int_detecciones_validas / self.int_total_detecciones

    def __str__(self) -> str:
        """Devuelve una representacion concisa del resultado del analisis.

        Returns:
            str: Representacion concisa del resultado.
        """
        return (
            f"ResultadoAnalisis({self.str_nombre_archivo}, "
            f"{self.int_detecciones_validas}/{self.int_total_detecciones} firmas)"
        )

    def __repr__(self) -> str:
        """Devuelve una representacion detallada del resultado para depuracion.

        Returns:
            str: Representacion detallada del resultado.
        """
        return (
            f"ResultadoAnalisis(id={self.str_id}, "
            f"doc_id={self.str_id_documento}, "
            f"detecciones={self.int_total_detecciones}, "
            f"validas={self.int_detecciones_validas}, "
            f"tiempo={self.flt_tiempo_procesamiento_segundos:.2f}s)"
        )
