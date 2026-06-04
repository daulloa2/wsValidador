"""
Clase base abstracta para handlers de procesamiento de documentos.

Provee funcionalidad común para:
- Validación de límite de páginas
- Construcción de respuestas de error
- Logging estandarizado
- Gestión de archivos temporales
"""

import logging
from abc import abstractmethod
from typing import TypeVar, Optional, Type
from src.Application.Common.MediaTr import IRequestHandler
from src.Application.Common.Validation import ValidacionesDocumento
from src.Application.Common.Services.DocumentFileManager import DocumentFileManager
from src.Application.Common.Constants import ErrorCatalog


TRequest = TypeVar('TRequest')
TResponse = TypeVar('TResponse')


class BaseDocumentHandler(IRequestHandler[TRequest, TResponse]):
    """
    Handler base abstracto para procesamiento de documentos.
    
    Provee funcionalidad común a todos los handlers de documentos:
    - Validación de límite de páginas (implementación única)
    - Construcción de respuestas de error estandarizadas
    - Logging consistente
    - Acceso a servicios compartidos
    
    Los handlers concretos heredan de esta clase y solo implementan
    la lógica específica de su caso de uso en el método handle().
    
    Ejemplo:
        class MiHandler(BaseDocumentHandler[MiCommand, MiResponse]):
            async def handle(self, request: MiCommand) -> MiResponse:
                # Usa métodos heredados
                error = self.validar_limite_paginas(
                    request, 
                    num_paginas, 
                    MiResponse
                )
                if error:
                    return error
                
                # Lógica específica...
    """
    
    def __init__(
        self,
        file_manager: DocumentFileManager,
        configuracion_sistema=None
    ):
        """
        Inicializa handler base con dependencias comunes.
        
        Args:
            file_manager: Gestor de archivos temporales
            configuracion_sistema: Configuración del sistema (opcional)
        """
        self._file_manager = file_manager
        self._config = configuracion_sistema
        self._logger = logging.getLogger(self.__class__.__name__)
        self._validador = ValidacionesDocumento()
    
    def validar_limite_paginas(
        self,
        obj_request: TRequest,
        int_paginas_reales: int,
        response_class: Type[TResponse],
        str_max_paginas_attr: str = "str_max_num_paginas",
        dic_variables_attr: str = None
    ) -> Optional[TResponse]:
        """
        Valida que el documento no exceda el límite de páginas.
        
        Args:
            obj_request: Request command
            int_paginas_reales: Número real de páginas del documento
            response_class: Clase de respuesta a instanciar para errores
            str_max_paginas_attr: Nombre del atributo con max páginas (default: "str_max_num_paginas")
            dic_variables_attr: Nombre del atributo con variables (ej: "dic_variables_ocr")
            
        Returns:
            Respuesta de error si excede límite, None si es válido
        """
        try:
            # Obtener variables del request
            if dic_variables_attr:
                vars_obj = getattr(obj_request, dic_variables_attr)
            else:
                # Asumir que las variables están directamente en el request
                vars_obj = obj_request
            
            # Obtener límite de páginas
            if hasattr(vars_obj, 'get_max_num_paginas_as_int'):
                max_paginas = vars_obj.get_max_num_paginas_as_int()
            elif hasattr(vars_obj, str_max_paginas_attr):
                max_paginas_str = getattr(vars_obj, str_max_paginas_attr)
                max_paginas = int(max_paginas_str) if max_paginas_str else None
            else:
                max_paginas = None
            
            # Si no hay límite configurado, es válido
            if max_paginas is None:
                return None
            
            # Validar límite
            if int_paginas_reales <= max_paginas:
                self._logger.debug(
                    f"Validación páginas OK: {int_paginas_reales}/{max_paginas}"
                )
                return None
            
            # Excede el límite - construir respuesta de error
            error_def = ErrorCatalog.DOCUMENTO_EXCEDE_PAGINAS
            str_info_adicional = ErrorCatalog.generar_info_adicional(
                error_def,
                int_paginas_reales=int_paginas_reales,
                max_paginas=max_paginas
            )
            
            # Construir respuesta de error genérica
            obj_response = self._crear_respuesta_error_limite_paginas(
                obj_request,
                response_class,
                error_def,
                str_info_adicional,
                int_paginas_reales,
                max_paginas,
                dic_variables_attr
            )
            
            self._logger.warning(
                f"Documento rechazado: {int_paginas_reales} páginas excede "
                f"límite de {max_paginas}"
            )
            
            return obj_response
            
        except Exception as exc:
            self._logger.error(
                f"Error en validación de límite de páginas: {exc}",
                exc_info=True
            )
            return self.crear_respuesta_error(obj_request, response_class, exc)
    
    def validar_tipo_archivo(
        self,
        obj_request: TRequest,
        response_class: Type[TResponse],
        str_documento_base64_attr: str = "str_documento_base64",
        str_tipo_documento_attr: str = "str_tipo_documento",
        dic_variables_attr: str = None
    ) -> Optional[TResponse]:
        """
        Valida que el tipo de archivo coincida con el tipo declarado (magic numbers).
        
        Args:
            obj_request: Request command
            response_class: Clase de respuesta a instanciar para errores
            str_documento_base64_attr: Nombre del atributo con documento Base64
            str_tipo_documento_attr: Nombre del atributo con tipo de documento
            dic_variables_attr: Nombre del atributo con variables (ej: "dic_variables_ocr")
            
        Returns:
            Respuesta de error si el tipo no coincide, None si es válido
        """
        try:
            # Obtener el objeto que contiene los campos (puede ser el request o dic_variables)
            if dic_variables_attr:
                vars_obj = getattr(obj_request, dic_variables_attr)
            else:
                vars_obj = obj_request
            
            # Obtener documento y tipo
            str_documento = getattr(vars_obj, str_documento_base64_attr, None)
            str_tipo = getattr(vars_obj, str_tipo_documento_attr, None)
            
            if not str_documento or not str_tipo:
                return None
            
            # Validar magic numbers
            bln_valido, str_mensaje = self._validador.validar_magic_numbers(
                str_documento, str_tipo
            )
            
            if bln_valido:
                self._logger.debug(f"Validación tipo de archivo OK: {str_tipo}")
                return None
            
            # No coincide - construir respuesta de error
            error_def = ErrorCatalog.MAGIC_NUMBERS_NO_COINCIDEN
            
            # Construir respuesta de error genérica
            obj_response = self._crear_respuesta_error_validacion(
                obj_request,
                response_class,
                error_def,
                str_mensaje,
                "FORMATO_INVALIDO",
                dic_variables_attr
            )
            
            self._logger.warning(
                f"Tipo de archivo rechazado: se esperaba {str_tipo} pero se recibió otro formato"
            )
            
            return obj_response
            
        except Exception as exc:
            self._logger.error(
                f"Error en validación de tipo de archivo: {exc}",
                exc_info=True
            )
            return self.crear_respuesta_error(obj_request, response_class, exc)
    
    def validar_tamano_archivo(
        self,
        obj_request: TRequest,
        response_class: Type[TResponse],
        str_documento_base64_attr: str = "str_documento_base64",
        str_max_tamano_mb_attr: str = "flt_max_tamano_mb",
        dic_variables_attr: str = None
    ) -> Optional[TResponse]:
        """
        Valida que el tamaño del archivo esté dentro de los límites permitidos.
        
        Args:
            obj_request: Request command
            response_class: Clase de respuesta a instanciar para errores
            str_documento_base64_attr: Nombre del atributo con documento Base64
            str_max_tamano_mb_attr: Nombre del atributo con tamaño máximo en MB
            dic_variables_attr: Nombre del atributo con variables (ej: "dic_variables_ocr")
            
        Returns:
            Respuesta de error si el tamaño no es válido, None si es válido
        """
        try:
            # Obtener el objeto que contiene los campos (puede ser el request o dic_variables)
            if dic_variables_attr:
                vars_obj = getattr(obj_request, dic_variables_attr)
            else:
                vars_obj = obj_request
            
            # Obtener documento y límite de tamaño
            str_documento = getattr(vars_obj, str_documento_base64_attr, None)
            flt_max_tamano_mb = getattr(vars_obj, str_max_tamano_mb_attr, None)
            
            if not str_documento:
                return None
            
            if flt_max_tamano_mb is None:
                self._logger.warning("No se especificó flt_max_tamano_mb, se omite validación de tamaño")
                return None
            
            # Convertir MB a bytes
            int_tamano_maximo_bytes = int(flt_max_tamano_mb * 1024 * 1024)
            
            # Validar tamaño usando ValidacionesDocumento (método estático)
            bln_valido, _, str_mensaje = ValidacionesDocumento.validar_tamano_archivo(
                str_documento,
                int_tamano_maximo=int_tamano_maximo_bytes
            )
            
            if bln_valido:
                self._logger.debug(f"Validación tamaño de archivo OK (límite: {flt_max_tamano_mb} MB)")
                return None
            
            # Tamaño inválido - construir respuesta de error
            error_def = ErrorCatalog.TAMANO_ARCHIVO_INVALIDO
            
            # Determinar tipo: archivo demasiado pequeño o demasiado grande
            str_tipo_error = "PESO_INSUFICIENTE" if "pequeño" in str_mensaje else "PESO_EXCESIVO"
            
            # Construir respuesta de error genérica
            obj_response = self._crear_respuesta_error_validacion(
                obj_request,
                response_class,
                error_def,
                str_mensaje,
                str_tipo_error,
                dic_variables_attr
            )
            
            self._logger.warning(f"Tamaño de archivo rechazado: {str_mensaje}")
            
            return obj_response
            
        except Exception as exc:
            self._logger.error(
                f"Error en validación de tamaño de archivo: {exc}",
                exc_info=True
            )
            return self.crear_respuesta_error(obj_request, response_class, exc)
    
    def _get_exclude_attrs_for_model_dump(self, obj_request, dic_variables_attr=None):
        """
        Determina los campos a excluir del model_dump dinámicamente.
        """
        exclude_attrs = set()
        if dic_variables_attr:
            exclude_attrs.add(dic_variables_attr)
        # Excluir campos Pydantic reales que contengan variables grandes
        for field_name in obj_request.model_fields:
            if field_name.startswith('dic_variables'):
                exclude_attrs.add(field_name)
        return exclude_attrs
    
    def _crear_respuesta_error_limite_paginas(
        self,
        obj_request: TRequest,
        response_class: Type[TResponse],
        error_def,
        str_info_adicional: str,
        int_paginas_reales: int,
        max_paginas: int,
        dic_variables_attr: str = None
    ) -> TResponse:
        """
        Crea respuesta de error específica para límite de páginas.
        
        Este método puede ser sobrescrito por handlers que necesiten
        personalizar la respuesta de error.
        """
        # Determinar qué excluir en model_dump
        exclude_attrs = self._get_exclude_attrs_for_model_dump(obj_request, dic_variables_attr)
        
        # Crear respuesta usando los campos del request (Header ISO20022)
        obj_response = response_class(
            **obj_request.model_dump(exclude=exclude_attrs)
        )
        
        # Llenar header
        obj_response.add_llenar_res_header(obj_request)
        
        # Establecer error
        obj_response.add_establecer_codigo_error(
            str_codigo=error_def.codigo,
            str_mensaje=error_def.mensaje,
            str_info_adicional=str_info_adicional
        )
        
        # Generar dic_mensajes_validacion si la respuesta tiene ese campo
        if hasattr(obj_response, 'dic_mensajes_validacion'):
            try:
                from src.Domain.Services.GeneradorMensajesService import GeneradorMensajesService
                generador = GeneradorMensajesService()
                
                obj_mensaje = generador.generar_mensaje_error_validacion_previa(
                    str_tipo_error="EXCESO_PAGINAS",
                    str_mensaje_error=error_def.mensaje,
                    str_info_adicional=f"El documento tiene {int_paginas_reales} página(s), máximo permitido: {max_paginas}."
                )
                
                obj_response.dic_mensajes_validacion = obj_mensaje.to_dict()
            except Exception as exc:
                self._logger.error(f"Error al generar dic_mensajes_validacion: {exc}", exc_info=True)
        
        return obj_response
    
    def _crear_respuesta_error_validacion(
        self,
        obj_request: TRequest,
        response_class: Type[TResponse],
        error_def,
        str_info_adicional: str,
        str_tipo_error: str,
        dic_variables_attr: str = None
    ) -> TResponse:
        """
        Crea respuesta de error genérica para validaciones de entrada.
        
        Args:
            obj_request: Request command
            response_class: Clase de respuesta
            error_def: Definición del error del catálogo
            str_info_adicional: Información adicional del error
            str_tipo_error: Tipo de error para GeneradorMensajesService
            dic_variables_attr: Atributo a excluir del model_dump
            
        Returns:
            Respuesta de error estructurada
        """
        # Determinar qué excluir en model_dump
        exclude_attrs = self._get_exclude_attrs_for_model_dump(obj_request, dic_variables_attr)
        
        # Crear respuesta usando los campos del request (Header ISO20022)
        obj_response = response_class(
            **obj_request.model_dump(exclude=exclude_attrs)
        )
        
        # Llenar header
        obj_response.add_llenar_res_header(obj_request)
        
        # Establecer error
        obj_response.add_establecer_codigo_error(
            str_codigo=error_def.codigo,
            str_mensaje=error_def.mensaje,
            str_info_adicional=str_info_adicional
        )
        
        # Generar dic_mensajes_validacion si la respuesta tiene ese campo
        if hasattr(obj_response, 'dic_mensajes_validacion'):
            try:
                from src.Domain.Services.GeneradorMensajesService import GeneradorMensajesService
                generador = GeneradorMensajesService()
                
                obj_mensaje = generador.generar_mensaje_error_validacion_previa(
                    str_tipo_error=str_tipo_error,
                    str_mensaje_error=error_def.mensaje,
                    str_info_adicional=str_info_adicional
                )
                
                obj_response.dic_mensajes_validacion = obj_mensaje.to_dict()
            except Exception as exc:
                self._logger.error(f"Error al generar dic_mensajes_validacion: {exc}", exc_info=True)
        
        return obj_response
    
    def crear_respuesta_error(
        self,
        obj_request: TRequest,
        response_class: Type[TResponse],
        error: Exception,
        dic_variables_attr: str = None
    ) -> TResponse:
        """
        Crea respuesta de error estandarizada.
        
        Args:
            obj_request: Request command original
            response_class: Clase de respuesta a instanciar
            error: Excepción que causó el error
            dic_variables_attr: Atributo a excluir del model_dump
            
        Returns:
            Respuesta de error configurada
        """
        try:
            # Determinar qué excluir
            exclude_attrs = self._get_exclude_attrs_for_model_dump(obj_request, dic_variables_attr)
            
            # Crear respuesta
            obj_response = response_class(
                **obj_request.model_dump(exclude=exclude_attrs)
            )
            
            # Llenar header
            obj_response.add_llenar_res_header(obj_request)
            
            # Establecer error
            obj_response.add_establecer_codigo_error(
                str_codigo="500",
                str_mensaje="Error interno durante procesamiento",
                str_info_adicional=str(error)
            )
            
            self._logger.error(
                f"Error procesando request: {error}",
                exc_info=True
            )
            
            return obj_response
            
        except Exception as exc:
            self._logger.critical(
                f"Error crítico creando respuesta de error: {exc}",
                exc_info=True
            )
            raise
    
    # ========== Métodos helper para construcción de métricas de detección ==========
    # Estos métodos son compartidos por DeteccionFirmaManuscritaHandler y ValidacionCompletaOp1Handler
    
    def _crear_mapa_imagenes_por_pagina(self, lst_imagenes_con_detecciones: Optional[list]) -> dict:
        """
        Crea un mapa de num_pagina a str_imagen_base64.

        Args:
            lst_imagenes_con_detecciones: Lista de dicts con imagenes por pagina.

        Returns:
            dict: Diccionario que mapea num_pagina a str_imagen_base64.
        """
        mapa = {}
        if not lst_imagenes_con_detecciones:
            return mapa
        
        for imagen_dict in lst_imagenes_con_detecciones:
            if not isinstance(imagen_dict, dict):
                continue
            
            num_pagina = imagen_dict.get('int_pagina')
            str_base64 = imagen_dict.get('str_imagen_base64', '')
            
            if num_pagina:
                mapa[num_pagina] = str_base64
        
        return mapa
    
    def _crear_mapa_deteccion_a_firma(self, obj_resultado) -> dict:
        """
        Crea un mapa de deteccion_id a firma_id.

        Args:
            obj_resultado: Resultado del analisis con firmas agrupadas.

        Returns:
            dict: Diccionario que mapea deteccion_id a firma_id.
        """
        mapa = {}
        if not obj_resultado.dic_firmas_agrupadas:
            return mapa
        
        for str_firma_id, firma_data in obj_resultado.dic_firmas_agrupadas.items():
            lst_detecciones = firma_data.get('lst_detecciones', [])
            for deteccion in lst_detecciones:
                mapa[deteccion.str_id] = str_firma_id
        
        return mapa
    
    def _construir_lista_detecciones(
        self,
        obj_resultado,
        mapa_deteccion_a_firma: dict,
        mapa_imagenes_por_pagina: dict
    ) -> list:
        """
        Construye la lista de detecciones SIN imagen repetida.
        Las imágenes se almacenan por separado en 'imagenes_por_pagina'.

        Args:
            obj_resultado: Resultado del analisis.
            mapa_deteccion_a_firma: Mapa de deteccion ID a firma ID.
            mapa_imagenes_por_pagina: Mapa de pagina a imagen base64.

        Returns:
            list: Lista de diccionarios con informacion de cada deteccion SIN str_base64_imagen.
        """
        return [
            {
                "str_firma_id": mapa_deteccion_a_firma.get(det.str_id, det.str_id),
                "flt_x1": det.flt_x1,
                "flt_y1": det.flt_y1,
                "flt_x2": det.flt_x2,
                "flt_y2": det.flt_y2,
                "flt_confianza": det.flt_confianza,
                "int_pagina": det.int_pagina
            }
            for det in obj_resultado.lst_detecciones
        ]
    
    def _agregar_firmas_agrupadas(self, dic_metricas: dict, obj_resultado) -> None:
        """
        Agrega informacion de firmas agrupadas al diccionario de metricas.

        Args:
            dic_metricas: Diccionario de metricas (se modifica in-place).
            obj_resultado: Resultado del analisis.
        """
        if obj_resultado.int_total_firmas_distintas <= 0:
            return
        
        dic_resumen = obj_resultado.get_resumen_firmas_distintas()
        if not dic_resumen or "lst_firmas" not in dic_resumen:
            return
        
        grupos_optimizados = [
            {
                'str_firma_id': firma['str_firma_id'],
                'int_apariciones': firma['int_apariciones'],
                'int_pagina': firma['int_pagina']
            }
            for firma in dic_resumen['lst_firmas']
        ]
        
        dic_metricas['firmas_agrupadas'] = {
            'total_grupos': dic_resumen['int_total_firmas_distintas'],
            'total_detecciones': dic_resumen['int_total_detecciones'],
            'ratio_repeticion': round(dic_resumen['flt_ratio_repeticion'], 2),
            'grupos': grupos_optimizados
        }
    
    def _construir_metricas_deteccion(self, obj_resultado, lst_imagenes_con_detecciones: Optional[list] = None) -> dict:
        """
        Construye el diccionario de metricas consolidadas con imagenes SEPARADAS por página.
        Las imágenes NO se duplican en cada detección, sino que se almacenan una vez por página.

        Args:
            obj_resultado: Resultado del analisis con detecciones.
            lst_imagenes_con_detecciones: Lista de imagenes Base64 con detecciones dibujadas (una por pagina).

        Returns:
            dict: Diccionario con detecciones (SIN str_base64_imagen duplicado) e imagenes_por_pagina separadas.
        """
        # Crear mapas auxiliares
        mapa_imagenes_por_pagina = self._crear_mapa_imagenes_por_pagina(lst_imagenes_con_detecciones)
        mapa_deteccion_a_firma = self._crear_mapa_deteccion_a_firma(obj_resultado)
        
        # Construir métricas base
        dic_metricas = {
            "detecciones": self._construir_lista_detecciones(
                obj_resultado,
                mapa_deteccion_a_firma,
                mapa_imagenes_por_pagina
            )
        }

        # Agregar imágenes por página SEPARADAS (no duplicadas en cada detección)
        if mapa_imagenes_por_pagina:
            dic_metricas["imagenes_por_pagina"] = [
                {
                    "int_pagina": pagina,
                    "str_imagen_base64": imagen_base64
                }
                for pagina, imagen_base64 in sorted(mapa_imagenes_por_pagina.items())
            ]

        # Agregar firmas agrupadas si existen
        self._agregar_firmas_agrupadas(dic_metricas, obj_resultado)

        # Agregar metadatos del procesamiento
        if obj_resultado.dic_metadatos:
            dic_metricas['metadatos'] = obj_resultado.dic_metadatos

        return dic_metricas

    @abstractmethod
    async def handle(self, obj_request: TRequest) -> TResponse:
        """
        Procesa el request. Debe ser implementado por handlers concretos.
        
        Args:
            obj_request: Command con datos a procesar
            
        Returns:
            Response con resultado del procesamiento
        """
        pass
