from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
from enum import Enum


class EstadoOCR(str, Enum):
    """Estados posibles del procesamiento OCR"""
    PENDIENTE = "PENDIENTE"
    EN_PROCESO = "EN_PROCESO"
    EXITOSO = "EXITOSO"
    ERROR = "ERROR"
    PARCIAL = "PARCIAL"


class CalidadOCR(str, Enum):
    """Niveles de calidad del OCR"""
    ALTA = "ALTA"
    MEDIA = "MEDIA"
    BAJA = "BAJA"
    NO_EVALUADA = "NO_EVALUADA"


class EstadoValidacion(str, Enum):
    """Estados posibles de la validación documental"""
    VALIDO = "VALIDO"
    INVALIDO = "INVALIDO"
    PARCIAL = "PARCIAL"
    ERROR = "ERROR"


class TipoCoincidencia(str, Enum):
    """Tipo de coincidencia encontrada"""
    EXACTA = "EXACTA"  # 100% match
    ALTA = "ALTA"  # >= 90%
    MEDIA = "MEDIA"  # >= 75%
    BAJA = "BAJA"  # >= 60%
    NO_ENCONTRADA = "NO_ENCONTRADA"  # < 60%


@dataclass
class DeteccionTexto:
    """
    Representa una deteccion individual de texto por OCR.
    """
    str_texto: str
    flt_confianza: float
    lst_bbox: List[float] = field(default_factory=list)
    int_pagina: int = 1
    dic_metadatos: Dict[str, Any] = field(default_factory=dict)
    
    def __post_init__(self):
        """Validaciones post-inicializacion"""
        if not 0.0 <= self.flt_confianza <= 1.0:
            raise ValueError(f"Confianza debe estar entre 0.0 y 1.0, recibido: {self.flt_confianza}")
        
        if self.int_pagina < 1:
            raise ValueError(f"Numero de pagina debe ser >= 1, recibido: {self.int_pagina}")
    
    def add_es_confiable(self, flt_umbral: float = 0.4) -> bool:
        """Verifica si la deteccion supera el umbral de confianza"""
        return self.flt_confianza >= flt_umbral


@dataclass
class CoincidenciaTitulo:
    """Resultado de búsqueda del título del documento"""
    str_titulo_buscado: str
    bln_encontrado: bool
    str_texto_encontrado: Optional[str] = None
    flt_similitud: float = 0.0
    int_pagina: Optional[int] = None
    int_posicion_inicio: Optional[int] = None
    int_posicion_fin: Optional[int] = None
    str_tipo_coincidencia: str = TipoCoincidencia.NO_ENCONTRADA.value
    str_metodo_busqueda: str = "fuzzy"


@dataclass
class CoincidenciaFraseClave:
    """Resultado de búsqueda de una frase clave"""
    str_frase_buscada: str
    bln_encontrada: bool
    str_texto_encontrado: Optional[str] = None
    flt_similitud: float = 0.0
    int_pagina: Optional[int] = None
    int_posicion_inicio: Optional[int] = None
    int_posicion_fin: Optional[int] = None
    str_tipo_coincidencia: str = TipoCoincidencia.NO_ENCONTRADA.value
    str_contexto: Optional[str] = None


@dataclass
class MetricasValidacion:
    """Métricas de la validación documental"""
    flt_score_total: float
    flt_score_titulo: float
    flt_score_frases: float
    int_total_frases_buscadas: int
    int_frases_encontradas: int
    flt_porcentaje_frases_encontradas: float
    flt_similitud_promedio_frases: float
    flt_peso_titulo: float = 0.4
    flt_peso_frases: float = 0.6
    
    def calcular_score_total(self) -> float:
        """Calcula el score ponderado total"""
        return (self.flt_score_titulo * self.flt_peso_titulo + 
                self.flt_score_frases * self.flt_peso_frases)


@dataclass
class ConfiguracionValidacion:
    """Configuración de umbrales y parámetros de validación"""
    flt_umbral_titulo: float = 0.85
    flt_umbral_frases: float = 0.80
    flt_umbral_global: float = 0.75
    int_min_frases_requeridas: int = 3
    flt_peso_titulo: float = 0.4
    flt_peso_frases: float = 0.6
    str_paginas_titulo: str = "-1"
    int_max_contexto_chars: int = 100


