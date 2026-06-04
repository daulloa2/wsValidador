import logging
import base64
import json
from typing import Optional
from src.Application.Common.MediaTr import IRequestHandler
from src.Application.Common.Constants import ErrorCatalog
from src.Application.Common.Validation import ValidacionesDocumento
from src.Application.Common.Helpers.ResponseBuilder import build_error_response
from src.Application.Common.Handlers.BaseDocumentHandler import BaseDocumentHandler
from src.Application.Common.Services.DocumentFileManager import DocumentFileManager
from src.Application.Features.DeteccionFirmaManuscrita.ReqDeteccionFirmaManuscrita import DeteccionFirmaManuscritaCommand
from src.Application.Features.DeteccionFirmaManuscrita.ResDeteccionFirmaManuscrita import ResDeteccionFirmaManuscrita
from src.Domain.Services.AnalisisDocumentoService import ServicioAnalisisDocumento
from src.Domain.Services.GeneradorMensajesService import GeneradorMensajesService
from src.Domain.Constants.DomainConstants import EstadosResultado

class DeteccionFirmaManuscritaCommandHandler(
    BaseDocumentHandler[DeteccionFirmaManuscritaCommand, ResDeteccionFirmaManuscrita]
):
    """
    Handler CQRS para caso de uso: Deteccion de firmas manuscritas en documentos.

    Responsabilidades:
    - Validar comando de entrada (umbral, paginas, formato documento)
    - Coordinar servicios de dominio para analisis
    - Transformar resultado de dominio a DTO de respuesta ISO20022
    - Manejar errores y construir respuestas estandarizadas
    """

    def __init__(
        self,
        document_file_manager: DocumentFileManager,
        obj_servicio_analisis_documento: ServicioAnalisisDocumento,
        obj_generador_mensajes: GeneradorMensajesService,
        configuracion_sistema=None,
        obj_servicio_cache=None
    ):
        """Inicializa handler con dependencias necesarias.

        Args:
            document_file_manager (DocumentFileManager): Gestor de archivos temporales
            obj_servicio_analisis_documento (ServicioAnalisisDocumento): Servicio de análisis de documento
            obj_generador_mensajes (GeneradorMensajesService): Servicio generador de mensajes de validación
            configuracion_sistema: Configuración del sistema (opcional)
            obj_servicio_cache: Servicio de caché Redis (opcional)
        """
        super().__init__(document_file_manager, configuracion_sistema)
        self._servicio_analisis = obj_servicio_analisis_documento
        self._generador_mensajes = obj_generador_mensajes
        self._cache_service = obj_servicio_cache

    def _validar_documento_sin_firmas(
        self,
        obj_request: DeteccionFirmaManuscritaCommand,
        obj_resultado,
        lst_imagenes_con_detecciones: Optional[list] = None
    ) -> Optional[ResDeteccionFirmaManuscrita]:
        """
        Valida que el documento tenga al menos una firma.

        IMPORTANTE: Documento sin firmas no es un error, es un resultado valido. Solo retorna respuesta de exito con 0 firmas.

        Args:
            obj_request (DeteccionFirmaManuscritaCommand): Comando de deteccion.
            obj_resultado: Resultado del analisis.
            lst_imagenes_con_detecciones: Imágenes por página (para contrastar visualmente).

        Returns:
            ResDeteccionFirmaManuscrita: Si no hay firmas, None si hay firmas detectadas.
        """
        if not obj_resultado.bln_analisis_exitoso or obj_resultado.int_total_detecciones > 0:
            return None
        
        # Documento procesado exitosamente pero sin firmas detectadas
        obj_response = ResDeteccionFirmaManuscrita(**obj_request.model_dump(exclude={'dic_variables_deteccion'}))
        obj_response.add_llenar_res_header(obj_request)
        
        obj_response.add_establecer_codigo_exito()
        
        # Construir métricas incluyendo imágenes para contraste visual
        dic_metricas = {
            "str_resultado": EstadosResultado.EXITOSO,
            "bln_tiene_firmas_manuscritas": False,
            "flt_confianza_promedio_firmas_manuscritas": 0.0,
            "int_total_firmas_manuscritas": 0,
            "int_firmas_manuscritas_distintas": 0,
            "flt_tiempo_procesamiento": obj_resultado.flt_tiempo_procesamiento_segundos,
            "detecciones": [],
            "metadatos": obj_resultado.dic_metadatos if obj_resultado.dic_metadatos else {}
        }
        
        # Incluir imágenes por página (originales sin bbox) para contrastar visualmente
        if lst_imagenes_con_detecciones:
            mapa_imagenes = self._crear_mapa_imagenes_por_pagina(lst_imagenes_con_detecciones)
            if mapa_imagenes:
                dic_metricas["imagenes_por_pagina"] = [
                    {"int_pagina": pagina, "str_imagen_base64": imagen_base64}
                    for pagina, imagen_base64 in sorted(mapa_imagenes.items())
                ]
        
        obj_response.dic_metricas_deteccion = dic_metricas
        
        # Generar mensaje de validación contextual
        obj_mensaje_validacion = self._generador_mensajes.generar_mensaje_firmas(
            int_firmas_detectadas=0,
            bln_deteccion_exitosa=True,
            flt_confianza_promedio=0.0,
            int_firmas_distintas=0,
            str_error=None
        )
        obj_response.dic_mensajes_validacion = obj_mensaje_validacion.to_dict()
        
        self._logger.info(
            f"Documento procesado exitosamente pero sin firmas detectadas "
            f"(umbral: {obj_resultado.dic_metadatos.get('umbral_confianza_usado', 'N/A')})"
        )
        
        return obj_response

    def _construir_respuesta_exitosa(
        self,
        obj_request: DeteccionFirmaManuscritaCommand,
        obj_resultado,
        lst_imagenes_con_detecciones: Optional[list] = None
    ) -> ResDeteccionFirmaManuscrita:
        """
        Construye la respuesta exitosa con todos los datos.

        Args:
            obj_request (DeteccionFirmaManuscritaCommand): Comando de deteccion.
            obj_resultado: Resultado del analisis.
            lst_imagenes_con_detecciones (Optional[list]): Lista de imagenes base64 con detecciones dibujadas.

        Returns:
            ResDeteccionFirmaManuscrita: Respuesta con los datos de exito.
        """
        # Extraer variables de detección del request
        vars_det = obj_request.dic_variables_deteccion
        dic_request_data = obj_request.model_dump(exclude={'dic_variables_deteccion'})
        obj_response = ResDeteccionFirmaManuscrita(**dic_request_data)
        obj_response.add_llenar_res_header(obj_request)
        obj_response.add_establecer_codigo_exito()

        # Llenar dic_metricas_deteccion
        # Si int_total_firmas_distintas > 0, usarlo (conteo de firmas únicas agrupadas)
        # Si es 0 y hay detecciones, significa que no se agruparon (todas distintas)
        # Si es None/0 y no hay detecciones, usar int_detecciones_validas
        if obj_resultado.int_total_firmas_distintas > 0:
            int_firmas_distintas = obj_resultado.int_total_firmas_distintas
        elif obj_resultado.int_detecciones_validas > 0:
            # Si hay detecciones validadas pero no se agruparon, cada detección es una firma distinta
            int_firmas_distintas = obj_resultado.int_detecciones_validas
        else:
            # No hay detecciones
            int_firmas_distintas = 0
        
        bln_es_valido = int_firmas_distintas > 0 and obj_resultado.bln_analisis_exitoso
        
        # Construir dic_metricas_deteccion con campos de resumen y detalles
        obj_response.dic_metricas_deteccion = self._construir_metricas_deteccion(
            obj_resultado, 
            lst_imagenes_con_detecciones
        )
        
        # Agregar campos de resumen en dic_metricas_deteccion
        int_total_firmas = len(obj_resultado.lst_detecciones) if obj_resultado.lst_detecciones else 0
        flt_confianza_promedio = obj_resultado.flt_confianza_promedio if obj_resultado else 0.0
        
        obj_response.dic_metricas_deteccion["str_resultado"] = EstadosResultado.EXITOSO if obj_resultado.bln_analisis_exitoso else EstadosResultado.ERROR
        obj_response.dic_metricas_deteccion["bln_tiene_firmas_manuscritas"] = bln_es_valido
        obj_response.dic_metricas_deteccion["flt_confianza_promedio_firmas_manuscritas"] = flt_confianza_promedio
        obj_response.dic_metricas_deteccion["int_total_firmas_manuscritas"] = int_total_firmas
        obj_response.dic_metricas_deteccion["int_firmas_manuscritas_distintas"] = int_firmas_distintas
        obj_response.dic_metricas_deteccion["flt_tiempo_procesamiento"] = obj_resultado.flt_tiempo_procesamiento_segundos
        
        # Generar mensaje de validación contextual
        obj_mensaje_validacion = self._generador_mensajes.generar_mensaje_firmas(
            int_firmas_detectadas=int_firmas_distintas,
            bln_deteccion_exitosa=obj_resultado.bln_analisis_exitoso,
            flt_confianza_promedio=obj_resultado.flt_confianza_promedio,
            int_firmas_distintas=int_firmas_distintas,
            str_error=None,
            flt_umbral_confianza=vars_det.flt_umbral_confianza
        )
        obj_response.dic_mensajes_validacion = obj_mensaje_validacion.to_dict()
        
        return obj_response

    # NOTA: Los métodos _crear_mapa_imagenes_por_pagina, _crear_mapa_deteccion_a_firma,
    # _construir_lista_detecciones, _agregar_firmas_agrupadas y _construir_metricas_deteccion
    # están heredados de BaseDocumentHandler

    async def handle(
        self,
        obj_request: DeteccionFirmaManuscritaCommand
    ) -> ResDeteccionFirmaManuscrita:
        """
        Procesa el comando de deteccion de firmas manuscritas.

        Args:
            obj_request (DeteccionFirmaManuscritaCommand): Comando con los datos del documento a analizar.

        Returns:
            ResDeteccionFirmaManuscrita: Respuesta con los resultados de la deteccion.

        Raises:
            DominioException: Si ocurre un error en la logica de negocio.
        """
        # Extraer variables de detección
        vars_det = obj_request.dic_variables_deteccion
        
        self._logger.debug("Procesando documento tipo: %s", vars_det.str_tipo_documento)
        
        # Validaciones tempranas (ANTES de análisis)
        # Validación 1: Tamaño del archivo
        obj_response_error = self.validar_tamano_archivo(
            obj_request,
            ResDeteccionFirmaManuscrita,
            str_documento_base64_attr="str_documento_base64",
            dic_variables_attr="dic_variables_deteccion"
        )
        if obj_response_error:
            return obj_response_error
        
        # Validación 2: Tipo de archivo (magic numbers)
        obj_response_error = self.validar_tipo_archivo(
            obj_request,
            ResDeteccionFirmaManuscrita,
            str_documento_base64_attr="str_documento_base64",
            str_tipo_documento_attr="str_tipo_documento",
            dic_variables_attr="dic_variables_deteccion"
        )
        if obj_response_error:
            return obj_response_error
        
        # VALIDACIÓN PRE-ANÁLISIS: Verificar límite de páginas
        max_paginas = vars_det.get_max_num_paginas_as_int()
        if max_paginas is not None and self._validador.es_pdf(vars_det.str_tipo_documento):
            self._validador.validar_limite_paginas_pdf(
                str_documento_base64=vars_det.str_documento_base64,
                int_max_paginas=max_paginas,
                bln_lanzar_excepcion=True
            )

        # Configuración de detección
        dic_configuracion = {}
        if self._config and hasattr(self._config, 'obj_ia'):
            dic_configuracion['bln_contar_firmas_distintas'] = self._config.obj_ia.bln_contar_firmas_distintas
            dic_configuracion['flt_umbral_similitud_firmas'] = self._config.obj_ia.flt_umbral_similitud_firmas
        else:
            # Valores por defecto: siempre contar firmas distintas
            dic_configuracion['bln_contar_firmas_distintas'] = True
            dic_configuracion['flt_umbral_similitud_firmas'] = 0.8

        # Verificar caché de resultados (solo si Redis está conectado)
        str_cache_key = None
        if self._cache_service and getattr(self._cache_service, 'bln_connected', False):
            try:
                bytes_doc = base64.b64decode(vars_det.str_documento_base64)
                str_extra = vars_det.model_dump_json(exclude={'str_documento_base64', 'str_nombre_archivo'})
                str_extra += json.dumps(dic_configuracion, sort_keys=True)
                str_cache_key = self._cache_service.generar_clave_documento(bytes_doc, "ep1_firmas", str_extra)
                dic_cached = await self._cache_service.get_obtener_dato_por_clave(str_cache_key)
                if dic_cached:
                    self._logger.info("[CACHE HIT] Resultado de detección de firmas obtenido desde caché")
                    return self._reconstruir_respuesta_desde_cache(obj_request, dic_cached)
            except Exception as exc:
                self._logger.warning(f"Error consultando caché, procesando normalmente: {exc}")
                str_cache_key = None

        # Llamar al servicio de análisis
        obj_resultado, lst_imagenes_con_detecciones = await self._servicio_analisis.add_analizar_documento_desde_base64(
            str_documento_base64=vars_det.str_documento_base64,
            str_tipo_documento=vars_det.str_tipo_documento,
            flt_umbral_confianza=vars_det.flt_umbral_confianza,
            str_paginas=vars_det.str_paginas,
            bln_generar_imagenes=True,
            dic_configuracion=dic_configuracion
        )

        # Validación 3: Verificar límite de páginas POST-análisis (para imágenes o fallback PDF)
        # Usar método heredado de BaseDocumentHandler
        obj_error_paginas = self.validar_limite_paginas(
            obj_request,
            obj_resultado.int_total_paginas,
            ResDeteccionFirmaManuscrita,
            dic_variables_attr="dic_variables_deteccion"
        )
        if obj_error_paginas:
            return obj_error_paginas
        
        # Validación 4: Documento sin firmas (incluir imágenes para contraste visual)
        obj_response_sin_firmas = self._validar_documento_sin_firmas(obj_request, obj_resultado, lst_imagenes_con_detecciones)
        if obj_response_sin_firmas:
            await self._almacenar_en_cache(str_cache_key, obj_response_sin_firmas)
            return obj_response_sin_firmas

        # Construir respuesta exitosa
        obj_response = self._construir_respuesta_exitosa(obj_request, obj_resultado, lst_imagenes_con_detecciones)

        self._logger.info(
            "Deteccion completada: %d firmas distintas encontradas en %d detecciones",
            obj_response.dic_metricas_deteccion["int_firmas_manuscritas_distintas"],
            obj_response.dic_metricas_deteccion["int_total_firmas_manuscritas"]
        )

        await self._almacenar_en_cache(str_cache_key, obj_response)
        return obj_response

    def _reconstruir_respuesta_desde_cache(
        self, obj_request: DeteccionFirmaManuscritaCommand, dic_cached: dict
    ) -> ResDeteccionFirmaManuscrita:
        """Reconstruye respuesta a partir de datos cacheados."""
        obj_response = ResDeteccionFirmaManuscrita(**obj_request.model_dump(exclude={'dic_variables_deteccion'}))
        obj_response.add_llenar_res_header(obj_request)
        obj_response.add_establecer_codigo_exito()
        obj_response.dic_metricas_deteccion = dic_cached.get("dic_metricas_deteccion")
        obj_response.dic_mensajes_validacion = dic_cached.get("dic_mensajes_validacion")
        return obj_response

    async def _almacenar_en_cache(self, str_cache_key: str, obj_response: ResDeteccionFirmaManuscrita) -> None:
        """Almacena resultado en caché Redis si el servicio está disponible."""
        if not self._cache_service or not str_cache_key or not getattr(self._cache_service, 'bln_connected', False):
            return
        try:
            dic_cache = {
                "dic_metricas_deteccion": obj_response.dic_metricas_deteccion,
                "dic_mensajes_validacion": obj_response.dic_mensajes_validacion
            }
            int_ttl = self._cache_service.obj_config.get_expiration_for_type("signatures")
            await self._cache_service.add_guardar_dato_por_clave(str_cache_key, dic_cache, int_ttl)
            self._logger.debug("[CACHE STORE] Resultado de detección almacenado en caché (TTL: %ds)", int_ttl)
        except Exception as exc:
            self._logger.warning(f"Error almacenando en caché: {exc}")
