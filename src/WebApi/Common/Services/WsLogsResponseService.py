"""
Servicio centralizado para preparar respuestas con configuración wsLogs.

Maneja la lógica de:
- Obtener configuración de wsLogs desde DI
- Decidir qué enviar a wsLogs vs HTTP
- Aplicar marcadores según configuración
"""

import logging
import base64
import io
from typing import Literal, Any
from fastapi import Request, status
from fastapi.responses import JSONResponse


class WsLogsResponseService:
    """
    Servicio centralizado para preparar respuestas con configuración wsLogs.
    
    Características:
    - Configuración centralizada desde ConfiguracionSistema
    - Manejo automático de deep copy cuando es necesario
    - Aplicación de marcadores por tipo de datos (imágenes/texto/ambos)
    - Logging consistente
    
    Elimina duplicación de:
    - _preparar_respuesta_con_*() × 6 funciones
    - _obtener_configuracion_wslogs() × 3 funciones
    - _reemplazar_*_con_marcador() × 3 funciones
    
    Uso:
        service = WsLogsResponseService(configuracion_sistema)
        return service.preparar_respuesta(resultado_dict, request, "imagenes")
    """
    
    def __init__(self, configuracion_sistema):
        """
        Inicializa el servicio con configuración del sistema.
        
        Args:
            configuracion_sistema: Instancia de ConfiguracionSistema
        """
        self._config = configuracion_sistema
        self._logger = logging.getLogger(__name__)
    
    def preparar_respuesta(
        self,
        resultado_dict: dict,
        request: Request,
        tipo_datos: Literal["imagenes", "texto", "ambos"]
    ) -> JSONResponse:
        """
        Prepara respuesta considerando configuración wsLogs.
        
        wsLogs recibe datos completos si está configurado para guardarlos.
        HTTP recibe datos con marcadores según configuración.
        
        Args:
            resultado_dict: Diccionario con resultado serializado
            request: Request de FastAPI
            tipo_datos: Tipo de datos sensibles ("imagenes", "texto", "ambos")
            
        Returns:
            JSONResponse configurada correctamente
        """
        # Determinar configuración
        bln_guardar_imagenes = self._debe_guardar_imagenes()
        bln_guardar_texto = self._debe_guardar_texto()
        
        # Log de configuración SIEMPRE visible para debugging
        self._logger.debug(
            f"[WsLogsService] Preparando respuesta: tipo_datos={tipo_datos}, "
            f"guardar_imagenes={bln_guardar_imagenes}, guardar_texto={bln_guardar_texto}"
        )
        
        # Pre-extraer imágenes originales del documento ANTES de reemplazar con marcadores
        # para dic_datos_entrenamiento (independiente de WSLOGS_SAVE_IMAGE_BASE64_ENABLED)
        if self._config.obj_infraestructura.bln_dataset_training_enabled:
            request.state.lst_imagenes_entrenamiento = self._rasterizar_documento_original_a_png(request)
        
        # Decidir estrategia según tipo de datos y configuración
        if tipo_datos == "imagenes":
            json_response = self._preparar_con_imagenes(
                resultado_dict, 
                request, 
                bln_guardar_imagenes
            )
        elif tipo_datos == "texto":
            json_response = self._preparar_con_texto(
                resultado_dict, 
                request, 
                bln_guardar_texto
            )
        else:  # "ambos"
            json_response = self._preparar_con_ambos(
                resultado_dict,
                request,
                bln_guardar_imagenes,
                bln_guardar_texto
            )
        
        # Inyectar dic_datos_entrenamiento en wsLogs si está habilitado
        self._inyectar_datos_entrenamiento(request)
        
        return json_response
    
    def _debe_guardar_imagenes(self) -> bool:
        """Determina si debe guardar imágenes en wsLogs"""
        return self._config.obj_infraestructura.bln_wslogs_save_image_base64
    
    def _debe_guardar_texto(self) -> bool:
        """Determina si debe guardar texto completo en wsLogs"""
        return self._config.obj_infraestructura.bln_wslogs_save_texto_ocr
    
    def _inyectar_datos_entrenamiento(self, request: Request) -> None:
        """
        Inyecta dic_datos_entrenamiento en wsLogs si DATASET_TRAINING_ENABLED=true.
        
        Contiene str_tipo_documento y lst_imagenes_paginas (las imágenes rasterizadas
        que la IA procesó, con dimensiones). Solo aparece en wsLogs, nunca en HTTP.
        """
        if not self._config.obj_infraestructura.bln_dataset_training_enabled:
            return
        
        command = getattr(request.state, 'request_command', None)
        if not command:
            return
        
        _, str_tipo_documento, _ = self._extraer_base64_del_command(command)
        
        wslogs_response = getattr(request.state, 'pydantic_response', None)
        if not wslogs_response or not isinstance(wslogs_response, dict):
            return
        
        lst_imagenes = getattr(request.state, 'lst_imagenes_entrenamiento', [])
        
        wslogs_response["dic_datos_entrenamiento"] = {
            "str_tipo_documento": str_tipo_documento,
            "lst_imagenes_paginas": lst_imagenes,
        }
        self._logger.debug(
            f"[WsLogsService] dic_datos_entrenamiento inyectado ({len(lst_imagenes)} imgs)"
        )
    
    def _extraer_base64_del_command(self, command) -> tuple:
        """Extrae base64, tipo y nombre del command según el endpoint."""
        # EP1 - Detección de firmas
        if hasattr(command, 'dic_variables_deteccion'):
            vars_det = command.dic_variables_deteccion
            return (
                getattr(vars_det, 'str_documento_base64', None),
                getattr(vars_det, 'str_tipo_documento', None),
                getattr(vars_det, 'str_nombre_archivo', None)
            )
        
        # EP2 - Validación OCR
        if hasattr(command, 'dic_variables_ocr') and not hasattr(command, 'dic_variables_validacion'):
            vars_ocr = command.dic_variables_ocr
            return (
                getattr(vars_ocr, 'str_documento_base64', None),
                getattr(vars_ocr, 'str_tipo_documento', None),
                getattr(vars_ocr, 'str_nombre_archivo', None)
            )
        
        # EP3 - Validación completa
        if hasattr(command, 'dic_variables_validacion'):
            vars_val = command.dic_variables_validacion
            if hasattr(vars_val, 'dic_documento'):
                dic_doc = vars_val.dic_documento
                return (
                    getattr(dic_doc, 'str_documento_base64', None),
                    getattr(dic_doc, 'str_tipo_documento', None),
                    getattr(dic_doc, 'str_nombre_archivo', None)
                )
            if hasattr(vars_val, 'str_documento_base64'):
                return (
                    getattr(vars_val, 'str_documento_base64', None),
                    getattr(vars_val, 'str_tipo_documento', None),
                    getattr(vars_val, 'str_nombre_archivo', None)
                )
        
        return None, None, None
    
    # Tamaño de entrada YOLO11 para entrenamiento/inferencia (640px estándar)
    _INT_YOLO_TRAINING_SIZE = 640

    def _rasterizar_documento_original_a_png(self, request: Request) -> list:
        """
        Rasteriza el documento original a imágenes PNG para reentrenamiento YOLO11.
        
        - Imagen ORIGINAL sin bounding boxes ni preprocesamiento
        - PDFs rasterizados a 72 DPI (595×841 para A4, lado largo > 640px)
        - Imágenes escaladas a mínimo 640px en lado mayor si son menores
        - Formato PNG lossless optimizado (ligero para logs)
        
        Solo se ejecuta cuando DATASET_TRAINING_ENABLED=true.
        """
        command = getattr(request.state, 'request_command', None)
        if not command:
            return []
        
        str_base64, str_tipo_documento, _ = self._extraer_base64_del_command(command)
        if not str_base64 or not str_tipo_documento:
            return []
        
        try:
            bytes_documento = base64.b64decode(str_base64)
            str_tipo = str_tipo_documento.upper()
            
            if str_tipo == "PDF":
                return self._rasterizar_pdf_a_png(bytes_documento)
            elif str_tipo in ("JPEG", "JPG", "PNG"):
                return self._rasterizar_imagen_a_png(bytes_documento)
            else:
                self._logger.warning(f"[Training] Tipo documento no soportado para rasterización: {str_tipo}")
                return []
        except Exception as ex:
            self._logger.warning(f"[Training] Error rasterizando documento original: {ex}")
            return []
    
    def _rasterizar_pdf_a_png(self, bytes_documento: bytes) -> list:
        """Rasteriza cada página de un PDF a PNG 72 DPI (defecto PyMuPDF) para entrenamiento YOLO11."""
        import fitz
        from PIL import Image
        lst_resultado = []
        try:
            with fitz.open(stream=bytes_documento, filetype="pdf") as doc:
                for int_idx in range(len(doc)):
                    pagina = doc[int_idx]
                    pixmap = pagina.get_pixmap(alpha=False)
                    img = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
                    buffer = io.BytesIO()
                    img.save(buffer, format="PNG", optimize=True)
                    str_png_base64 = base64.b64encode(buffer.getvalue()).decode("utf-8")
                    lst_resultado.append({
                        "int_pagina": int_idx + 1,
                        "str_imagen_base64": str_png_base64,
                        "int_ancho_imagen": img.width,
                        "int_alto_imagen": img.height,
                    })
                    img.close()
                    buffer.close()
        except Exception as ex:
            self._logger.warning("[Training] Error rasterizando PDF a PNG: %s", ex)
            return []
        self._logger.debug(
            "[Training] PDF rasterizado a 72 DPI como PNG base64 (%d páginas)",
            len(lst_resultado)
        )
        return lst_resultado
    
    def _rasterizar_imagen_a_png(self, bytes_documento: bytes) -> list:
        """Convierte una imagen JPEG/PNG a PNG para entrenamiento YOLO11.
        
        Si la imagen es menor a 640px en su lado mayor, se escala 
        proporcionalmente con LANCZOS para alcanzar el mínimo de entrenamiento.
        """
        from PIL import Image
        try:
            img = Image.open(io.BytesIO(bytes_documento))
            if img.mode != "RGB":
                img = img.convert("RGB")
            # Escalar si el lado mayor es menor al mínimo para entrenamiento
            long_side = max(img.width, img.height)
            if long_side < self._INT_YOLO_TRAINING_SIZE:
                scale = self._INT_YOLO_TRAINING_SIZE / long_side
                new_w = int(img.width * scale)
                new_h = int(img.height * scale)
                img = img.resize((new_w, new_h), Image.LANCZOS)
            buffer = io.BytesIO()
            img.save(buffer, format="PNG", optimize=True)
            str_png_base64 = base64.b64encode(buffer.getvalue()).decode("utf-8")
            lst_resultado = [{
                "int_pagina": 1,
                "str_imagen_base64": str_png_base64,
                "int_ancho_imagen": img.width,
                "int_alto_imagen": img.height,
            }]
            img.close()
            buffer.close()
        except Exception as ex:
            self._logger.warning("[Training] Error guardando imagen como PNG: %s", ex)
            return []
        self._logger.debug(
            "[Training] Imagen guardada como PNG base64 (%dx%d, %d bytes)",
            lst_resultado[0]['int_ancho_imagen'],
            lst_resultado[0]['int_alto_imagen'],
            len(lst_resultado[0]['str_imagen_base64'])
        )
        return lst_resultado
    

    
    def _preparar_con_imagenes(
        self,
        resultado_dict: dict,
        request: Request,
        bln_guardar: bool
    ) -> JSONResponse:
        """Prepara respuesta con datos de imágenes"""
        # HTTP SIEMPRE recibe marcadores
        resultado_http = self._crear_copia_ligera_para_marcadores(resultado_dict)
        self._reemplazar_imagenes_con_marcador(resultado_http)
        
        if bln_guardar:
            # wsLogs recibe original con imágenes completas
            request.state.pydantic_response = resultado_dict
            self._logger.debug(
                "[WsLogsService] wsLogs: Imágenes completas | HTTP: Marcadores [img_en_wsLogs]"
            )
        else:
            # wsLogs también recibe marcadores
            request.state.pydantic_response = resultado_http
            self._logger.debug(
                "[WsLogsService] wsLogs y HTTP: Ambos con marcadores [img_en_wsLogs]"
            )
        
        return self._crear_json_response(resultado_http)
    
    def _preparar_con_texto(
        self,
        resultado_dict: dict,
        request: Request,
        bln_guardar: bool
    ) -> JSONResponse:
        """Prepara respuesta con datos de texto OCR"""
        # HTTP SIEMPRE recibe marcadores
        resultado_http = self._crear_copia_ligera_para_marcadores(resultado_dict)
        self._reemplazar_texto_con_marcador(resultado_http)
        
        if bln_guardar:
            # wsLogs recibe original con texto completo
            request.state.pydantic_response = resultado_dict
            self._logger.debug(
                "[WsLogsService] wsLogs: Texto completo | HTTP: Marcador [texto_completo_en_wsLogs: N caracteres]"
            )
        else:
            # wsLogs también recibe marcadores
            request.state.pydantic_response = resultado_http
            self._logger.debug(
                "[WsLogsService] wsLogs y HTTP: Ambos con marcadores [texto_completo_en_wsLogs: N caracteres]"
            )
        
        return self._crear_json_response(resultado_http)
    
    def _preparar_con_ambos(
        self,
        resultado_dict: dict,
        request: Request,
        bln_guardar_imagenes: bool,
        bln_guardar_texto: bool
    ) -> JSONResponse:
        """Prepara respuesta con datos de imágenes y texto"""
        # HTTP SIEMPRE recibe marcadores de imágenes y texto
        resultado_http = self._crear_copia_ligera_para_marcadores(resultado_dict)
        self._reemplazar_imagenes_con_marcador(resultado_http)
        self._reemplazar_texto_con_marcador(resultado_http)
        
        if bln_guardar_imagenes and bln_guardar_texto:
            # wsLogs recibe TODO completo (imágenes + texto)
            request.state.pydantic_response = resultado_dict
            self._logger.debug(
                "[WsLogsService] wsLogs: Datos completos (img+txt) | HTTP: Marcadores [img_en_wsLogs] + [texto_completo_en_wsLogs]"
            )
        elif bln_guardar_imagenes:
            # wsLogs recibe imágenes completas pero texto con marcador
            resultado_wslogs = self._crear_copia_ligera_para_marcadores(resultado_dict)
            self._reemplazar_texto_con_marcador(resultado_wslogs)
            request.state.pydantic_response = resultado_wslogs
            self._logger.debug(
                "[WsLogsService] wsLogs: Imágenes completas + texto marcador | HTTP: Ambos marcadores"
            )
        elif bln_guardar_texto:
            # wsLogs recibe texto completo pero imágenes con marcador
            resultado_wslogs = self._crear_copia_ligera_para_marcadores(resultado_dict)
            self._reemplazar_imagenes_con_marcador(resultado_wslogs)
            request.state.pydantic_response = resultado_wslogs
            self._logger.debug(
                "[WsLogsService] wsLogs: Texto completo + imágenes marcador | HTTP: Ambos marcadores"
            )
        else:
            # wsLogs también recibe marcadores en ambos
            request.state.pydantic_response = resultado_http
            self._logger.debug(
                "[WsLogsService] wsLogs y HTTP: Ambos con marcadores [img_en_wsLogs] + [texto_completo_en_wsLogs]"
            )
        
        return self._crear_json_response(resultado_http)
    
    def _crear_copia_ligera_para_marcadores(self, resultado_dict: dict) -> dict:
        """
        Crea una copia eficiente del resultado para aplicar marcadores.
        
        Solo copia superficialmente las sub-estructuras que serán modificadas
        (listas de detecciones/imágenes y dict OCR). Las cadenas base64 grandes
        NO se copian — se referencian hasta que el marcador las reemplaza.
        
        Args:
            resultado_dict: Diccionario original con resultado serializado
            
        Returns:
            dict: Copia ligera segura para aplicar marcadores sin afectar el original
        """
        # Copia superficial del nivel superior
        resultado = dict(resultado_dict)
        
        # Copiar superficialmente las métricas que contienen fields base64
        for str_key in ('dic_metricas_firmas', 'dic_metricas_deteccion', 'dic_metricas'):
            if str_key in resultado and resultado[str_key]:
                metricas = dict(resultado[str_key])
                resultado[str_key] = metricas
                # Copiar las listas cuyos items tendrán su campo base64 reemplazado
                for str_lista_key in ('imagenes_por_pagina', 'detecciones', 'lst_detecciones_con_imagenes'):
                    if str_lista_key in metricas and metricas[str_lista_key]:
                        metricas[str_lista_key] = [dict(item) for item in metricas[str_lista_key]]
        
        # Copiar superficialmente métricas OCR (contiene str_texto_completo)
        if 'dic_metricas_ocr' in resultado and resultado['dic_metricas_ocr']:
            resultado['dic_metricas_ocr'] = dict(resultado['dic_metricas_ocr'])
        
        return resultado
    
    def _reemplazar_imagenes_con_marcador(self, data: dict) -> None:
        """
        Reemplaza imágenes Base64 con marcadores en el diccionario.
        
        Busca en múltiples ubicaciones comunes:
        - dic_metricas_firmas.imagenes_por_pagina[].str_imagen_base64 (ValidacionCompletaOp1)
        - dic_metricas_deteccion.imagenes_por_pagina[].str_imagen_base64 (DeteccionFirmaManuscrita)
        - dic_metricas_firmas.detecciones[].str_base64_imagen
        - dic_metricas_deteccion.detecciones[].str_base64_imagen
        """
        # Buscar en métricas de firmas (ValidacionCompletaOp1)
        if 'dic_metricas_firmas' in data and data['dic_metricas_firmas']:
            self._aplicar_marcadores_a_metricas(data['dic_metricas_firmas'])
        
        # Buscar en métricas de detección (DeteccionFirmaManuscrita)
        if 'dic_metricas_deteccion' in data and data['dic_metricas_deteccion']:
            self._aplicar_marcadores_a_metricas(data['dic_metricas_deteccion'])
        
        # Buscar en métricas generales (por si acaso)
        if 'dic_metricas' in data and data['dic_metricas']:
            self._aplicar_marcadores_a_metricas(data['dic_metricas'])
    
    def _aplicar_marcadores_a_metricas(self, metricas: dict) -> None:
        """
        Aplica marcadores de imágenes a una estructura de métricas.
        
        Args:
            metricas: Diccionario de métricas que puede contener detecciones e imagenes_por_pagina
        """
        self._marcar_lista(metricas.get('imagenes_por_pagina'), 'str_imagen_base64')
        self._marcar_lista(metricas.get('detecciones'), 'str_base64_imagen')
        self._marcar_lista(metricas.get('lst_detecciones_con_imagenes'), 'str_imagen_base64')
    
    @staticmethod
    def _marcar_lista(lst_items: list, str_campo: str) -> None:
        """Reemplaza un campo base64 con marcador de longitud en cada item de la lista."""
        if not lst_items:
            return
        for item in lst_items:
            str_valor = item.get(str_campo)
            if str_valor:
                item[str_campo] = f"[img_en_wsLogs: {len(str_valor)} bytes]"
    
    def _reemplazar_texto_con_marcador(self, data: dict) -> None:
        """
        Reemplaza texto completo OCR con marcadores en el diccionario.
        
        Busca en múltiples ubicaciones comunes:
        - dic_metricas_ocr.str_texto_completo
        - dic_metricas_ocr.str_texto_completo
        """
        # Buscar en métricas OCR (ValidacionOCR, ValidacionCompletaOp1)
        if 'dic_metricas_ocr' in data and data['dic_metricas_ocr']:
            metricas_ocr = data['dic_metricas_ocr']
            
            if 'str_texto_completo' in metricas_ocr and metricas_ocr['str_texto_completo']:
                int_longitud = len(metricas_ocr['str_texto_completo'])
                metricas_ocr['str_texto_completo'] = (
                    f"[texto_completo_en_wsLogs: {int_longitud} caracteres]"
                )
    
    def _crear_json_response(self, content: Any) -> JSONResponse:
        """Crea JSONResponse estandarizada"""
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=content,
            media_type="application/json"
        )
