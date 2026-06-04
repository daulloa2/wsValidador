from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional, Dict, Any
from uuid import uuid4
from src.Domain.Exceptions import ErrorDocumentoInvalido, ErrorValidacion
from src.Domain.Constants import ConstantesValidacion, ConstantesDocumento, MensajesValidacion


class EstadoDocumentoIA(str, Enum):
    """
    Estados posibles de un documento en analisis IA.
    """

    PENDIENTE = "PENDIENTE"
    EN_PROCESO = "EN_PROCESO"
    COMPLETADO = "COMPLETADO"
    ERROR = "ERROR"


class TipoDocumento(str, Enum):
    """
    Tipos de documento soportados por el sistema.
    """

    PDF = "PDF"
    IMAGEN = "IMAGEN"
    WORD = "WORD"


@dataclass
class DocumentoIA:
    """
    Representa un documento para analisis con inteligencia artificial.

    Gestiona el ciclo de vida del analisis y mantiene el estado y configuracion del procesamiento de documentos.
    """

    str_id: str = field(default_factory=lambda: str(uuid4()))
    str_nombre_archivo: str = ""
    str_ruta_archivo: str = ""
    str_tipo_documento: TipoDocumento = TipoDocumento.PDF
    int_tamanio_bytes: int = 0
    str_hash_archivo: str = ""
    str_estado: EstadoDocumentoIA = EstadoDocumentoIA.PENDIENTE
    flt_progreso_analisis: float = 0.0
    str_mensaje_estado: str = ""
    dtt_creado: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    dtt_actualizado: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    dtt_inicio_analisis: Optional[datetime] = None
    dtt_fin_analisis: Optional[datetime] = None
    bln_detectar_firmas: bool = True
    bln_extraer_texto: bool = False
    bln_detectar_sellos: bool = False
    flt_umbral_confianza: float = ConstantesValidacion.FLT_CONFIANZA_PREDETERMINADA
    int_total_firmas_detectadas: int = 0
    flt_tiempo_procesamiento_segundos: float = ConstantesValidacion.FLT_CONFIANZA_MINIMA
    str_ruta_imagen_resultado: str = ""

    def __post_init__(self) -> None:
        """
        Realiza validaciones y configuraciones iniciales.
        """
        self._validar_documento()

    def _validar_documento(self) -> None:
        """
        Valida la consistencia y reglas de negocio del documento.
        """
        if not self.str_nombre_archivo or not self.str_nombre_archivo.strip():
            raise ErrorDocumentoInvalido("El nombre del archivo no puede estar vacio")

        if not self.str_ruta_archivo or not self.str_ruta_archivo.strip():
            raise ErrorDocumentoInvalido("La ruta del archivo no puede estar vacia")

        if self.int_tamanio_bytes < ConstantesDocumento.INT_TAMANIO_BYTES_MINIMO:
            raise ErrorValidacion(f"El tamano del archivo {MensajesValidacion.MSG_VALOR_NEGATIVO}")

        if not (ConstantesValidacion.FLT_CONFIANZA_MINIMA <= self.flt_umbral_confianza <= ConstantesValidacion.FLT_CONFIANZA_MAXIMA):
            raise ErrorValidacion(MensajesValidacion.MSG_UMBRAL_INVALIDO)

        if not (ConstantesValidacion.FLT_PORCENTAJE_MINIMO <= self.flt_progreso_analisis <= ConstantesValidacion.FLT_PORCENTAJE_MAXIMO):
            raise ErrorValidacion(
                f"El progreso {MensajesValidacion.MSG_FUERA_RANGO.format(min=ConstantesValidacion.FLT_PORCENTAJE_MINIMO, max=ConstantesValidacion.FLT_PORCENTAJE_MAXIMO)}"
            )

        self.str_nombre_archivo = self.str_nombre_archivo.strip()
        self.str_ruta_archivo = self.str_ruta_archivo.strip()

    def add_iniciar_analisis(self) -> None:
        """
        Inicia el analisis del documento.
        """
        if self.str_estado != EstadoDocumentoIA.PENDIENTE:
            raise ErrorDocumentoInvalido(
                f"No se puede iniciar analisis en estado {self.str_estado.value}"
            )

        self.str_estado = EstadoDocumentoIA.EN_PROCESO
        self.dtt_inicio_analisis = datetime.now(timezone.utc)
        self.dtt_actualizado = datetime.now(timezone.utc)
        self.flt_progreso_analisis = 0.0
        self.str_mensaje_estado = "Analisis iniciado"

    def add_completar_analisis(
        self,
        int_firmas_detectadas: int,
        flt_tiempo_procesamiento: float,
        str_ruta_resultado: str = ""
    ) -> None:
        """
        Completa el analisis del documento con los resultados finales.

        Args:
            int_firmas_detectadas (int): Numero total de firmas encontradas.
            flt_tiempo_procesamiento (float): Tiempo total de procesamiento en segundos.
            str_ruta_resultado (str, opcional): Ruta del archivo de resultado generado.
        """
        if self.str_estado != EstadoDocumentoIA.EN_PROCESO:
            raise ErrorDocumentoInvalido("Solo se puede completar un analisis en proceso")

        if int_firmas_detectadas < 0:
            raise ErrorValidacion("El numero de firmas detectadas no puede ser negativo")

        if flt_tiempo_procesamiento < 0:
            raise ErrorValidacion("El tiempo de procesamiento no puede ser negativo")

        self.str_estado = EstadoDocumentoIA.COMPLETADO
        self.dtt_fin_analisis = datetime.now(timezone.utc)
        self.dtt_actualizado = datetime.now(timezone.utc)
        self.flt_progreso_analisis = 100.0

        self.int_total_firmas_detectadas = int_firmas_detectadas
        self.flt_tiempo_procesamiento_segundos = flt_tiempo_procesamiento
        self.str_ruta_imagen_resultado = str_ruta_resultado.strip() if str_ruta_resultado else ""
        self.str_mensaje_estado = f"Analisis completado - {int_firmas_detectadas} firmas detectadas"

    def add_marcar_error(self, str_mensaje_error: str) -> None:
        """
        Marca el documento con error en el analisis.

        Args:
            str_mensaje_error (str): Descripcion del error ocurrido.
        """
        if not str_mensaje_error or not str_mensaje_error.strip():
            raise ErrorValidacion(MensajesValidacion.MSG_MENSAJE_ERROR_VACIO)

        self.str_estado = EstadoDocumentoIA.ERROR
        self.dtt_actualizado = datetime.now(timezone.utc)
        self.str_mensaje_estado = f"Error: {str_mensaje_error.strip()}"

    def get_duracion_analisis_segundos(self) -> float:
        """
        Calcula la duracion del analisis en segundos.

        Returns:
            float: Duracion del analisis en segundos, o 0.0 si no ha finalizado.
        """
        if self.dtt_inicio_analisis is None:
            return 0.0
        
        if self.dtt_fin_analisis is None:
            # Si está en proceso, calcular desde el inicio hasta ahora
            duracion = datetime.now(timezone.utc) - self.dtt_inicio_analisis
            return duracion.total_seconds()
        
        # Si finalizó, calcular la duración total
        duracion = self.dtt_fin_analisis - self.dtt_inicio_analisis
        return duracion.total_seconds()
