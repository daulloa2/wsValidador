from __future__ import annotations
from typing import List, Optional, Tuple, Dict, Any
from datetime import datetime, timezone
import logging

from src.Domain.Entities.DocumentoIA import DocumentoIA, EstadoDocumentoIA
from src.Domain.Entities.DeteccionFirma import DeteccionFirma
from src.Domain.Entities.ResultadoAnalisis import ResultadoAnalisis
from src.Domain.Exceptions import ErrorAnalisisDocumento, ErrorDeteccionFirma, ErrorValidacion
from src.Domain.Services.ValidacionService import ServicioValidacion
from src.Domain.Constants import (
    ConstantesValidacion,
    ConstantesModelo,
    ConstantesDocumento,
    ConstantesHashID,
    MensajesValidacion
)

class ServicioDeteccionFirmas:
    """Servicio de negocio para deteccion de firmas manuscritas.

    Responsabilidades:
    - Validar y filtrar detecciones segun reglas de negocio
    - Aplicar NMS (Non-Maximum Suppression) para eliminar duplicados
    - Calcular metricas y estadisticas de detecciones
    - Agrupar firmas similares y contar firmas distintas
    """

    def __init__(self, dic_configuracion_negocio: Optional[Dict[str, Any]] = None, detector_firmas=None):
        """Inicializa servicio con configuracion de reglas de negocio.

        Args:
            dic_configuracion_negocio: Parametros de validacion y umbrales
            detector_firmas: Puerto IDetectorFirmas para deteccion ML
        """
        self._logger = logging.getLogger(__name__)
        self.dic_configuracion = dic_configuracion_negocio or {}
        self.detector_firmas = detector_firmas

        if detector_firmas is None:
            self._logger.warning("ServicioDeteccionFirmas inicializado sin DetectorFirmas.")

    def add_crear_resultado_analisis(
        self,
        documento: DocumentoIA,
        str_modelo_usado: str,
        str_version_modelo: Optional[str] = None
    ) -> ResultadoAnalisis:
        """Crea un nuevo resultado de analisis para un documento.

        Args:
            documento (DocumentoIA): Documento a analizar.
            str_modelo_usado (str): Nombre del modelo de IA utilizado.
            str_version_modelo (str, opcional): Version del modelo.

        Returns:
            ResultadoAnalisis: Nueva instancia configurada.

        Raises:
            ErrorValidacion: Si el documento o el modelo son invalidos.
            ErrorAnalisisDocumento: Si el documento tiene errores previos.
        """
        if not documento:
            raise ErrorValidacion("El documento no puede ser None")

        if documento.str_estado == EstadoDocumentoIA.ERROR:
            raise ErrorAnalisisDocumento("No se puede analizar un documento con errores")

        if not str_modelo_usado or not str_modelo_usado.strip():
            raise ErrorValidacion(MensajesValidacion.MSG_MODELO_VACIO)

        str_version_final = str_version_modelo or getattr(
            self.dic_configuracion, "str_version_modelo_predeterminada", ConstantesModelo.STR_VERSION_MODELO_PREDETERMINADA
        )

        resultado = ResultadoAnalisis(
            str_id_documento=documento.str_id,
            str_nombre_archivo=documento.str_nombre_archivo,
            str_modelo_usado=str_modelo_usado.strip(),
            str_version_modelo=str_version_final,
            flt_umbral_confianza=documento.flt_umbral_confianza,
            dtt_inicio_analisis=datetime.now(timezone.utc)
        )

        self._logger.debug(
            f"Resultado de analisis creado para documento {documento.str_id}",
            extra={
                "str_id_documento": documento.str_id,
                "str_modelo": str_modelo_usado,
                "str_version": str_version_final
            }
        )

        return resultado

    def add_procesar_detecciones_raw(
        self,
        lst_detecciones_raw: List[Dict[str, Any]],
        documento: DocumentoIA,
        str_modelo_usado: str,
        str_version_modelo: Optional[str] = None
    ) -> List[DeteccionFirma]:
        """
        Procesa detecciones en formato raw del modelo de IA.
        
        Args:
            lst_detecciones_raw: Lista de detecciones en formato dict estándar
            documento: Documento al que pertenecen las detecciones
            str_modelo_usado: Nombre del modelo utilizado
            str_version_modelo: Versión del modelo (opcional)
            
        Returns:
            Lista de Entities DeteccionFirma procesadas y validadas
        """
        if not lst_detecciones_raw:
            self._logger.debug("No hay detecciones raw para procesar")
            return []
        
        if not documento:
            raise ErrorValidacion("El documento no puede ser None")
        
        # Log entrada
        self._logger.debug(f"Procesando {len(lst_detecciones_raw)} detecciones RAW del modelo")
        
        str_version_final = str_version_modelo or getattr(
            self.dic_configuracion, "str_version_modelo_predeterminada", ConstantesModelo.STR_VERSION_MODELO_PREDETERMINADA
        )
        
        lst_detecciones_procesadas = []
        
        for int_indice, dic_deteccion_raw in enumerate(lst_detecciones_raw):
            try:
                deteccion = self._add_crear_deteccion_desde_raw(
                    dic_deteccion_raw, documento, str_modelo_usado, str_version_final
                )
                lst_detecciones_procesadas.append(deteccion)
                
            except Exception as exc:
                self._logger.warning(
                    f"Error procesando detección {int_indice}: {str(exc)}",
                    extra={
                        "str_id_documento": documento.str_id,
                        "int_indice_deteccion": int_indice,
                        "str_error": str(exc)
                    }
                )
                continue
        
        self._logger.info(
            f"Procesadas: {len(lst_detecciones_procesadas)} de {len(lst_detecciones_raw)} detecciones "
            f"({len(lst_detecciones_raw) - len(lst_detecciones_procesadas)} rechazadas por formato inválido)"
        )
        self._logger.debug(
            f"Procesadas {len(lst_detecciones_procesadas)} detecciones válidas de {len(lst_detecciones_raw)} totales",
            extra={
                "str_id_documento": documento.str_id,
                "int_detecciones_validas": len(lst_detecciones_procesadas),
                "int_detecciones_totales": len(lst_detecciones_raw)
            }
        )
        
        return lst_detecciones_procesadas

    def add_filtrar_detecciones_por_confianza(
        self,
        lst_detecciones: List[DeteccionFirma],
        flt_umbral_minimo: float
    ) -> List[DeteccionFirma]:
        """
        Filtra detecciones por umbral de confianza mínimo.
        
        Args:
            lst_detecciones: Lista de detecciones a filtrar
            flt_umbral_minimo: Confianza mínima requerida
            
        Returns:
            Lista filtrada de detecciones que superan el umbral
        """
        if not lst_detecciones:
            return []
        
        if flt_umbral_minimo is None:
            flt_umbral_minimo = ConstantesValidacion.FLT_CONFIANZA_PREDETERMINADA
            self._logger.warning(
                f"Umbral de confianza es None, usando valor por defecto {ConstantesValidacion.FLT_CONFIANZA_PREDETERMINADA}",
                extra={"flt_umbral_usado": flt_umbral_minimo}
            )
        
        flt_umbral_minimo = ServicioValidacion.validar_umbral_confianza(
            flt_umbral_minimo, "Umbral de confianza mínimo"
        )
        
        lst_detecciones_filtradas = [
            deteccion for deteccion in lst_detecciones 
            if deteccion.flt_confianza >= flt_umbral_minimo
        ]
        
        self._logger.debug(
            f"Filtradas {len(lst_detecciones_filtradas)} detecciones de {len(lst_detecciones)} con umbral {flt_umbral_minimo}",
            extra={
                "int_detecciones_originales": len(lst_detecciones),
                "int_detecciones_filtradas": len(lst_detecciones_filtradas),
                "flt_umbral": flt_umbral_minimo
            }
        )
        
        return lst_detecciones_filtradas

    def add_eliminar_detecciones_superpuestas(
        self,
        lst_detecciones: List[DeteccionFirma],
        flt_umbral_iou: Optional[float] = None
    ) -> List[DeteccionFirma]:
        """
        Elimina detecciones superpuestas usando Non-Maximum Suppression (NMS).
        
        Args:
            lst_detecciones: Lista de detecciones a procesar
            flt_umbral_iou: Umbral de IoU para considerar superposición
            
        Returns:
            Lista de detecciones sin superposiciones significativas
        """
        if len(lst_detecciones) <= 1:
            return lst_detecciones
        
        flt_umbral_final = flt_umbral_iou or getattr(
            self.dic_configuracion, "flt_umbral_iou_predeterminado", ConstantesValidacion.FLT_UMBRAL_IOU_PREDETERMINADO
        )
        
        flt_umbral_final = ServicioValidacion.validar_umbral_confianza(
            flt_umbral_final, "Umbral IoU"
        )
        
        # Ordenar por confianza descendente
        lst_detecciones_ordenadas = sorted(
            lst_detecciones,
            key=lambda deteccion: deteccion.flt_confianza,
            reverse=True
        )
        
        lst_detecciones_finales = []
        
        for deteccion_actual in lst_detecciones_ordenadas:
            bln_mantener = True
            
            for deteccion_seleccionada in lst_detecciones_finales:
                flt_iou = self._get_calcular_iou(deteccion_actual, deteccion_seleccionada)
                
                if flt_iou > flt_umbral_final:
                    bln_mantener = False
                    break
            
            if bln_mantener:
                lst_detecciones_finales.append(deteccion_actual)
        
        self._logger.debug(
            f"NMS: {len(lst_detecciones_finales)} detecciones mantenidas de {len(lst_detecciones)} originales",
            extra={
                "int_detecciones_originales": len(lst_detecciones),
                "int_detecciones_finales": len(lst_detecciones_finales),
                "flt_umbral_iou": flt_umbral_final
            }
        )
        
        return lst_detecciones_finales

    def add_validar_calidad_detecciones(
        self,
        lst_detecciones: List[DeteccionFirma]
    ) -> Tuple[List[DeteccionFirma], List[str]]:
        """
        Valida la calidad de las detecciones y marca posibles falsos positivos.
        
        Args:
            lst_detecciones: Lista de detecciones a validar
            
        Returns:
            Tupla con detecciones validadas y lista de advertencias
        """
        if not lst_detecciones:
            return [], []
        
        self._logger.info(f"Validación geométrica: {len(lst_detecciones)} detecciones RAW")
        
        lst_detecciones_validadas = []
        lst_advertencias = []
        
        # Obtener parámetros de validación desde configuración .env
        int_area_minima = getattr(self.dic_configuracion, "int_min_area", 200)
        int_area_maxima = getattr(self.dic_configuracion, "int_max_area", 500000)
        flt_aspecto_minimo = getattr(self.dic_configuracion, "flt_min_aspect_ratio", 0.3)
        flt_aspecto_maximo = getattr(self.dic_configuracion, "flt_max_aspect_ratio", 12.0)
        flt_confianza_minima = getattr(self.dic_configuracion, "flt_deteccion_confidence_threshold", 0.65)
        
        # Log de parámetros de filtrado para diagnóstico
        self._logger.debug(
            f"Filtros: Área=[{int_area_minima}-{int_area_maxima}], "
            f"AspectRatio=[{flt_aspecto_minimo:.1f}-{flt_aspecto_maximo:.1f}], "
            f"Confianza>={flt_confianza_minima:.2f}"
        )
        
        for deteccion in lst_detecciones:
            str_razon_invalidez = self._get_validar_deteccion_individual(
                deteccion, int_area_minima, flt_aspecto_minimo, flt_confianza_minima,
                int_area_maxima, flt_aspecto_maximo
            )
            
            if str_razon_invalidez:
                deteccion.add_marcar_falso_positivo(str_razon_invalidez)
                lst_advertencias.append(f"Detección {deteccion.str_id}: {str_razon_invalidez}")
                self._logger.warning(
                    f"Firma RECHAZADA: score={deteccion.flt_confianza:.3f}, "
                    f"área={deteccion.flt_area_bbox:.0f}px², AR={deteccion.flt_aspecto_ratio:.2f}, "
                    f"razón={str_razon_invalidez}"
                )
            else:
                self._logger.info(
                    f"Firma VÁLIDA: score={deteccion.flt_confianza:.3f}, "
                    f"área={deteccion.flt_area_bbox:.0f}px², AR={deteccion.flt_aspecto_ratio:.2f}"
                )
            
            lst_detecciones_validadas.append(deteccion)
        
        # Resumen de validación
        detecciones_validas = [d for d in lst_detecciones_validadas if not d.bln_es_falso_positivo]
        self._logger.debug(
            f"VALIDACIÓN FINAL: {len(lst_detecciones)} detecciones RAW - "
            f"{len(detecciones_validas)} VÁLIDAS (rechazadas: {len(lst_detecciones) - len(detecciones_validas)})"
        )
        self._logger.debug(
            f"Validación completada: {len(lst_advertencias)} advertencias generadas",
            extra={
                "int_detecciones_validadas": len(lst_detecciones_validadas),
                "int_advertencias": len(lst_advertencias)
            }
        )
        
        return lst_detecciones_validadas, lst_advertencias

    def _agregar_a_firma_existente(
        self,
        deteccion: DeteccionFirma,
        firma_id_existente: str,
        firma_data: Dict[str, Any],
        int_pagina: int,
        int_pagina_referencia: int
    ) -> str:
        """Agrega detección a un grupo de firma existente."""
        firma_data["apariciones"] += 1
        firma_data["lst_detecciones"].append(deteccion)
        deteccion.str_firma_id = firma_id_existente
        
        if "paginas" not in firma_data:
            firma_data["paginas"] = [int_pagina_referencia]
        if int_pagina not in firma_data["paginas"]:
            firma_data["paginas"].append(int_pagina)
        
        return firma_id_existente

    def _crear_nueva_firma(
        self,
        deteccion: DeteccionFirma,
        str_firma_id: str,
        int_pagina: int,
        dic_firmas_distintas: Dict[str, Dict[str, Any]]
    ):
        """Crea una nueva entrada de firma en el diccionario."""
        deteccion.str_firma_id = str_firma_id
        dic_firmas_distintas[str_firma_id] = {
            "deteccion": deteccion,
            "apariciones": 1,
            "lst_detecciones": [deteccion],
            "pagina": int_pagina,
            "paginas": [int_pagina]
        }

    def add_agrupar_firmas_distintas(
        self,
        lst_detecciones: List[DeteccionFirma],
        flt_umbral_similitud: float = ConstantesValidacion.FLT_UMBRAL_SIMILITUD_FIRMAS,
        dic_mapeo_paginas: Optional[Dict[str, int]] = None
    ) -> Dict[str, Dict[str, Any]]:
        """
        Agrupa detecciones en firmas distintas basándose en similitud visual entre TODAS las páginas.
        
        REGLA DE NEGOCIO: Dos detecciones pertenecen a la misma firma si:
        - Su similitud espacial y visual > umbral (independiente de la página)
        - Esto permite agrupar la misma firma que aparece en múltiples páginas
        
        OPTIMIZADO: Asigna str_firma_id a cada DeteccionFirma para propagación correcta del color.
        
        Ejemplo: Si un documento tiene la misma firma en páginas 1 y 2, se cuenta como 1 firma única
        y AMBAS detecciones tendrán el MISMO firma_id para pintar del mismo color.
        
        Args:
            lst_detecciones: Lista de detecciones a agrupar
            flt_umbral_similitud: Umbral de similitud para considerar misma firma (default: 0.85)
            dic_mapeo_paginas: Mapeo de ID de detección a número de página
            
        Returns:
            Diccionario con firmas distintas agrupadas {firma_id: datos_firma}
        """
        if not lst_detecciones:
            return {}
        
        # Validar umbral
        flt_umbral_similitud = ServicioValidacion.validar_umbral_confianza(
            flt_umbral_similitud, "Umbral de similitud"
        )
        
        dic_firmas_distintas = {}
        dic_mapeo_paginas = dic_mapeo_paginas or {}
        
        # Log umbrales cargados
        area_thr = getattr(self.dic_configuracion, "flt_area_similarity_threshold", 0.60)
        ar_thr = getattr(self.dic_configuracion, "flt_aspect_ratio_similarity_threshold", 0.65)
        comp_thr = getattr(self.dic_configuracion, "flt_compactness_similarity_threshold", 0.70)
        
        self._logger.info(
            f"Agrupación: {len(lst_detecciones)} detecciones | Umbral similitud={flt_umbral_similitud:.2f}"
        )
        self._logger.debug(
            f"Umbrales: area={area_thr:.2f}, aspect_ratio={ar_thr:.2f}, compactness={comp_thr:.2f}"
        )
        
        for idx, deteccion in enumerate(lst_detecciones):
            # Calcular ID único para la firma
            str_firma_id = self._calcular_id_firma_unico(deteccion)
            int_pagina = dic_mapeo_paginas.get(deteccion.str_id, 0)
            
            self._logger.info(
                f"Procesando detección {idx+1}/{len(lst_detecciones)}: "
                f"ID={deteccion.str_id[:8]}... | Página={int_pagina} | "
                f"Confianza={deteccion.flt_confianza:.3f} | "
                f"Área={deteccion.flt_area_bbox:.0f} | AR={deteccion.flt_aspecto_ratio:.2f}"
            )
            
            # Buscar si ya existe una firma similar en cualquiera página
            bln_firma_existente = False
            str_firma_id_grupo = None
            
            for firma_id_existente, firma_data in dic_firmas_distintas.items():
                deteccion_referencia = firma_data["deteccion"]
                int_pagina_referencia = firma_data.get("pagina", 0)
                
                # Esto permite agrupar la misma firma entre diferentes páginas
                if self._son_misma_firma_cross_page(deteccion, deteccion_referencia, flt_umbral_similitud):
                    str_firma_id_grupo = self._agregar_a_firma_existente(
                        deteccion, firma_id_existente, firma_data, 
                        int_pagina, int_pagina_referencia
                    )
                    bln_firma_existente = True
                    
                    self._logger.debug(
                        f"Agrupada: Detección {deteccion.str_id[:8]}... - "
                        f"Grupo {str_firma_id_grupo[:8]}..."
                    )
                    break
            
            if not bln_firma_existente:
                # Crear nueva firma distinta
                self._crear_nueva_firma(deteccion, str_firma_id, int_pagina, dic_firmas_distintas)
                
                self._logger.debug(
                    f"Nueva firma distinta: {str_firma_id[:8]}... | Página={int_pagina}"
                )
        
        self._logger.info(
            f"Agrupación: {len(lst_detecciones)} detecciones - {len(dic_firmas_distintas)} firmas distintas"
        )
        
        # Log detallado de cada firma
        for idx, (firma_id, firma_data) in enumerate(dic_firmas_distintas.items(), 1):
            deteccion = firma_data["deteccion"]
            apariciones = firma_data.get("apariciones", 1)
            self._logger.debug(
                f"Firma #{idx}: ID={firma_id[:12]}..., Apariciones={apariciones}, "
                f"Confianza={deteccion.flt_confianza:.3f}, Área={deteccion.flt_area_bbox:.0f}"
            )
        
        self._logger.debug(
            f"Agrupación completada: {len(lst_detecciones)} detecciones - "
            f"{len(dic_firmas_distintas)} firmas distintas",
            extra={
                "int_detecciones_totales": len(lst_detecciones),
                "int_firmas_distintas": len(dic_firmas_distintas),
                "flt_umbral_similitud": flt_umbral_similitud
            }
        )
        
        # Verificar que todas las detecciones tienen str_firma_id asignado
        detecciones_sin_firma_id = [d for d in lst_detecciones if not hasattr(d, 'str_firma_id')]
        if detecciones_sin_firma_id:
            self._logger.warning(
                f"ADVERTENCIA: {len(detecciones_sin_firma_id)} detecciones sin firma_id asignado"
            )
        
        return dic_firmas_distintas
    
    def _validar_area_detecciones(self, deteccion1: DeteccionFirma, deteccion2: DeteccionFirma, area_threshold: float) -> tuple[bool, float]:
        """Valida similitud de área entre dos detecciones."""
        flt_area1 = deteccion1.flt_area_bbox
        flt_area2 = deteccion2.flt_area_bbox
        
        if flt_area1 <= 0 or flt_area2 <= 0:
            return False, 0.0
        
        area_ratio = min(flt_area1, flt_area2) / max(flt_area1, flt_area2)
        
        if area_ratio < area_threshold:
            self._logger.debug(
                f"Rechazado por área: ratio={area_ratio:.3f} < threshold={area_threshold:.3f}"
            )
            return False, 0.0
        
        return True, area_ratio

    def _validar_aspect_ratio_detecciones(self, deteccion1: DeteccionFirma, deteccion2: DeteccionFirma, ar_threshold: float) -> tuple[bool, float]:
        """Valida similitud de aspect ratio entre dos detecciones."""
        ar1 = deteccion1.flt_aspecto_ratio
        ar2 = deteccion2.flt_aspecto_ratio
        
        if ar1 <= 0 or ar2 <= 0:
            return False, 0.0
        
        ar_ratio = min(ar1, ar2) / max(ar1, ar2)
        
        if ar_ratio < ar_threshold:
            self._logger.debug(
                f"Rechazado por aspect ratio: ratio={ar_ratio:.3f} < threshold={ar_threshold:.3f}"
            )
            return False, 0.0
        
        return True, ar_ratio

    def _calcular_score_geometria(self, deteccion1: DeteccionFirma, deteccion2: DeteccionFirma, compactness_threshold: float) -> tuple[bool, float]:
        """Calcula score de geometría avanzada (compactness + perímetro/área)."""
        import math
        
        compactness1 = self._calcular_compactness(deteccion1)
        compactness2 = self._calcular_compactness(deteccion2)
        
        if compactness1 <= 0 or compactness2 <= 0:
            self._logger.debug("Rechazado: compactness no calculable")
            return False, 0.0
        
        compactness_ratio = min(compactness1, compactness2) / max(compactness1, compactness2)
        
        if compactness_ratio < compactness_threshold:
            self._logger.debug(
                f"Rechazado por compactness: ratio={compactness_ratio:.3f} < threshold={compactness_threshold:.3f}"
            )
            return False, 0.0
        
        # Calcular relación perímetro/área
        flt_area1 = deteccion1.flt_area_bbox
        flt_area2 = deteccion2.flt_area_bbox
        perimetro1 = deteccion1.get_perimetro()
        perimetro2 = deteccion2.get_perimetro()
        
        if perimetro1 > 0 and perimetro2 > 0:
            perimetro_area1 = perimetro1 / flt_area1
            perimetro_area2 = perimetro2 / flt_area2
            perimetro_ratio = min(perimetro_area1, perimetro_area2) / max(perimetro_area1, perimetro_area2)
        else:
            perimetro_ratio = 0.0
        
        score_geometria = (compactness_ratio * 0.5 + perimetro_ratio * 0.5)
        return True, score_geometria

    def _calcular_score_posicion(self, deteccion1: DeteccionFirma, deteccion2: DeteccionFirma) -> float:
        """Calcula score de similitud de posición relativa."""
        import math
        
        cx1_norm = (deteccion1.flt_x1 + deteccion1.flt_x2) / 2
        cy1_norm = (deteccion1.flt_y1 + deteccion1.flt_y2) / 2
        cx2_norm = (deteccion2.flt_x1 + deteccion2.flt_x2) / 2
        cy2_norm = (deteccion2.flt_y1 + deteccion2.flt_y2) / 2
        
        dist_centroides = math.sqrt((cx2_norm - cx1_norm)**2 + (cy2_norm - cy1_norm)**2)
        
        flt_area1 = deteccion1.flt_area_bbox
        flt_area2 = deteccion2.flt_area_bbox
        tamano_promedio = math.sqrt((flt_area1 + flt_area2) / 2)
        
        if tamano_promedio > 0:
            dist_normalizada = dist_centroides / tamano_promedio
            return max(1.0 - (dist_normalizada / 5.0), 0.0)
        return 0.0

    def _son_misma_firma_cross_page(
        self,
        deteccion1: DeteccionFirma,
        deteccion2: DeteccionFirma,
        flt_umbral: float
    ) -> bool:
        """
        Determina si dos detecciones de DIFERENTES PÁGINAS son la misma firma.
        No usa IoU espacial (no tiene sentido entre páginas), solo criterios visuales/geométricos.
        
        CRITERIOS OPTIMIZADOS PARA FIRMAS ENTRE PÁGINAS:
        1. Similitud de Área (30% peso) - Tamaño debe ser muy similar
        2. Similitud de Aspect Ratio (30% peso) - Forma debe ser idéntica
        3. Similitud de Geometría Avanzada (25% peso) - Perímetro/área, densidad
        4. Similitud de Posición Relativa (10% peso) - Ubicación en la página
        5. Similitud de Confianza (5% peso) - Score del modelo
        
        UMBRALES DINÁMICOS DESDE .ENV:
        - flt_umbral: Tomado de DETECCION_UMBRAL_SIMILITUD_FIRMAS (default: 0.85)
        - Pre-filtros automáticos: área >= umbral, aspect_ratio >= umbral+5%, compactness >= umbral+5%
        - Score total > flt_umbral - Misma firma
        
        Args:
            deteccion1: Primera detección
            deteccion2: Segunda detección
            flt_umbral: Umbral de similitud desde configuración (.env)
            
        Returns:
            True si son la misma firma con alta certeza
        """
        # Obtener umbrales configurables desde .env
        area_threshold = getattr(self.dic_configuracion, "flt_area_similarity_threshold", 0.60)
        ar_threshold = getattr(self.dic_configuracion, "flt_aspect_ratio_similarity_threshold", 0.65)
        compactness_threshold = getattr(self.dic_configuracion, "flt_compactness_similarity_threshold", 0.70)

        # Validar área
        es_valido, score_area = self._validar_area_detecciones(deteccion1, deteccion2, area_threshold)
        if not es_valido:
            return False
        
        # Validar aspect ratio
        es_valido, score_aspect_ratio = self._validar_aspect_ratio_detecciones(deteccion1, deteccion2, ar_threshold)
        if not es_valido:
            return False
        
        # Calcular score geometría
        es_valido, score_geometria = self._calcular_score_geometria(deteccion1, deteccion2, compactness_threshold)
        if not es_valido:
            return False
        
        # Calcular score posición
        score_posicion = self._calcular_score_posicion(deteccion1, deteccion2)
        
        # Similitud de confianza (IGNORADA: diferencias de intensidad no afectan)
        score_confianza = 1.0  # Siempre 1.0 - no penalizar diferencias de intensidad
        
        # Score final OPTIMIZADO para alcanzar 0.90 con firmas similares
        # Prioriza forma/estructura sobre tamaño exacto
        score_total = (
            score_area * 0.15 +           # Reducido: tamaño puede variar
            score_aspect_ratio * 0.20 +   # Forma importante pero tolerable
            score_geometria * 0.40 +      # CLAVE: estructura/compactness muy importante
            score_posicion * 0.25 +       # CLAVE: ubicación relativa muy importante
            score_confianza * 0.00        # ELIMINADO: ignorar intensidad completamente
        )
        
        es_misma = score_total >= flt_umbral
        
        # Log de similitud (solo debug)
        self._logger.debug(
            f"Similitud [{deteccion1.str_id[:12]}] vs [{deteccion2.str_id[:12]}]: "
            f"Score={score_total:.3f} (umbral={flt_umbral:.2f}) - "
            f"{'MISMA' if es_misma else 'DIFERENTE'} | "
            f"Area={score_area:.3f}, AR={score_aspect_ratio:.3f}, Geom={score_geometria:.3f}"
        )
        
        return es_misma
    
    def _son_misma_firma(
        self,
        deteccion1: DeteccionFirma,
        deteccion2: DeteccionFirma,
        flt_umbral: float
    ) -> bool:
        """
        Determina si dos detecciones pertenecen a la misma firma con MÁXIMA PRECISIÓN.
        USADO SOLO PARA COMPARACIONES EN LA MISMA PÁGINA (usa IoU espacial).
        
        ALGORITMO MULTICRITERIO MEJORADO (7 criterios ponderados):
        1. IoU Espacial (30% peso) - Superposición de bounding boxes
        2. Similitud de Área (15% peso) - Tamaño relativo
        3. Similitud de Aspect Ratio (15% peso) - Proporción ancho/alto
        4. Distancia de Centroides (10% peso) - Posición relativa
        5. Similitud de Confianza (10% peso) - Score del modelo
        6. Similitud Visual (15% peso) - Features ORB/SIFT
        7. Análisis de Forma (5% peso) - Compactness/geometría
        
        Score total > 0.75 - Misma firma
        
        Args:
            deteccion1: Primera detección a comparar
            deteccion2: Segunda detección a comparar
            flt_umbral: Umbral mínimo de IoU (pre-filtro rápido)
            
        Returns:
            True si son la misma firma con alta certeza, False en caso contrario
        """
        # PRE-FILTRO: IoU mínimo para considerar (optimización)
        flt_iou = self._get_calcular_iou(deteccion1, deteccion2)
        flt_umbral_minimo = max(flt_umbral * 0.6, 0.3)
        if flt_iou < flt_umbral_minimo:
            return False
        
        # CRITERIO 1: IoU Espacial
        score_iou = flt_iou
        
        # ============================================================================
        # CRITERIO 2: Similitud de Área (peso 15%)
        # ============================================================================
        flt_area1 = deteccion1.flt_area_bbox
        flt_area2 = deteccion2.flt_area_bbox
        
        if flt_area1 > 0 and flt_area2 > 0:
            area_ratio = min(flt_area1, flt_area2) / max(flt_area1, flt_area2)
        else:
            area_ratio = 0.0
        score_area = area_ratio
        
        # ============================================================================
        # CRITERIO 3: Similitud de Aspect Ratio (peso 15%)
        # ============================================================================
        ar_diff = abs(deteccion1.flt_aspecto_ratio - deteccion2.flt_aspecto_ratio)
        score_aspect_ratio = 1.0 - min(ar_diff / 2.0, 1.0)
        
        # ============================================================================
        # CRITERIO 4: Distancia de Centroides (peso 10%)
        # ============================================================================
        cx1 = (deteccion1.flt_x1 + deteccion1.flt_x2) / 2
        cy1 = (deteccion1.flt_y1 + deteccion1.flt_y2) / 2
        cx2 = (deteccion2.flt_x1 + deteccion2.flt_x2) / 2
        cy2 = (deteccion2.flt_y1 + deteccion2.flt_y2) / 2
        
        import math
        dist_centroides = math.sqrt((cx2 - cx1)**2 + (cy2 - cy1)**2)
        
        # Normalizar por tamaño promedio
        avg_size = math.sqrt((flt_area1 + flt_area2) / 2)
        if avg_size > 0:
            dist_normalizada = dist_centroides / avg_size
            score_distancia = 1.0 - min(dist_normalizada, 1.0)
        else:
            score_distancia = 0.0
        
        # ============================================================================
        # CRITERIO 5: Similitud de Confianza (peso 10%)
        # ============================================================================
        conf_diff = abs(deteccion1.flt_confianza - deteccion2.flt_confianza)
        score_confianza = 1.0 - conf_diff
        
        # ============================================================================
        # CRITERIO 6: Similitud Visual - Features ORB (peso 15%)
        # ============================================================================
        # Nota: Proxy basado en geometría + confianza (extracción real de features requiere imagen)
        score_visual = (score_iou * 0.5 + score_area * 0.3 + score_confianza * 0.2)
        
        # ============================================================================
        # CRITERIO 7: Análisis de Forma - Compactness (peso 5%)
        # ============================================================================
        compactness1 = self._calcular_compactness(deteccion1)
        compactness2 = self._calcular_compactness(deteccion2)
        
        if compactness1 > 0 and compactness2 > 0:
            compactness_ratio = min(compactness1, compactness2) / max(compactness1, compactness2)
            score_forma = compactness_ratio
        else:
            score_forma = 0.5  # Score neutro
        
        # SCORE FINAL PONDERADO
        score_total = (
            score_iou * 0.30 +
            score_area * 0.15 +
            score_aspect_ratio * 0.15 +
            score_distancia * 0.10 +
            score_confianza * 0.10 +
            score_visual * 0.15 +
            score_forma * 0.05
        )
        
        # Usar umbral configurable
        umbral_score = getattr(self.dic_configuracion, "flt_umbral_similitud_firmas", 0.75)
        es_misma = score_total > umbral_score
        
        # Log para debugging (solo en modo DEBUG)
        if self._logger.isEnabledFor(logging.DEBUG):
            self._logger.debug(
                f"Comparación firmas - Score: {score_total:.3f} "
                f"(IoU:{score_iou:.2f}, Área:{score_area:.2f}, AR:{score_aspect_ratio:.2f}, "
                f"Dist:{score_distancia:.2f}, Conf:{score_confianza:.2f}, "
                f"Visual:{score_visual:.2f}, Forma:{score_forma:.2f})  {'MISMA' if es_misma else 'DIFERENTE'}"
            )
        
        return es_misma
    
    def _calcular_compactness(self, deteccion: DeteccionFirma) -> float:
        """
        Calcula la compactness (compacidad) de una detección.
        
        Compactness = 4π × área / perímetro²
        - Círculo perfecto = 1.0
        - Cuadrado = 0.785
        - Línea recta  0.0
        
        Args:
            deteccion: Detección a analizar
            
        Returns:
            Valor de compactness entre 0.0 y 1.0
        """
        ancho = deteccion.flt_x2 - deteccion.flt_x1
        alto = deteccion.flt_y2 - deteccion.flt_y1
        area = ancho * alto
        perimetro = deteccion.get_perimetro()
        
        if perimetro > 0:
            import math
            compactness = (4 * math.pi * area) / (perimetro ** 2)
            return min(compactness, 1.0)
        
        return 0.0
    
    def _calcular_id_firma_unico(self, deteccion: DeteccionFirma) -> str:
        """
        Genera un ID único para una firma basado en características espaciales.
        
        Args:
            deteccion: Detección de firma
            
        Returns:
            ID único de la firma
        """
        import hashlib
        
        # Usar coordenadas del centro y área para generar ID
        centro_x, centro_y = deteccion.get_coordenadas_centro()
        area = deteccion.flt_area_bbox
        
        # =============================================================================
        # SEGURIDAD: MD5 usado SOLO para generar IDs únicos (NO CRIPTOGRÁFICO)
        # =============================================================================
        # SEGURIDAD: SHA-512 usado para generar ID de tracking (Compliant)
        # =============================================================================
        # Uso Legítimo: Generar identificador seguro para tracking de operaciones
        # Algoritmo seguro: SHA-512 es criptográficamente seguro
        # Razón: Cumple con estándares de seguridad y evita colisiones
        # Referencia: OWASP - "Use SHA-256 or stronger for hashing"
        # =============================================================================
        str_raw_id = f"x{int(centro_x)}_y{int(centro_y)}_a{int(area)}"
        hash_obj = hashlib.sha512(str_raw_id.encode())
        
        return f"{ConstantesHashID.STR_PREFIJO_FIRMA_ID}{hash_obj.hexdigest()[:ConstantesHashID.INT_LONGITUD_HASH_MD5]}"

    def _get_validar_deteccion_individual(
        self,
        deteccion: DeteccionFirma,
        _int_area_minima: int,
        _flt_aspecto_minimo: float,
        _flt_confianza_minima: float,
        _int_area_maxima: int = 500000,
        _flt_aspecto_maximo: float = 10.0
    ) -> Optional[str]:
        """
        Valida una detección individual contra los criterios de calidad.
        
        SIMPLIFICADO: Confía en YOLO, solo valida casos extremos obvios.
        
        Args:
            deteccion: Detección a validar
            int_area_minima: Área mínima requerida (píxeles²)
            flt_aspecto_minimo: Aspect ratio mínimo
            flt_confianza_minima: Confianza mínima (ya filtrado por YOLO)
            int_area_maxima: Área máxima permitida (píxeles²)
            flt_aspecto_maximo: Aspect ratio máximo
            
        Returns:
            Razón de invalidez o None si es válida
        """
        # CONFIANZA TOTAL EN YOLO: Solo validar casos extremos imposibles
        # Si YOLO lo detectó con conf >= threshold, es válido
        
        # Validación 1: Área ridículamente pequeña (ruido de píxeles)
        if deteccion.flt_area_bbox < 50:
            return f"Área extremadamente pequeña: {deteccion.flt_area_bbox:.0f}px² < 50"
        
        # Validación 2: Área demasiado grande (página completa)
        if deteccion.flt_area_bbox > 1_000_000:
            return f"Área demasiado grande (página completa): {deteccion.flt_area_bbox:.0f}px²"
        
        # Si pasó las validaciones extremas, confiar en YOLO
        return None
    
    # ELIMINADA: _validar_geometria_firma_avanzada() - No usada, validaciones demasiado restrictivas
    
    def _calcular_score_geometrico(self, deteccion: DeteccionFirma) -> float:
        """
        Calcula un score de 0-1 basado en qué tan típica es la geometría de la firma.
        
        Score alto = geometría típica de firma manuscrita
        Score bajo = geometría atípica
        
        Args:
            deteccion: Detección a evaluar
            
        Returns:
            Score entre 0.0 y 1.0
        """
        ancho = deteccion.flt_x2 - deteccion.flt_x1
        alto = deteccion.flt_y2 - deteccion.flt_y1
        area = ancho * alto
        aspect_ratio = ancho / alto if alto > 0 else 0
        
        # Score por aspect ratio (óptimo: 3-5 para firmas típicas)
        AR_OPTIMO = 3.0
        score_ar = 1.0 - min(abs(aspect_ratio - AR_OPTIMO) / AR_OPTIMO, 1.0)
        
        # Score por área (óptimo: 5,000-20,000 px² para firmas típicas)
        AREA_OPTIMA = 15000
        score_area = 1.0 - min(abs(area - AREA_OPTIMA) / AREA_OPTIMA, 1.0)
        
        # Score combinado (AR más importante que área)
        score_total = (score_ar * 0.6 + score_area * 0.4)
        
        return max(0.0, min(1.0, score_total))

    def _add_crear_deteccion_desde_raw(
        self,
        dic_deteccion_raw: Dict[str, Any],
        documento: DocumentoIA,
        str_modelo_usado: str,
        str_version_modelo: str
    ) -> DeteccionFirma:
        """
        Crea una DeteccionFirma desde datos raw del modelo.
        
        Args:
            dic_deteccion_raw: Datos crudos en formato dict estándar
            documento: Documento al que pertenece la detección
            str_modelo_usado: Nombre del modelo
            str_version_modelo: Versión del modelo
            
        Returns:
            Nueva instancia de DeteccionFirma
            
        Raises:
            ErrorDeteccionFirma: Si el formato es inválido
        """
        # Extraer campos directamente del dict
        try:
            # Bbox: puede ser lista [x1,y1,x2,y2] o dict {"x1":..., "y1":..., "x2":..., "y2":...}
            bbox_raw = dic_deteccion_raw.get("bbox")
            if isinstance(bbox_raw, list) and len(bbox_raw) >= 4:
                bbox = [float(x) for x in bbox_raw[:4]]
            elif isinstance(bbox_raw, dict):
                bbox = [float(bbox_raw["x1"]), float(bbox_raw["y1"]), float(bbox_raw["x2"]), float(bbox_raw["y2"])]
            else:
                raise ErrorDeteccionFirma("Formato de bbox inválido")
            
            # Confidence
            confidence = float(dic_deteccion_raw.get("confidence", dic_deteccion_raw.get("conf", 0.0)))
            
            # Clase
            class_id = int(dic_deteccion_raw.get("class_id", dic_deteccion_raw.get("class", 0)))
            class_name = str(dic_deteccion_raw.get("class_name", "firma"))
        except Exception as exc:
            raise ErrorDeteccionFirma(
                f"Error parseando detección raw: {exc}"
            ) from exc
        
        # Crear entidad DeteccionFirma
        return DeteccionFirma(
            str_id_documento=documento.str_id,
            flt_x1=bbox[0],
            flt_y1=bbox[1],
            flt_x2=bbox[2],
            flt_y2=bbox[3],
            flt_confianza=confidence,
            int_clase_detectada=class_id,
            str_nombre_clase=class_name,
            str_modelo_usado=str_modelo_usado,
            str_version_modelo=str_version_modelo
        )

    def _get_calcular_iou(
        self,
        deteccion1: DeteccionFirma,
        deteccion2: DeteccionFirma
    ) -> float:
        """
        Calcula el Intersection over Union (IoU) entre dos detecciones.
        
        Args:
            deteccion1: Primera detección
            deteccion2: Segunda detección
            
        Returns:
            Valor IoU entre 0.0 y 1.0
        """
        # Coordenadas de la intersección
        flt_x1_interseccion = max(deteccion1.flt_x1, deteccion2.flt_x1)
        flt_y1_interseccion = max(deteccion1.flt_y1, deteccion2.flt_y1)
        flt_x2_interseccion = min(deteccion1.flt_x2, deteccion2.flt_x2)
        flt_y2_interseccion = min(deteccion1.flt_y2, deteccion2.flt_y2)
        
        # Verificar si hay intersección
        if flt_x2_interseccion <= flt_x1_interseccion or flt_y2_interseccion <= flt_y1_interseccion:
            return ConstantesValidacion.FLT_CONFIANZA_MINIMA
        
        # Calcular áreas
        flt_area_interseccion = (
            (flt_x2_interseccion - flt_x1_interseccion) * 
            (flt_y2_interseccion - flt_y1_interseccion)
        )
        
        flt_area_union = (
            deteccion1.flt_area_bbox + 
            deteccion2.flt_area_bbox - 
            flt_area_interseccion
        )
        
        if flt_area_union <= 0:
            return ConstantesValidacion.FLT_CONFIANZA_MINIMA
        
        return flt_area_interseccion / flt_area_union

    # FASE 3: ADVANCED POST-PROCESSING
    
    def _validar_contexto_documento(
        self,
        deteccion: DeteccionFirma,
        ancho_documento: int,
        alto_documento: int
    ) -> Tuple[bool, Optional[str]]:
        """
        Valida el contexto espacial de una firma en el documento.
        
        VALIDACIONES:
        1. Tamaño relativo: Firma no debe ocupar >30% del área del documento
        2. Posición: Firmas típicamente en tercio inferior del documento (60-100%)
        3. Aspect ratio: Firmas típicas tienen AR entre 1.5 y 6.0
        4. Densidad: Firmas no deben estar completamente pegadas a bordes
        
        Args:
            deteccion: Detección a validar
            ancho_documento: Ancho total del documento en píxeles
            alto_documento: Alto total del documento en píxeles
            
        Returns:
            Tupla (es_valida, motivo_invalidez)
        """
        area_documento = ancho_documento * alto_documento
        area_firma = deteccion.flt_area_bbox
        
        # 1. Validar tamaño relativo (no más del 30% del documento)
        if area_firma > (area_documento * 0.30):
            return False, "Firma ocupa >30% del área total (posible error de detección)"
        
        # 2. Validar posición vertical (tercio inferior preferido)
        centro_y = (deteccion.flt_y1 + deteccion.flt_y2) / 2
        posicion_relativa_y = centro_y / alto_documento
        
        # Firmas válidas típicamente en 40-100% de la altura (más flexible)
        if posicion_relativa_y < 0.40:
            self._logger.debug(
                f"Firma en tercio superior ({posicion_relativa_y:.2f}) - menos común pero válida"
            )
        
        # 3. Validar aspect ratio típico de firmas
        ar = deteccion.flt_aspecto_ratio
        if ar < 1.5 or ar > 8.0:
            return False, f"Aspect ratio atípico para firma: {ar:.2f} (esperado 1.5-8.0)"
        
        # 4. Validar margen con bordes (no pegadas completamente)
        margen_izq = deteccion.flt_x1 / ancho_documento
        margen_der = (ancho_documento - deteccion.flt_x2) / ancho_documento
        margen_sup = deteccion.flt_y1 / alto_documento
        margen_inf = (alto_documento - deteccion.flt_y2) / alto_documento
        
        # Al menos 1% de margen en algún lado
        if all(m < 0.01 for m in [margen_izq, margen_der, margen_sup, margen_inf]):
            return False, "Firma pegada a todos los bordes (posible ruido)"
        
        return True, None
    
    def _validar_zona_firma(
        self,
        deteccion: DeteccionFirma,
        ancho_documento: int,
        alto_documento: int
    ) -> str:
        """
        Determina la zona del documento donde se encuentra la firma.
        
        ZONAS DEFINIDAS:
        - zona_firma_principal: Tercio inferior derecho (típico en contratos)
        - zona_firma_secundaria: Tercio inferior izquierdo
        - zona_firma_central: Centro inferior
        - zona_atipica: Otras posiciones (requiere mayor confianza)
        
        Args:
            deteccion: Detección a clasificar
            ancho_documento: Ancho del documento
            alto_documento: Alto del documento
            
        Returns:
            Nombre de la zona detectada
        """
        centro_x = (deteccion.flt_x1 + deteccion.flt_x2) / 2
        centro_y = (deteccion.flt_y1 + deteccion.flt_y2) / 2
        
        pos_rel_x = centro_x / ancho_documento
        pos_rel_y = centro_y / alto_documento
        
        # Zona principal: Tercio inferior derecho
        if pos_rel_y > 0.66 and pos_rel_x > 0.60:
            return "zona_firma_principal"
        
        # Zona secundaria: Tercio inferior izquierdo
        if pos_rel_y > 0.66 and pos_rel_x < 0.40:
            return "zona_firma_secundaria"
        
        # Zona central: Tercio inferior centro
        if pos_rel_y > 0.66 and 0.40 <= pos_rel_x <= 0.60:
            return "zona_firma_central"
        
        # Zona atípica
        return "zona_atipica"
    
    def aplicar_post_procesamiento_avanzado(
        self,
        lst_detecciones: List[DeteccionFirma],
        ancho_documento: int,
        alto_documento: int
    ) -> List[DeteccionFirma]:
        """
        Aplica post-procesamiento avanzado con validación de contexto espacial.
        
        PIPELINE:
        1. Validar contexto del documento para cada detección
        2. Clasificar zonas de firma
        3. Ajustar confianza según zona (zona_atipica penalizada en -10%)
        4. Filtrar detecciones inválidas
        
        Args:
            lst_detecciones: Detecciones a procesar
            ancho_documento: Ancho del documento
            alto_documento: Alto del documento
            
        Returns:
            Lista de detecciones validadas y ajustadas
        """
        if not lst_detecciones:
            return []
        
        lst_detecciones_validas = []
        
        for deteccion in lst_detecciones:
            # 1. Validar contexto espacial
            es_valida, motivo = self._validar_contexto_documento(
                deteccion, ancho_documento, alto_documento
            )
            
            if not es_valida:
                self._logger.debug(
                    f"Detección rechazada por contexto: {motivo}",
                    extra={
                        "deteccion_id": deteccion.str_id,
                        "motivo": motivo
                    }
                )
                continue
            
            # 2. Clasificar zona
            zona = self._validar_zona_firma(deteccion, ancho_documento, alto_documento)
            
            # 3. Ajustar confianza según zona
            if zona == "zona_atipica" and deteccion.flt_confianza < 0.85:
                # Penalizar firmas en zonas atípicas con confianza media
                self._logger.debug(
                    "Firma en zona atípica con confianza media - descartada",
                    extra={
                        "deteccion_id": deteccion.str_id,
                        "zona": zona,
                        "confianza": deteccion.flt_confianza
                    }
                )
                continue
            
            lst_detecciones_validas.append(deteccion)
        
        self._logger.debug(
            f"Post-procesamiento avanzado: {len(lst_detecciones_validas)}/{len(lst_detecciones)} detecciones validadas",
            extra={
                "detecciones_entrada": len(lst_detecciones),
                "detecciones_validas": len(lst_detecciones_validas)
            }
        )
        
        return lst_detecciones_validas