@dataclass
class ResultadoOCR:
    """
    Entidad que representa el resultado completo de un procesamiento OCR.
    """
    str_id_documento: str
    str_nombre_archivo: Optional[str] = None
    str_estado: EstadoOCR = EstadoOCR.PENDIENTE
    
    str_texto_completo: str = ""
    lst_texto_por_pagina: List[str] = field(default_factory=list)
    lst_detecciones: List[DeteccionTexto] = field(default_factory=list)
    
    int_total_paginas: int = 0
    int_total_caracteres: int = 0
    int_total_detecciones: int = 0
    
    flt_confianza_promedio: float = 0.0
    flt_umbral_confianza_usado: float = 0.4
    
    bln_procesamiento_exitoso: bool = False
    str_mensaje_resultado: str = ""
    
    obj_calidad_ocr: CalidadOCR = CalidadOCR.NO_EVALUADA
    
    dtt_inicio_procesamiento: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    dtt_fin_procesamiento: Optional[datetime] = None
    flt_tiempo_procesamiento_segundos: float = 0.0
    
    dic_metadatos: Dict[str, Any] = field(default_factory=dict)
    dic_configuracion_usada: Dict[str, Any] = field(default_factory=dict)
    
    str_idioma_detectado: Optional[str] = None
    str_error: Optional[str] = None
    
    # Tracking de modo de extracción (TEXTO_NATIVO, OCR_TESSERACT, MIXTO, OCR_IMAGEN)
    str_modo_extraccion: str = "NO_EVALUADO"
    int_paginas_texto_nativo: int = 0
    int_paginas_ocr: int = 0
    
    str_estado_validacion: Optional[str] = None
    bln_documento_valido: bool = False
    obj_coincidencia_titulo: Optional[CoincidenciaTitulo] = None
    lst_coincidencias_frases: List[CoincidenciaFraseClave] = field(default_factory=list)
    obj_metricas_validacion: Optional[MetricasValidacion] = None
    obj_configuracion_validacion: Optional[ConfiguracionValidacion] = None
    dic_datos_socio_validacion: Optional[Dict[str, Any]] = None
    
    def __post_init__(self):
        """Validaciones y calculos post-inicializacion"""
        if not self.str_id_documento:
            raise ValueError("str_id_documento es obligatorio")
        
        if self.lst_detecciones and not isinstance(self.lst_detecciones[0], DeteccionTexto):
            self.lst_detecciones = [
                DeteccionTexto(**d) if isinstance(d, dict) else d 
                for d in self.lst_detecciones
            ]
    
    def add_finalizar_procesamiento(
        self,
        bln_exitoso: bool,
        str_mensaje: str = ""
    ) -> None:
        """Marca el procesamiento como finalizado"""
        self.dtt_fin_procesamiento = datetime.now(timezone.utc)
        self.flt_tiempo_procesamiento_segundos = (
            self.dtt_fin_procesamiento - self.dtt_inicio_procesamiento
        ).total_seconds()
        
        self.bln_procesamiento_exitoso = bln_exitoso
        self.str_mensaje_resultado = str_mensaje
        
        if bln_exitoso:
            self.str_estado = EstadoOCR.EXITOSO
        else:
            self.str_estado = EstadoOCR.ERROR
    
    def add_calcular_metricas(self) -> None:
        """Calcula metricas del resultado OCR incluyendo modo de extracción."""
        self.int_total_caracteres = len(self.str_texto_completo)
        self.int_total_detecciones = len(self.lst_detecciones)
        self.int_total_paginas = len(self.lst_texto_por_pagina)
        
        if self.lst_detecciones:
            flt_suma_confianza = sum(d.flt_confianza for d in self.lst_detecciones)
            self.flt_confianza_promedio = flt_suma_confianza / len(self.lst_detecciones)
        elif self.int_total_caracteres > 0:
            # Sin detecciones OCR pero con texto = texto nativo PDF (100% confiable)
            self.flt_confianza_promedio = 1.0
        else:
            self.flt_confianza_promedio = 0.0
        
        # Extraer modo de extracción de dic_metadatos si está disponible
        if self.dic_metadatos:
            self.str_modo_extraccion = self.dic_metadatos.get(
                "str_modo_extraccion", self.str_modo_extraccion
            )
            self.int_paginas_texto_nativo = self.dic_metadatos.get(
                "int_paginas_texto_nativo", self.int_paginas_texto_nativo
            )
            self.int_paginas_ocr = self.dic_metadatos.get(
                "int_paginas_ocr", self.int_paginas_ocr
            )
        
        # Si no viene de PDF (imagen directa), inferir modo
        if self.str_modo_extraccion == "NO_EVALUADO":
            if self.int_total_paginas == 1 and self.lst_detecciones:
                self.str_modo_extraccion = "OCR_IMAGEN"
            elif self.int_total_caracteres > 0 and not self.lst_detecciones:
                self.str_modo_extraccion = "TEXTO_NATIVO"
        
        self.add_evaluar_calidad()
    
    def add_evaluar_calidad(self) -> None:
        """Evalua la calidad del OCR basada en metricas"""
        if self.flt_confianza_promedio >= 0.8:
            self.obj_calidad_ocr = CalidadOCR.ALTA
        elif self.flt_confianza_promedio >= 0.6:
            self.obj_calidad_ocr = CalidadOCR.MEDIA
        elif self.flt_confianza_promedio > 0.0:
            self.obj_calidad_ocr = CalidadOCR.BAJA
        else:
            self.obj_calidad_ocr = CalidadOCR.NO_EVALUADA
    
    def get_frases_encontradas(self) -> List[CoincidenciaFraseClave]:
        """Retorna solo las frases que fueron encontradas"""
        return [f for f in self.lst_coincidencias_frases if f.bln_encontrada]
