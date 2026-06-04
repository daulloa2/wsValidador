import logging
import asyncio
import base64
import tempfile
import os
import time
import uuid
from typing import Dict, Any, Tuple
from datetime import datetime, timezone
from pathlib import Path

# Cache compartido + orjson
try:
    import orjson
    HAS_ORJSON = True
except ImportError:
    import json as orjson
    HAS_ORJSON = False
    logging.warning("orjson no disponible, usando json estándar (instalar: pip install orjson)")

from src.Application.Common.MediaTr import IRequestHandler
from src.Application.Common.Services.PerformanceLogger import PerformanceLogger
from src.Application.Common.Constants import ErrorCatalog
from src.Application.Common.Validation import ValidacionesDocumento
from src.Application.Common.Handlers.BaseDocumentHandler import BaseDocumentHandler
from src.Application.Common.Services.DocumentFileManager import DocumentFileManager
from src.Application.Common.Services.ProcesamientoOCRService import ProcesamientoOCRService
from src.Application.Features.ValidacionCompletaOp1.ReqValidacionCompletaOp1 import ValidacionCompletaOp1Command
from src.Application.Features.ValidacionCompletaOp1.ResValidacionCompletaOp1 import ResValidacionCompletaOp1
from src.Domain.Services.AnalisisDocumentoService import ServicioAnalisisDocumento
from src.Domain.Services.DeteccionFirmasService import ServicioDeteccionFirmas
from src.Domain.Services.ValidacionOCRService import ValidacionOCRService
from src.Domain.Services.GeneradorMensajesService import GeneradorMensajesService
from src.Domain.Ports.DetectorFirmasPort import IDetectorFirmas
from src.Domain.Ports.ProcesadorOCRPort import IProcesadorOCR
from src.Domain.Entities.DeteccionFirma import DeteccionFirma
from src.Domain.Entities.ResultadoOCR import ResultadoOCR, DeteccionTexto, EstadoOCR
from src.Domain.Constants.DomainConstants import (
    EstadosResultado,
    MensajesResultado,
    MensajesValidacionOCR
)


_ERROR_DESCONOCIDO = "Error desconocido"


