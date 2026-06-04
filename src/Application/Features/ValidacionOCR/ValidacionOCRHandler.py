import logging
import asyncio
import base64
import tempfile
import os
import uuid
import json
from typing import Optional
from datetime import datetime, timezone
from pathlib import Path

from src.Application.Common.MediaTr import IRequestHandler
from src.Application.Common.Constants import ErrorCatalog
from src.Application.Common.Validation import ValidacionesDocumento
from src.Application.Common.Helpers.ResponseBuilder import build_error_response
from src.Application.Common.Handlers.BaseDocumentHandler import BaseDocumentHandler
from src.Application.Common.Services.DocumentFileManager import DocumentFileManager
from src.Application.Common.Services.ProcesamientoOCRService import ProcesamientoOCRService
from src.Application.Features.ValidacionOCR.ReqValidacionOCR import ValidacionOCRCommand
from src.Application.Features.ValidacionOCR.ResValidacionOCR import ResValidacionOCR
from src.Domain.Ports.ProcesadorOCRPort import IProcesadorOCR
from src.Domain.Services.ValidacionOCRService import ValidacionOCRService
from src.Domain.Services.GeneradorMensajesService import GeneradorMensajesService
from src.Domain.Entities.ResultadoOCR import ResultadoOCR, DeteccionTexto, EstadoOCR
from src.Domain.Constants.DomainConstants import EstadosResultado