class ValidacionCompletaOp1Handler(
    BaseDocumentHandler[ValidacionCompletaOp1Command, ResValidacionCompletaOp1]
):
    """
    Handler CQRS para validación completa Op1: Detección de firmas manustritas + OCR en paralelo.
    
    Ejecuta ambos procesos simultáneamente usando asyncio.gather para optimizar
    el tiempo de respuesta, con manejo robusto de errores parciales.
    """
    
    def __init__(
        self,
        document_file_manager: DocumentFileManager,
        obj_servicio_analisis_documento: ServicioAnalisisDocumento,
        obj_procesador_ocr: IProcesadorOCR,
        obj_servicio_deteccion_firmas: ServicioDeteccionFirmas,
        obj_servicio_validacion: ValidacionOCRService,
        obj_generador_mensajes: GeneradorMensajesService,
        ocr_processing_service: ProcesamientoOCRService,
        configuracion_sistema=None,
        obj_servicio_cache=None
    ):
        """
        Inicializa handler con todas las dependencias necesarias.
        
        Args:
            document_file_manager: Gestor de archivos temporales
            obj_servicio_analisis_documento: Servicio de análisis de documento (incluye detección YOLO)
            obj_procesador_ocr: Port para procesamiento Tesseract OCR
            obj_servicio_deteccion_firmas: ServicioDeteccionFirmas de dominio
            obj_servicio_validacion: ValidacionOCRService de dominio
            obj_generador_mensajes: GeneradorMensajesService para generar mensajes contextuales
            ocr_processing_service: Servicio compartido de procesamiento OCR
            configuracion_sistema: Configuración del sistema
            obj_servicio_cache: Servicio de caché Redis (opcional)
        """
        super().__init__(document_file_manager, configuracion_sistema)
        self._servicio_analisis = obj_servicio_analisis_documento
        self._procesador_ocr = obj_procesador_ocr
        self._servicio_firmas = obj_servicio_deteccion_firmas
        self._servicio_ocr = obj_servicio_validacion
        self._generador_mensajes = obj_generador_mensajes
        self._ocr_service = ocr_processing_service
        self._cache_service = obj_servicio_cache
    
    async def handle(self, obj_request: ValidacionCompletaOp1Command) -> ResValidacionCompletaOp1:
        """
        Procesa validación completa en paralelo: firmas manustritas + OCR.
        
        Args:
            obj_request: Command con datos del documento
            
        Returns:
            ResValidacionCompletaOp1: Resultado consolidado de ambos procesos
        """
        # Inicializar logger de performance
        perf_logger = PerformanceLogger()
        dtt_inicio_total = time.perf_counter()
        str_ruta_temporal = None
        
        try:
            # Mapear estructura jerárquica a estructura plana interna
            vars_val = obj_request.get_variables_planas()
            
            # Validaciones tempranas (ANTES de guardar archivo temporal)
            # Validación 1: Tamaño del archivo
            obj_response_error = self.validar_tamano_archivo(
                obj_request,
                ResValidacionCompletaOp1,
                str_documento_base64_attr="str_documento_base64",
                dic_variables_attr="dic_variables_ocr"
            )
            if obj_response_error:
                return obj_response_error
            
            # Validación 2: Tipo de archivo (magic numbers)
            obj_response_error = self.validar_tipo_archivo(
                obj_request,
                ResValidacionCompletaOp1,
                str_documento_base64_attr="str_documento_base64",
                str_tipo_documento_attr="str_tipo_documento",
                dic_variables_attr="dic_variables_ocr"
            )
            if obj_response_error:
                return obj_response_error
            
            # Etapa 1: Guardar documento temporal (I/O delegado a thread para no bloquear event loop)
            with perf_logger.track_stage("save_temp_file", {
                "tipo": vars_val.str_tipo_documento,
                "size_kb": len(vars_val.str_documento_base64) / 1024
            }):
                str_ruta_temporal = await asyncio.to_thread(
                    self._file_manager.guardar_documento_temporal,
                    vars_val.str_documento_base64,
                    vars_val.str_tipo_documento
                )
            
            # Etapa 2: Validar límite de páginas (I/O delegado a thread)
            with perf_logger.track_stage("validate_page_limit"):
                if vars_val.str_tipo_documento.upper() == "PDF":
                    int_paginas_reales = await asyncio.to_thread(
                        self._file_manager.obtener_num_paginas_pdf, str_ruta_temporal
                    )
                    # Usar método heredado de BaseDocumentHandler
                    obj_response_error = self.validar_limite_paginas(
                        obj_request,
                        int_paginas_reales,
                        ResValidacionCompletaOp1,
                        dic_variables_attr="dic_variables_ocr"
                    )
                    if obj_response_error:
                        return obj_response_error
            
            # Verificar caché de resultados (solo si Redis está conectado)
            str_cache_key, obj_cached_response = await self._consultar_cache(obj_request, vars_val)
            if obj_cached_response:
                return obj_cached_response
            
            # Etapa 3: EJECUCIÓN PARALELA de ambos procesos
            self._logger.debug("[PARALELO] Iniciando procesamiento paralelo: YOLO + OCR")
            
            # Medir tiempo de procesamiento paralelo
            t_parallel_start = time.perf_counter()
            resultado_firmas, resultado_ocr = await asyncio.gather(
                self._ejecutar_deteccion_firmas(str_ruta_temporal, vars_val),
                self._ejecutar_validacion_ocr(str_ruta_temporal, vars_val),
                return_exceptions=True  # No fallar todo si uno falla
            )
            t_parallel = (time.perf_counter() - t_parallel_start) * 1000
            self._logger.info(f"[PERF] Procesamiento paralelo completado en {t_parallel:.1f}ms")
            
            # Log de performance paralela
            t_yolo = resultado_firmas.get('flt_tiempo_segundos', 0) * 1000 if isinstance(resultado_firmas, dict) else 0
            t_ocr = resultado_ocr.get('flt_tiempo_segundos', 0) * 1000 if isinstance(resultado_ocr, dict) else 0
            t_sequential_estimate = t_yolo + t_ocr
            speedup = (t_sequential_estimate / t_parallel) if t_parallel > 0 else 1.0
            
            self._logger.info(
                f"[PERF] Paralelo: {t_parallel:.1f}ms (YOLO: {t_yolo:.1f}ms, OCR: {t_ocr:.1f}ms) | "
                f"Secuencial estimado: {t_sequential_estimate:.1f}ms | Speedup: {speedup:.2f}x"
            )
            
            flt_tiempo_total = time.perf_counter() - dtt_inicio_total
            
            # Manejar errores parciales
            resultado_firmas, bln_firmas_ok = self._procesar_resultado_firmas_paralelo(resultado_firmas)
            resultado_ocr, bln_ocr_ok = self._procesar_resultado_ocr_paralelo(resultado_ocr)
            
            # Consolidar métricas
            with perf_logger.track_stage("calculate_metrics"):
                dic_metricas_combinadas = self._calcular_metricas_paralelas(
                    resultado_firmas,
                    resultado_ocr,
                    flt_tiempo_total,
                    bln_firmas_ok,
                    bln_ocr_ok
                )
            
            # Construir respuesta usando método helper (procesa métricas correctamente)
            with perf_logger.track_stage("build_response"):
                # Las validaciones son independientes, se consideran exitosas aunque una falle
                response = self._construir_respuesta(
                    obj_request,
                    resultado_firmas,
                    resultado_ocr,
                    dic_metricas_combinadas,
                    bln_firmas_ok,
                    bln_ocr_ok
                )
            
            # Log resumen de performance
            perf_logger.log_summary("validacion_completa_op1")
            
            await self._almacenar_en_cache(str_cache_key, response)
            return response
            
        except Exception as exc:
            self._logger.error(f"Error en validación completa: {exc}", exc_info=True)
            return self._crear_respuesta_error(obj_request, exc)
        
        finally:
            # Limpiar archivo temporal usando file_manager
            if str_ruta_temporal:
                self._file_manager.limpiar_archivo_temporal(str_ruta_temporal)
    
    # ========== Métodos Helper para construcción de métricas
    # NOTA: Los métodos _crear_mapa_imagenes_por_pagina, _crear_mapa_deteccion_a_firma,
    # _construir_lista_detecciones, _agregar_firmas_agrupadas y _construir_metricas_deteccion
    # están heredados de BaseDocumentHandler
    
    # ========== Fin de métodos helper ==========
    
    async def _ejecutar_deteccion_firmas(
        self,
        str_ruta_temporal: str,
        vars_val
    ) -> Dict[str, Any]:
        """
        Ejecuta detección de firmas reutilizando el servicio de dominio.
        
        Args:
            str_ruta_temporal: Ruta del documento temporal
            vars_val: Variables de validación
            
        Returns:
            Dict con resultados y métricas de detección
        """
        dtt_inicio = time.time()
        self._logger.debug("[PARALELO][FIRMAS] INICIANDO detección de firmas...")
        
        try:
            # Obtener umbral
            flt_umbral = vars_val.flt_umbral_confianza_firmas
            if flt_umbral is None and self._config:
                flt_umbral = self._config.obj_deteccion.flt_deteccion_confidence_threshold
            
            # Construir configuración (igual que endpoint 1)
            dic_configuracion = {}
            if self._config and hasattr(self._config, 'obj_ia'):
                dic_configuracion['bln_contar_firmas_distintas'] = self._config.obj_ia.bln_contar_firmas_distintas
                dic_configuracion['flt_umbral_similitud_firmas'] = self._config.obj_ia.flt_umbral_similitud_firmas
            else:
                # Valores por defecto: siempre contar firmas distintas
                dic_configuracion['bln_contar_firmas_distintas'] = True
                dic_configuracion['flt_umbral_similitud_firmas'] = 0.8
            
            # Llamar al servicio de análisis DESDE ARCHIVO (evita re-decode base64 y segundo temp file)
            obj_resultado, lst_imagenes_con_detecciones = await self._servicio_analisis.add_analizar_documento_desde_archivo(
                str_ruta_archivo=str_ruta_temporal,
                str_tipo_documento=vars_val.str_tipo_documento,
                flt_umbral_confianza=flt_umbral,
                str_paginas=vars_val.str_paginas,
                bln_generar_imagenes=True,
                dic_configuracion=dic_configuracion
            )
            
            flt_tiempo_firmas = time.time() - dtt_inicio
            
            # Calcular páginas únicas con firmas
            set_paginas_con_firmas = {det.int_pagina for det in obj_resultado.lst_detecciones}
            int_total_firmas = obj_resultado.int_total_firmas_distintas
            int_paginas_firmas = len(set_paginas_con_firmas)
            
            # Construir mensaje descriptivo
            if int_total_firmas == 0:
                str_mensaje = MensajesResultado.MSG_SIN_FIRMAS_DETECTADAS
            else:
                str_mensaje = MensajesResultado.obtener_mensaje_firmas_detectadas(
                    int_total_firmas,
                    int_paginas_firmas
                )
            
            # Construir diccionario de resultados
            self._logger.debug(
                f"[PARALELO][FIRMAS] COMPLETADO en {flt_tiempo_firmas:.2f}s - "
                f"Firmas: {int_total_firmas}, Páginas: {int_paginas_firmas}"
            )
            return {
                "bln_exito": True,
                "flt_tiempo_segundos": flt_tiempo_firmas,
                "int_total_firmas": int_total_firmas,
                "bln_tiene_firmas": int_total_firmas > 0,
                "str_mensaje": str_mensaje,
                "obj_resultado": obj_resultado,  # Pasar el objeto completo para reutilizar métodos
                "lst_imagenes_con_detecciones": lst_imagenes_con_detecciones,  # Para construir métricas
                "flt_confianza_promedio": obj_resultado.flt_confianza_promedio
            }
            
        except Exception as exc:
            self._logger.error(f"[PARALELO][FIRMAS] ERROR: {exc}", exc_info=True)
            raise
    
    async def _ejecutar_validacion_ocr(
        self,
        str_ruta_temporal: str,
        vars_val
    ) -> Dict[str, Any]:
        """
        Ejecuta validación OCR reutilizando el procesador y servicio.
        
        Args:
            str_ruta_temporal: Ruta del documento temporal
            vars_val: Variables de validación
            
        Returns:
            Dict con resultados y métricas de OCR
        """
        dtt_inicio = time.time()
        self._logger.debug("[PARALELO][OCR] INICIANDO validación OCR...")
        
        # Log detallado de parámetros recibidos
        self._logger.debug(
            f"[PARALELO][OCR] PARAMETROS RECIBIDOS: "
            f"str_tipo_documento={vars_val.str_tipo_documento}, "
            f"flt_umbral_confianza_ocr={vars_val.flt_umbral_confianza_ocr}, "
            f"str_titulo_esperado={vars_val.str_titulo_esperado}, "
            f"lst_frases_clave={vars_val.lst_frases_clave}, "
            f"str_paginas={vars_val.str_paginas}, "
            f"str_nombre_archivo={vars_val.str_nombre_archivo}"
        )
        
        try:
            # Pipeline OCR completo via servicio compartido
            obj_resultado_ocr = await self._ocr_service.procesar_documento_ocr(
                str_ruta_temporal=str_ruta_temporal,
                str_tipo_documento=vars_val.str_tipo_documento,
                str_id_documento=str(uuid.uuid4()),
                str_nombre_archivo=vars_val.str_nombre_archivo or "documento.pdf",
                flt_umbral_request=vars_val.flt_umbral_confianza_ocr
            )
            
            bln_exito = obj_resultado_ocr.bln_procesamiento_exitoso
            
            # Log de modo de extracción OCR
            self._logger.debug(
                f"[EP3 PARALELO][OCR] Modo: {obj_resultado_ocr.str_modo_extraccion} | "
                f"Páginas: {obj_resultado_ocr.int_total_paginas} "
                f"(nativo={obj_resultado_ocr.int_paginas_texto_nativo}, "
                f"OCR={obj_resultado_ocr.int_paginas_ocr}) | "
                f"Chars: {obj_resultado_ocr.int_total_caracteres}, "
                f"Confianza: {obj_resultado_ocr.flt_confianza_promedio:.2%}, "
                f"Calidad: {obj_resultado_ocr.obj_calidad_ocr.value}"
            )
            
            # Validación documental + socio via servicio compartido (con transferencia a ResultadoOCR)
            self._logger.debug(
                f"[_ejecutar_validacion_ocr] VERIFICAR VALIDACIÓN DOCUMENTAL: "
                f"str_titulo_esperado='{vars_val.str_titulo_esperado}', "
                f"lst_frases_clave={len(vars_val.lst_frases_clave) if vars_val.lst_frases_clave else 0} frases, "
                f"texto_completo={len(obj_resultado_ocr.str_texto_completo)} chars"
            )
            
            if vars_val.str_titulo_esperado and vars_val.lst_frases_clave:
                self._ocr_service.ejecutar_validacion_completa(
                    obj_resultado_ocr, vars_val, bln_transferir_a_resultado_ocr=True
                )
                
                # Log de resultado de validación
                if obj_resultado_ocr.obj_metricas_validacion:
                    self._logger.debug(
                        f"[_ejecutar_validacion_ocr] VALIDACIÓN DOCUMENTAL EJECUTADA: "
                        f"flt_score_total={obj_resultado_ocr.obj_metricas_validacion.flt_score_total}, "
                        f"bln_documento_valido={obj_resultado_ocr.bln_documento_valido}"
                    )
            else:
                self._logger.debug(
                    f"[_ejecutar_validacion_ocr] VALIDACIÓN DOCUMENTAL NO EJECUTADA: "
                    f"str_titulo_esperado={'VACIO' if not vars_val.str_titulo_esperado else 'OK'}, "
                    f"lst_frases_clave={'VACIO' if not vars_val.lst_frases_clave else f'{len(vars_val.lst_frases_clave)} frases'}"
                )
            
            flt_tiempo_ocr = time.time() - dtt_inicio
            
            # Retornar objeto completo
            return {
                "bln_exito": bln_exito,
                "flt_tiempo_segundos": flt_tiempo_ocr,
                "obj_resultado_ocr": obj_resultado_ocr,  # Objeto completo con validación
                "str_texto_completo": obj_resultado_ocr.str_texto_completo,
                "int_total_paginas": obj_resultado_ocr.int_total_paginas,
                "int_total_caracteres": obj_resultado_ocr.int_total_caracteres,
                "flt_confianza_promedio": obj_resultado_ocr.flt_confianza_promedio
            }
            
        except Exception as exc:
            self._logger.error(f"Error en validación OCR: {exc}", exc_info=True)
            raise
    
    def _calcular_metricas_paralelas(
        self,
        resultado_firmas: Dict[str, Any],
        resultado_ocr: Dict[str, Any],
        flt_tiempo_total: float,
        bln_firmas_ok: bool,
        bln_ocr_ok: bool
    ) -> Dict[str, Any]:
        """
        Calcula métricas de eficiencia del procesamiento paralelo.
        
        Args:
            resultado_firmas: Resultado de detección de firmas
            resultado_ocr: Resultado de validación OCR
            flt_tiempo_total: Tiempo total transcurrido
            bln_firmas_ok: Si detección de firmas fue exitosa
            bln_ocr_ok: Si validación OCR fue exitosa
            
        Returns:
            Dict con métricas consolidadas
        """
        flt_tiempo_firmas = resultado_firmas.get("flt_tiempo_segundos", 0.0) if bln_firmas_ok else 0.0
        flt_tiempo_ocr = resultado_ocr.get("flt_tiempo_segundos", 0.0) if bln_ocr_ok else 0.0
        
        # Obtener total de páginas procesadas del resultado de firmas (obj_resultado tiene int_total_paginas)
        obj_resultado_firmas = resultado_firmas.get("obj_resultado")
        int_paginas_firmas = obj_resultado_firmas.int_total_paginas if obj_resultado_firmas and bln_firmas_ok else 0
        int_paginas_ocr = resultado_ocr.get("int_total_paginas", 0) if bln_ocr_ok else 0
        int_paginas = max(int_paginas_firmas, int_paginas_ocr)
        
        return {
            "flt_tiempo_total_paralelo_segundos": round(flt_tiempo_total, 3),
            "flt_tiempo_deteccion_firmas_segundos": round(flt_tiempo_firmas, 3),
            "flt_tiempo_validacion_ocr_segundos": round(flt_tiempo_ocr, 3),
            "int_total_paginas_procesadas": int_paginas,
            "bln_deteccion_firmas_exitoso": bln_firmas_ok,
            "bln_validacion_ocr_exitoso": bln_ocr_ok
        }
    
    def _construir_respuesta(
        self,
        obj_request: ValidacionCompletaOp1Command,
        resultado_firmas: Dict[str, Any],
        resultado_ocr: Dict[str, Any],
        dic_metricas_combinadas: Dict[str, Any],
        bln_firmas_ok: bool,
        bln_ocr_ok: bool
    ) -> ResValidacionCompletaOp1:
        """Construye la respuesta consolidada REUTILIZANDO métodos helper"""
        obj_response = ResValidacionCompletaOp1(**obj_request.model_dump(exclude={'dic_variables_validacion'}))
        obj_response.add_llenar_res_header(obj_request)
        
        # Construir métricas por sección
        obj_response.dic_metricas_firmas = self._construir_metricas_firmas_respuesta(resultado_firmas)
        obj_response.dic_metricas_ocr = self._construir_metricas_ocr_respuesta(resultado_ocr)
        obj_response.dic_metricas_combinadas = dic_metricas_combinadas
        
        # Establecer código de respuesta
        self._establecer_codigo_respuesta(obj_response, bln_firmas_ok, bln_ocr_ok)
        
        # Generar mensajes contextuales y sincronizar
        self._generar_mensajes_completa(obj_response, resultado_ocr, dic_metricas_combinadas, bln_firmas_ok, bln_ocr_ok)
        
        return obj_response
    
    def _construir_metricas_firmas_respuesta(self, resultado_firmas: Dict[str, Any]) -> dict:
        """Construye dic_metricas_firmas desde resultado de detección."""
        obj_resultado = resultado_firmas.get("obj_resultado")
        
        if not obj_resultado:
            return {
                "detecciones": [], "str_resultado": "ERROR",
                "bln_tiene_firmas_manuscritas": False,
                "flt_confianza_promedio_firmas_manuscritas": 0.0,
                "int_total_firmas_manuscritas": 0, "int_firmas_manuscritas_distintas": 0,
                "flt_tiempo_procesamiento": 0.0
            }
        
        lst_imagenes = resultado_firmas.get("lst_imagenes_con_detecciones")
        dic_metricas = self._construir_metricas_deteccion(obj_resultado, lst_imagenes)
        
        int_firmas_distintas = obj_resultado.int_total_firmas_distintas or obj_resultado.int_detecciones_validas
        int_total_firmas = len(obj_resultado.lst_detecciones) if obj_resultado.lst_detecciones else 0
        
        dic_metricas["str_resultado"] = "EXITOSO" if obj_resultado.bln_analisis_exitoso else "ERROR"
        dic_metricas["bln_tiene_firmas_manuscritas"] = int_firmas_distintas > 0
        dic_metricas["flt_confianza_promedio_firmas_manuscritas"] = obj_resultado.flt_confianza_promedio or 0.0
        dic_metricas["int_total_firmas_manuscritas"] = int_total_firmas
        dic_metricas["int_firmas_manuscritas_distintas"] = int_firmas_distintas
        dic_metricas["flt_tiempo_procesamiento"] = resultado_firmas.get("flt_tiempo_segundos", 0.0)
        return dic_metricas
    
    def _construir_metricas_ocr_respuesta(self, resultado_ocr: Dict[str, Any]) -> dict:
        """Construye dic_metricas_ocr desde resultado OCR + validación documental."""
        obj_resultado_ocr = resultado_ocr.get("obj_resultado_ocr")
        
        if obj_resultado_ocr:
            self._logger.debug(
                f"[_construir_respuesta] OCR: paginas={len(obj_resultado_ocr.lst_texto_por_pagina)}, "
                f"chars={obj_resultado_ocr.int_total_caracteres}, confianza={obj_resultado_ocr.flt_confianza_promedio}"
            )
        else:
            self._logger.warning("[_construir_respuesta] obj_resultado_ocr es None!")
        
        # Determinar resultado y mensaje OCR
        str_resultado_ocr, _, _, flt_score_total, bln_documento_valido = \
            self._evaluar_resultado_ocr(obj_resultado_ocr)
        
        dic_metricas_ocr = {
            "str_resultado": str_resultado_ocr,
            "str_modo_extraccion": obj_resultado_ocr.str_modo_extraccion if obj_resultado_ocr else "NO_EVALUADO",
            "int_paginas_texto_nativo": obj_resultado_ocr.int_paginas_texto_nativo if obj_resultado_ocr else 0,
            "int_paginas_ocr": obj_resultado_ocr.int_paginas_ocr if obj_resultado_ocr else 0,
            "flt_score_total_promedio_ocr": flt_score_total,
            "bln_documento_valido": bln_documento_valido,
            "flt_tiempo_procesamiento_ocr": resultado_ocr.get("flt_tiempo_segundos", 0.0)
        }
        
        # Añadir validación documental
        self._agregar_validacion_documental_ocr(dic_metricas_ocr, obj_resultado_ocr)
        return dic_metricas_ocr
    
    def _evaluar_resultado_ocr(self, obj_resultado_ocr) -> tuple:
        """Evalúa el resultado OCR y retorna (resultado, mensaje, calidad, score, valido)."""
        if not obj_resultado_ocr or not obj_resultado_ocr.bln_procesamiento_exitoso:
            return ("ERROR", "No se pudo extraer texto del documento", "NO_EVALUADA", 0.0, False)
        
        if obj_resultado_ocr.int_total_caracteres <= 0:
            return ("EXITOSO", "No se detectó texto en el documento", "NO_EVALUADA", 0.0, True)
        
        if not obj_resultado_ocr.obj_metricas_validacion:
            int_chars = obj_resultado_ocr.int_total_caracteres
            return ("EXITOSO", f"Texto extraído correctamente ({int_chars} caracteres)", "NO_EVALUADA", 0.0, True)
        
        flt_score = obj_resultado_ocr.obj_metricas_validacion.flt_score_total
        bln_valido = obj_resultado_ocr.bln_documento_valido
        str_calidad = ProcesamientoOCRService.calcular_calidad_validacion(flt_score)
        
        if bln_valido:
            return ("EXITOSO", f"Documento válido con calidad {str_calidad}", str_calidad, flt_score, True)
        return ("EXITOSO", f"Documento no cumple criterios (calidad: {str_calidad})", str_calidad, flt_score, False)
    
    def _agregar_validacion_documental_ocr(self, dic_metricas_ocr: dict, obj_resultado_ocr) -> None:
        """Agrega campos de validación documental a dic_metricas_ocr si existen."""
        if not obj_resultado_ocr or not obj_resultado_ocr.obj_metricas_validacion:
            return
        if obj_resultado_ocr.int_total_caracteres <= 0:
            return
        
        metricas = obj_resultado_ocr.obj_metricas_validacion
        dic_metricas_ocr["int_total_frases_buscadas"] = metricas.int_total_frases_buscadas
        dic_metricas_ocr["int_frases_encontradas"] = metricas.int_frases_encontradas
        dic_metricas_ocr["str_texto_completo"] = obj_resultado_ocr.str_texto_completo
        
        dic_serializado = ProcesamientoOCRService.convertir_resultado_validacion_a_dict(obj_resultado_ocr)
        dic_metricas_ocr["dic_titulo"] = dic_serializado.get("dic_titulo", {})
        dic_metricas_ocr["lst_frases_clave"] = dic_serializado.get("lst_frases_clave", [])
        
        if hasattr(obj_resultado_ocr, 'dic_datos_socio_validacion') and obj_resultado_ocr.dic_datos_socio_validacion:
            dic_metricas_ocr["dic_datos_socio"] = obj_resultado_ocr.dic_datos_socio_validacion
    
    def _establecer_codigo_respuesta(self, obj_response, bln_firmas_ok: bool, bln_ocr_ok: bool) -> None:
        """Establece código de respuesta según resultado de validaciones."""
        if not (bln_firmas_ok or bln_ocr_ok):
            obj_response.add_establecer_codigo_error(
                str_codigo="001",
                str_mensaje="Ambas validaciones fallaron",
                str_info_adicional=f"Firmas OK: {bln_firmas_ok}, OCR OK: {bln_ocr_ok}"
            )
            return
        
        obj_response.add_establecer_codigo_exito()
        if bln_firmas_ok and bln_ocr_ok:
            obj_response.str_res_mensaje = "Validación completa procesada exitosamente en paralelo (firmas + OCR)"
        elif bln_firmas_ok:
            obj_response.str_res_mensaje = "Validación de firmas exitosa. OCR con errores."
        else:
            obj_response.str_res_mensaje = "Validación OCR exitosa. Detección de firmas con errores."
    
    def _generar_mensajes_completa(self, obj_response, resultado_ocr, dic_metricas_combinadas, bln_firmas_ok, bln_ocr_ok) -> None:
        """Genera mensajes de validación contextuales y sincroniza bln_documento_valido."""
        obj_resultado_ocr = resultado_ocr.get("obj_resultado_ocr")
        bln_ambos_exitosos = bln_firmas_ok and bln_ocr_ok
        
        # Extraer datos de firmas
        int_firmas_detectadas = 0
        if obj_response.dic_metricas_firmas and "firmas_agrupadas" in obj_response.dic_metricas_firmas:
            int_firmas_detectadas = obj_response.dic_metricas_firmas["firmas_agrupadas"].get("total_grupos", 0)
        
        bln_firmas_exitosas = dic_metricas_combinadas.get("bln_deteccion_firmas_exitoso", False)
        
        # Extraer datos de OCR
        str_titulo = None
        if obj_response.dic_metricas_ocr and "dic_titulo" in obj_response.dic_metricas_ocr:
            str_titulo = obj_response.dic_metricas_ocr["dic_titulo"].get("str_titulo_buscado")
        
        int_firmas_distintas = obj_response.dic_metricas_firmas.get("firmas_agrupadas", {}).get("total_grupos", 0) if obj_response.dic_metricas_firmas else 0
        flt_confianza_firmas = obj_response.dic_metricas_firmas.get("flt_confianza_promedio_firmas_manuscritas") if obj_response.dic_metricas_firmas else None
        flt_score_validacion = obj_response.dic_metricas_ocr.get("flt_score_total_promedio_ocr") if obj_response.dic_metricas_ocr else None
        
        dic_datos_socio = None
        if obj_resultado_ocr and hasattr(obj_resultado_ocr, 'dic_datos_socio_validacion') and obj_resultado_ocr.dic_datos_socio_validacion:
            dic_datos_socio = obj_resultado_ocr.dic_datos_socio_validacion
        
        obj_mensaje = self._generador_mensajes.generar_mensaje_validacion_completa(
            int_firmas_detectadas=int_firmas_detectadas,
            bln_firmas_exitosas=bln_firmas_exitosas,
            obj_resultado_ocr=obj_resultado_ocr,
            str_titulo_documento=str_titulo,
            str_error=None if bln_ambos_exitosos else "Error parcial en validación",
            int_firmas_distintas=int_firmas_distintas,
            flt_confianza_firmas=flt_confianza_firmas,
            int_total_paginas=obj_resultado_ocr.int_total_paginas if obj_resultado_ocr else 0,
            flt_score_validacion=flt_score_validacion,
            dic_datos_socio=dic_datos_socio
        )
        
        obj_response.dic_mensajes_validacion = obj_mensaje.to_dict()
        obj_response.dic_metricas_ocr["bln_documento_valido"] = obj_mensaje.bln_puede_continuar
        
        flt_score_total = obj_response.dic_metricas_ocr.get("flt_score_total_promedio_ocr", 0.0)
        bln_documento_valido = obj_mensaje.bln_puede_continuar
        self._logger.info(
            f"[VALIDACION_COMPLETA_OP1] Firmas: {bln_firmas_ok} "
            f"(detectadas={int_firmas_detectadas}), "
            f"OCR: {bln_ocr_ok} (validado={bln_documento_valido}, "
            f"score={flt_score_total:.2%})"
        )
    
    def _procesar_resultado_firmas_paralelo(self, resultado_firmas) -> tuple:
        """Procesa resultado de firmas desde asyncio.gather (puede ser dict o Exception).
        Returns: (resultado_procesado, bln_ok)"""
        if isinstance(resultado_firmas, Exception):
            self._logger.error(f"[FIRMAS] Error: {resultado_firmas}", exc_info=resultado_firmas)
            return self._crear_resultado_firmas_error(str(resultado_firmas)), False
        
        bln_ok = resultado_firmas.get("bln_exito", False) if isinstance(resultado_firmas, dict) else False
        if not bln_ok:
            str_error = resultado_firmas.get("str_error", _ERROR_DESCONOCIDO) if isinstance(resultado_firmas, dict) else _ERROR_DESCONOCIDO
            self._logger.error(f"[FIRMAS] Procesamiento falló: {str_error}")
            return self._crear_resultado_firmas_error(str_error), False
        
        return resultado_firmas, True
    
    def _procesar_resultado_ocr_paralelo(self, resultado_ocr) -> tuple:
        """Procesa resultado de OCR desde asyncio.gather (puede ser dict o Exception).
        Returns: (resultado_procesado, bln_ok)"""
        if isinstance(resultado_ocr, Exception):
            self._logger.error(f"[OCR] Error: {resultado_ocr}", exc_info=resultado_ocr)
            return self._crear_resultado_ocr_error(str(resultado_ocr)), False
        
        bln_ok = resultado_ocr.get("bln_exito", False) if isinstance(resultado_ocr, dict) else False
        if not bln_ok:
            str_error = resultado_ocr.get("str_error", _ERROR_DESCONOCIDO) if isinstance(resultado_ocr, dict) else _ERROR_DESCONOCIDO
            self._logger.error(f"[OCR] Procesamiento falló: {str_error}")
            return self._crear_resultado_ocr_error(str_error), False
        
        return resultado_ocr, True
    
    def _crear_resultado_firmas_error(self, str_error: str) -> Dict[str, Any]:
        """Crea resultado de error para firmas con estructura completa"""
        return {
            "bln_exito": False,
            "flt_tiempo_segundos": 0.0,
            "int_total_firmas": 0,
            "bln_tiene_firmas": False,
            "str_mensaje": f"Error en detección de firmas: {str_error}",
            "str_error": str_error,
            "obj_resultado": None,
            "lst_imagenes_con_detecciones": [],
            "flt_confianza_promedio": 0.0
        }
    
    def _crear_resultado_ocr_error(self, str_error: str) -> Dict[str, Any]:
        """Crea resultado de error para OCR con estructura completa"""
        # Crear un ResultadoOCR vacío para mantener consistencia
        obj_resultado_ocr_vacio = ResultadoOCR(
            str_id_documento=str(uuid.uuid4()),
            str_nombre_archivo="error.pdf",
            str_estado=EstadoOCR.ERROR,
            str_texto_completo="",
            lst_texto_por_pagina=[],
            lst_detecciones=[],
            flt_umbral_confianza_usado=0.0,
            bln_procesamiento_exitoso=False,
            dic_metadatos={},
            dic_configuracion_usada={},
            str_idioma_detectado="es",
            str_error=str_error
        )
        
        return {
            "bln_exito": False,
            "flt_tiempo_segundos": 0.0,
            "obj_resultado_ocr": obj_resultado_ocr_vacio,
            "str_texto_completo": "",
            "int_total_paginas": 0,
            "int_total_caracteres": 0,
            "flt_confianza_promedio": 0.0
        }
    
    def _crear_respuesta_error(
        self,
        obj_request: ValidacionCompletaOp1Command,
        exc: Exception
    ) -> ResValidacionCompletaOp1:
        """Crea respuesta de error general"""
        obj_response = ResValidacionCompletaOp1(**obj_request.model_dump(exclude={'dic_variables_validacion'}))
        obj_response.add_llenar_res_header(obj_request)
        obj_response.add_establecer_codigo_error(
            str_codigo="500",
            str_mensaje="Error interno durante validación completa",
            str_info_adicional="Ocurrió un error inesperado. Intente nuevamente."
        )
        
        return obj_response

    async def _consultar_cache(self, obj_request, vars_val):
        """Consulta caché Redis para resultado previo. Retorna (cache_key, response) o (None, None)."""
        if not self._cache_service or not getattr(self._cache_service, 'bln_connected', False):
            return None, None
        try:
            bytes_doc = base64.b64decode(vars_val.str_documento_base64)
            str_extra = vars_val.model_dump_json(exclude={'str_documento_base64', 'str_nombre_archivo'})
            str_cache_key = self._cache_service.generar_clave_documento(bytes_doc, "ep3_completa", str_extra)
            dic_cached = await self._cache_service.get_obtener_dato_por_clave(str_cache_key)
            if dic_cached:
                self._logger.info("[CACHE HIT] Resultado de validación completa obtenido desde caché")
                return str_cache_key, self._reconstruir_respuesta_desde_cache(obj_request, dic_cached)
            return str_cache_key, None
        except Exception as exc:
            self._logger.warning(f"Error consultando caché, procesando normalmente: {exc}")
            return None, None

    def _reconstruir_respuesta_desde_cache(
        self, obj_request: ValidacionCompletaOp1Command, dic_cached: dict
    ) -> ResValidacionCompletaOp1:
        """Reconstruye respuesta a partir de datos cacheados."""
        obj_response = ResValidacionCompletaOp1(**obj_request.model_dump(exclude={'dic_variables_validacion'}))
        obj_response.add_llenar_res_header(obj_request)
        obj_response.add_establecer_codigo_exito()
        obj_response.dic_metricas_firmas = dic_cached.get("dic_metricas_firmas")
        obj_response.dic_metricas_ocr = dic_cached.get("dic_metricas_ocr")
        obj_response.dic_metricas_combinadas = dic_cached.get("dic_metricas_combinadas", {})
        obj_response.dic_mensajes_validacion = dic_cached.get("dic_mensajes_validacion")
        if dic_cached.get("str_res_mensaje"):
            obj_response.str_res_mensaje = dic_cached["str_res_mensaje"]
        return obj_response

    async def _almacenar_en_cache(self, str_cache_key: str, obj_response: ResValidacionCompletaOp1) -> None:
        """Almacena resultado en caché Redis si el servicio está disponible."""
        if not self._cache_service or not str_cache_key or not getattr(self._cache_service, 'bln_connected', False):
            return
        try:
            dic_cache = {
                "dic_metricas_firmas": obj_response.dic_metricas_firmas,
                "dic_metricas_ocr": obj_response.dic_metricas_ocr,
                "dic_metricas_combinadas": obj_response.dic_metricas_combinadas,
                "dic_mensajes_validacion": obj_response.dic_mensajes_validacion,
                "str_res_mensaje": obj_response.str_res_mensaje
            }
            int_ttl = self._cache_service.obj_config.get_expiration_for_type("validation")
            await self._cache_service.add_guardar_dato_por_clave(str_cache_key, dic_cache, int_ttl)
            self._logger.debug("[CACHE STORE] Resultado validación completa almacenado en caché (TTL: %ds)", int_ttl)
        except Exception as exc:
            self._logger.warning(f"Error almacenando en caché: {exc}")