class ValidacionOCRHandler(
    BaseDocumentHandler[ValidacionOCRCommand, ResValidacionOCR]
):
    """
    Handler CQRS para caso de uso: Validacion OCR de documentos.
    
    Responsabilidades:
    - Validar comando de entrada
    - Coordinar procesamiento OCR
    - Transformar resultado de dominio a DTO de respuesta ISO20022
    - Manejar errores y construir respuestas estandarizadas
    """
    
    def __init__(
        self,
        document_file_manager: DocumentFileManager,
        obj_procesador_ocr: IProcesadorOCR,
        obj_servicio_validacion: ValidacionOCRService,
        obj_generador_mensajes: GeneradorMensajesService,
        ocr_processing_service: ProcesamientoOCRService,
        configuracion_sistema=None,
        obj_servicio_cache=None
    ):
        """
        Inicializa handler con dependencias necesarias.
        
        Args:
            document_file_manager: Gestor de archivos temporales
            obj_procesador_ocr: Procesador Tesseract OCR
            obj_servicio_validacion: Servicio de validacion OCR unificado (incluye validacion documental fuzzy)
            obj_generador_mensajes: Servicio generador de mensajes de validación
            ocr_processing_service: Servicio compartido de procesamiento OCR
            configuracion_sistema: Configuracion del sistema (opcional)
            obj_servicio_cache: Servicio de caché Redis (opcional)
        """
        super().__init__(document_file_manager, configuracion_sistema)
        self._procesador_ocr = obj_procesador_ocr
        self._servicio_validacion = obj_servicio_validacion
        self._generador_mensajes = obj_generador_mensajes
        self._ocr_service = ocr_processing_service
        self._cache_service = obj_servicio_cache
    
    def _validar_texto_extraido(
        self,
        obj_request: ValidacionOCRCommand,
        obj_resultado_ocr: ResultadoOCR
    ) -> Optional[ResValidacionOCR]:
        """Valida que se haya extraido texto del documento"""
        if obj_resultado_ocr.bln_procesamiento_exitoso and obj_resultado_ocr.int_total_caracteres > 0:
            return None
        
        obj_response = ResValidacionOCR(**obj_request.model_dump(exclude={'dic_variables_validacion'}))
        obj_response.add_llenar_res_header(obj_request)
        obj_response.add_establecer_codigo_exito()
        
        obj_response.dic_metricas_ocr = {
            "str_resultado": EstadosResultado.EXITOSO,
            "flt_score_total_promedio_ocr": 0.0,
            "flt_score_titulo_ocr": 0.0,
            "flt_score_frases_ocr": 0.0,
            "flt_tiempo_procesamiento_ocr": obj_resultado_ocr.flt_tiempo_procesamiento_segundos,
            "int_total_frases_buscadas": 0,
            "int_frases_encontradas": 0,
            "str_texto_completo": "",
            "dic_titulo": {},
            "lst_frases_clave": []
        }
        
        # Generar mensaje de validación contextual
        obj_mensaje_validacion = self._generador_mensajes.generar_mensaje_ocr(
            obj_resultado_ocr=obj_resultado_ocr,
            str_titulo_documento=None,
            str_error=None,
            int_total_paginas=obj_resultado_ocr.int_total_paginas if obj_resultado_ocr else 0
        )
        obj_response.dic_mensajes_validacion = obj_mensaje_validacion.to_dict()
        
        self._logger.info("Documento procesado exitosamente pero sin texto detectado")
        
        return obj_response
    
    def _construir_respuesta_exitosa(
        self,
        obj_request: ValidacionOCRCommand,
        obj_resultado_ocr: ResultadoOCR
    ) -> ResValidacionOCR:
        """Construye la respuesta exitosa con todos los datos"""
        dic_request_data = obj_request.model_dump(exclude={'dic_variables_validacion'})
        obj_response = ResValidacionOCR(**dic_request_data)
        obj_response.add_llenar_res_header(obj_request)
        obj_response.add_establecer_codigo_exito()
        
        _, _ = self._servicio_validacion.add_validar_resultado_ocr(
            obj_resultado_ocr,
            obj_request.dic_variables_ocr.flt_umbral_confianza_ocr
        )
        
        self._logger.info(
            f"OCR - Construyendo respuesta: {obj_resultado_ocr.int_total_detecciones} detecciones, "
            f"{obj_resultado_ocr.flt_confianza_promedio:.2%} confianza, "
            f"{obj_resultado_ocr.obj_calidad_ocr.value} calidad"
        )
        
        # Ejecutar validación documental si aplica
        dic_validacion = None
        if self._debe_ejecutar_validacion_documental(obj_request):
            dic_validacion = self._ocr_service.ejecutar_validacion_completa(
                obj_resultado_ocr, obj_request.dic_variables_ocr
            )
        
        # Extraer scores
        dic_scores = self._extraer_scores_validacion(dic_validacion)
        
        # Construir métricas OCR de respuesta
        obj_response.dic_metricas_ocr = self._construir_metricas_ocr(
            obj_resultado_ocr, dic_scores
        )
        
        # Agregar datos de validación documental
        self._agregar_datos_validacion(obj_response, dic_validacion)
        
        # Generar mensaje contextual y sincronizar
        self._generar_y_sincronizar_mensaje(
            obj_response, obj_resultado_ocr, dic_validacion
        )
        
        return obj_response
    
    def _extraer_scores_validacion(self, dic_validacion: dict) -> dict:
        """Extrae scores de validación del resultado."""
        resultado = {
            "flt_score_total": 0.0,
            "flt_score_titulo": 0.0,
            "flt_score_frases": 0.0,
            "str_calidad": "NO_EVALUADA"
        }
        if dic_validacion and dic_validacion.get("dic_metricas"):
            dic_metricas = dic_validacion["dic_metricas"]
            resultado["flt_score_total"] = dic_metricas.get("flt_score_total", 0.0)
            resultado["flt_score_titulo"] = dic_metricas.get("flt_score_titulo", 0.0)
            resultado["flt_score_frases"] = dic_metricas.get("flt_score_frases", 0.0)
            resultado["str_calidad"] = ProcesamientoOCRService.calcular_calidad_validacion(resultado["flt_score_total"])
        return resultado
    
    def _construir_metricas_ocr(self, obj_resultado_ocr, dic_scores) -> dict:
        """Construye el diccionario de métricas OCR."""
        
        return {
            "str_resultado": EstadosResultado.EXITOSO if obj_resultado_ocr.bln_procesamiento_exitoso else EstadosResultado.ERROR,
            "str_modo_extraccion": obj_resultado_ocr.str_modo_extraccion,
            "int_paginas_texto_nativo": obj_resultado_ocr.int_paginas_texto_nativo,
            "int_paginas_ocr": obj_resultado_ocr.int_paginas_ocr,
            "flt_score_total_promedio_ocr": dic_scores["flt_score_total"],
            "flt_score_titulo_ocr": dic_scores["flt_score_titulo"],
            "flt_score_frases_ocr": dic_scores["flt_score_frases"],
            "flt_tiempo_procesamiento_ocr": obj_resultado_ocr.flt_tiempo_procesamiento_segundos
        }
    
    def _agregar_datos_validacion(self, obj_response, dic_validacion) -> None:
        """Agrega datos de validación documental a dic_metricas_ocr."""
        if not dic_validacion:
            return
        
        if dic_validacion.get("dic_metricas"):
            obj_response.dic_metricas_ocr["int_total_frases_buscadas"] = dic_validacion["dic_metricas"].get("int_total_frases_buscadas", 0)
            obj_response.dic_metricas_ocr["int_frases_encontradas"] = dic_validacion["dic_metricas"].get("int_frases_encontradas", 0)
        
        obj_response.dic_metricas_ocr["str_texto_completo"] = dic_validacion.get("str_texto_completo", "")
        obj_response.dic_metricas_ocr["dic_titulo"] = dic_validacion.get("dic_titulo", {})
        obj_response.dic_metricas_ocr["lst_frases_clave"] = dic_validacion.get("lst_frases_clave", [])
        
        if dic_validacion.get("dic_datos_socio"):
            obj_response.dic_metricas_ocr["dic_datos_socio"] = dic_validacion["dic_datos_socio"]
    
    def _generar_y_sincronizar_mensaje(self, obj_response, obj_resultado_ocr, dic_validacion) -> None:
        """Genera mensaje de validación contextual."""
        str_titulo = None
        dic_datos_socio_msg = None
        
        if dic_validacion and dic_validacion.get("dic_titulo"):
            str_titulo = dic_validacion["dic_titulo"].get("str_titulo_buscado")
        if dic_validacion and dic_validacion.get("dic_datos_socio"):
            dic_datos_socio_msg = dic_validacion["dic_datos_socio"]
        
        obj_mensaje = self._generador_mensajes.generar_mensaje_ocr(
            obj_resultado_ocr=obj_resultado_ocr,
            str_titulo_documento=str_titulo,
            str_error=None,
            int_total_paginas=obj_resultado_ocr.int_total_paginas,
            dic_datos_socio=dic_datos_socio_msg
        )
        obj_response.dic_mensajes_validacion = obj_mensaje.to_dict()
    
    async def handle(
        self,
        obj_request: ValidacionOCRCommand
    ) -> ResValidacionOCR:
        """
        Procesa el comando de validacion OCR.
        
        Args:
            obj_request: Comando con los datos del documento a analizar
            
        Returns:
            ResValidacionOCR: Respuesta con los resultados del OCR
        """
        self._logger.debug("OCR Handler - Iniciando validacion OCR")
        vars_ocr = obj_request.dic_variables_ocr
        
        self._logger.debug(
            f"OCR Handler - Tipo documento: {vars_ocr.str_tipo_documento}, "
            f"Normalizar: True (siempre)"
        )
        
        # Validaciones tempranas (ANTES de procesamiento)
        # Validación 1: Tamaño del archivo
        obj_response_error = self.validar_tamano_archivo(
            obj_request,
            ResValidacionOCR,
            str_documento_base64_attr="str_documento_base64",
            dic_variables_attr="dic_variables_ocr"
        )
        if obj_response_error:
            return obj_response_error
        
        # Validación 2: Tipo de archivo (magic numbers)
        obj_response_error = self.validar_tipo_archivo(
            obj_request,
            ResValidacionOCR,
            str_documento_base64_attr="str_documento_base64",
            str_tipo_documento_attr="str_tipo_documento",
            dic_variables_attr="dic_variables_ocr"
        )
        if obj_response_error:
            return obj_response_error
        
        max_paginas = vars_ocr.get_max_num_paginas_as_int()
        if max_paginas is not None and self._validador.es_pdf(vars_ocr.str_tipo_documento):
            self._validador.validar_limite_paginas_pdf(
                str_documento_base64=vars_ocr.str_documento_base64,
                int_max_paginas=max_paginas,
                bln_lanzar_excepcion=True
            )
        
        try:
            str_documento_base64 = vars_ocr.str_documento_base64
            bytes_documento = base64.b64decode(str_documento_base64)
            
            # Verificar caché de resultados (solo si Redis está conectado)
            str_cache_key = None
            if self._cache_service and getattr(self._cache_service, 'bln_connected', False):
                try:
                    str_extra = vars_ocr.model_dump_json(exclude={'str_documento_base64', 'str_nombre_archivo'})
                    str_cache_key = self._cache_service.generar_clave_documento(bytes_documento, "ep2_ocr", str_extra)
                    dic_cached = await self._cache_service.get_obtener_dato_por_clave(str_cache_key)
                    if dic_cached:
                        self._logger.info("[CACHE HIT] Resultado OCR obtenido desde caché")
                        return self._reconstruir_respuesta_desde_cache(obj_request, dic_cached)
                except Exception as exc:
                    self._logger.warning(f"Error consultando caché, procesando normalmente: {exc}")
                    str_cache_key = None
            
            str_extension = {
                "PDF": ".pdf",
                "JPEG": ".jpg",
                "JPG": ".jpg",
                "PNG": ".png"
            }.get(vars_ocr.str_tipo_documento.upper(), ".tmp")
            
            tmp_dir = Path(tempfile.gettempdir())
            str_ruta_temporal = str(tmp_dir / f"{uuid.uuid4()}{str_extension}")
            await asyncio.to_thread(Path(str_ruta_temporal).write_bytes, bytes_documento)
            
            try:
                # Pipeline OCR completo via servicio compartido
                obj_resultado_ocr = await self._ocr_service.procesar_documento_ocr(
                    str_ruta_temporal=str_ruta_temporal,
                    str_tipo_documento=vars_ocr.str_tipo_documento,
                    str_id_documento=obj_request.str_id_transaccion,
                    str_nombre_archivo=vars_ocr.str_nombre_archivo,
                    flt_umbral_request=vars_ocr.flt_umbral_confianza_ocr
                )
                self._logger.info(
                    f"[EP2 OCR] Modo: {obj_resultado_ocr.str_modo_extraccion} | "
                    f"Tiempo: {obj_resultado_ocr.flt_tiempo_procesamiento_segundos:.2f}s | "
                    f"Páginas: {obj_resultado_ocr.int_total_paginas} "
                    f"(nativo={obj_resultado_ocr.int_paginas_texto_nativo}, "
                    f"OCR={obj_resultado_ocr.int_paginas_ocr}) | "
                    f"Calidad: {obj_resultado_ocr.obj_calidad_ocr.value}"
                )
                
            finally:
                if os.path.exists(str_ruta_temporal):
                    await asyncio.to_thread(os.unlink, str_ruta_temporal)
            
            # Usar método heredado de BaseDocumentHandler
            obj_error_paginas = self.validar_limite_paginas(
                obj_request, 
                obj_resultado_ocr.int_total_paginas, 
                ResValidacionOCR,
                dic_variables_attr="dic_variables_ocr"
            )
            if obj_error_paginas:
                return obj_error_paginas
            
            obj_error_sin_texto = self._validar_texto_extraido(obj_request, obj_resultado_ocr)
            if obj_error_sin_texto:
                await self._almacenar_en_cache(str_cache_key, obj_error_sin_texto)
                return obj_error_sin_texto
            
            obj_response = self._construir_respuesta_exitosa(obj_request, obj_resultado_ocr)
            
            self._logger.info(
                "Validacion OCR completada: %d caracteres extraidos en %d paginas, confianza: %.2f%%",
                obj_resultado_ocr.int_total_caracteres,
                obj_resultado_ocr.int_total_paginas,
                obj_resultado_ocr.flt_confianza_promedio * 100
            )
            
            await self._almacenar_en_cache(str_cache_key, obj_response)
            return obj_response
            
        except Exception as exc:
            self._logger.error(f"Error procesando validacion OCR: {exc}", exc_info=True)
            raise
    
    # ========== VALIDACIÓN DOCUMENTAL (OBLIGATORIA) ==========
    
    def _debe_ejecutar_validacion_documental(self, obj_request: ValidacionOCRCommand) -> bool:
        """Verifica si se deben ejecutar validaciones documentales"""
        vars_ocr = obj_request.dic_variables_ocr
        # str_titulo_esperado y lst_frases_clave son obligatorios - siempre validar
        return (bool(vars_ocr.str_titulo_esperado) and 
                len(vars_ocr.lst_frases_clave) >= 3)

    def _reconstruir_respuesta_desde_cache(
        self, obj_request: ValidacionOCRCommand, dic_cached: dict
    ) -> ResValidacionOCR:
        """Reconstruye respuesta a partir de datos cacheados."""
        obj_response = ResValidacionOCR(**obj_request.model_dump(exclude={'dic_variables_validacion'}))
        obj_response.add_llenar_res_header(obj_request)
        obj_response.add_establecer_codigo_exito()
        obj_response.dic_metricas_ocr = dic_cached.get("dic_metricas_ocr")
        obj_response.dic_mensajes_validacion = dic_cached.get("dic_mensajes_validacion")
        return obj_response

    async def _almacenar_en_cache(self, str_cache_key: str, obj_response: ResValidacionOCR) -> None:
        """Almacena resultado en caché Redis si el servicio está disponible."""
        if not self._cache_service or not str_cache_key or not getattr(self._cache_service, 'bln_connected', False):
            return
        try:
            dic_cache = {
                "dic_metricas_ocr": obj_response.dic_metricas_ocr,
                "dic_mensajes_validacion": obj_response.dic_mensajes_validacion
            }
            int_ttl = self._cache_service.obj_config.get_expiration_for_type("ocr")
            await self._cache_service.add_guardar_dato_por_clave(str_cache_key, dic_cache, int_ttl)
            self._logger.debug("[CACHE STORE] Resultado OCR almacenado en caché (TTL: %ds)", int_ttl)
        except Exception as exc:
            self._logger.warning(f"Error almacenando en caché: {exc}")
