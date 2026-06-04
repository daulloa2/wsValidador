"""
Servicio de logging centralizado con MongoDB (wsLogs) y fallback a archivos TXT.

Envia logs a MongoDB via microservicio HTTP. Si falla, guarda en archivos locales.
Fire-and-forget: no bloquea operaciones principales.
"""

import json
import traceback
import re
import httpx
import logging
from typing import Any, Dict, Optional
from datetime import datetime, timezone
import asyncio
from os import getenv

# OpenTelemetry para obtener Trace ID
from opentelemetry import trace

from src.Domain.Ports.ILogsService import ILogsService
from src.Domain.Exceptions import ErrorServicioExterno
from src.Infrastructure.Config import get_obtener_configuracion_infraestructura
from src.Infrastructure.Services.FileLogService import FileLogService

# Constantes
CONTENT_TYPE_JSON = "application/json"


class WsLogsService(ILogsService):
    """
    Servicio de logging centralizado: MongoDB (primario) con fallback a TXT (solo si falla).
    
    Responsabilidades:
    - Enviar logs a wsLogs (MongoDB) via HTTP
    - Fallback automatico a FileLogService si wsLogs no disponible
    - Fire-and-forget: envio asincrono sin bloquear requests
    - Ocultar campos base64 en logs de solicitud
    """

    # Set para mantener referencias de tasks en background
    _background_tasks: set = set()

    def __init__(self, database_name: str = "wsValidadorDocumentosIA"):
        """Inicializa servicio de logs con conexion a wsLogs.

        Args:
            database_name: Nombre de la base de datos MongoDB
        """
        self._database_name = database_name
        self._logger = logging.getLogger(__name__)
        self._is_closing = False

        # Configuracion HTTP Client desde ConfiguracionInfraestructura
        config = get_obtener_configuracion_infraestructura()
        self._enabled = config.bln_ws_logs_enabled
        self._base_url = config.str_ws_logs_url
        self._timeout = config.int_ws_logs_timeout_seconds
        self._auth_header = config.str_ws_logs_auth
        self._verify_ssl = config.bln_ws_logs_verify_ssl
        self._save_images_base64 = config.bln_wslogs_save_image_base64
        
        if self._enabled:
            self._logger.info(" ======= wsLogs habilitado ==========")
        else:
            self._logger.warning(" ======= wsLogs deshabilitado ==========")

        # Cliente HTTP (lazy initialization)
        self._http_client: Optional[httpx.AsyncClient] = None
    
    @classmethod
    def _create_background_task(cls, coro):
        """
        Crea y rastrea una tarea en background para evitar garbage collection.
        
         FASE 2: Usa asyncio.shield para proteger la tarea de cancelación
        cuando el request principal termina.
        """
        # Crear tarea primero, luego aplicar shield
        task = asyncio.create_task(coro)
        # Shield protege la tarea incluso si el request padre se cancela
        shielded_task = asyncio.shield(task)
        cls._background_tasks.add(task)
        task.add_done_callback(cls._background_tasks.discard)
        return shielded_task
    
    # ==========================================================================
    # ILogsService Interface Implementation
    # ==========================================================================
    
    async def add_save_header_logs(
        self,
        obj_transaction: Any,
        str_operacion: str,
        str_metodo: str,
        str_clase: str
    ) -> None:
        """
        Guarda log de SOLICITUD (entrada).

        Args:
            obj_transaction: Header/ResComun COMPLETO ya construido
            str_operacion: Nombre de la operacion (ej: DETECCION_FIRMA)
            str_metodo: Nombre del metodo (ej: POST, deteccion_firma)
            str_clase: Nombre de la clase (ej: DeteccionController)
        """
        # Fire-and-forget: No bloquear la ejecución principal
        # Si wsLogs está deshabilitado, _send_logs_to_services guardará en TXT local
        self._create_background_task(
            self._armar_objeto(
                str_tipo="SOLICITUD",
                obj_transaccion=obj_transaction,
                str_operacion=str_operacion,
                str_metodo=str_metodo,
                str_clase=str_clase,
                str_tipo_error="",
                str_error=""
            )
        )
    
    @staticmethod
    def _sanitize_response_text(text: str, max_length: int = 100) -> str:
        """
        Sanitiza texto de respuestas HTTP antes de loguear.

        Args:
            text (str): Texto a sanitizar.
            max_length (int): Longitud maxima.

        Returns:
            str: Texto sanitizado.
        """
        if not text:
            return ""
        
        # Remover JWT tokens
        text = re.sub(
            r'eyJ[A-Za-z0-9-_=]+\.eyJ[A-Za-z0-9-_=]+\.?[A-Za-z0-9-_.+/=]*',
            '[JWT_REDACTED]',
            text
        )
        
        # Remover API keys (32+ caracteres alfanuméricos)
        text = re.sub(r'\b[A-Za-z0-9]{32,}\b', '[KEY_REDACTED]', text)
        
        # Limitar longitud
        return text[:max_length]
    
    async def add_save_response_logs(
        self,
        obj_transaction: Any,
        str_operacion: str,
        str_metodo: str,
        str_clase: str
    ) -> None:
        """
        Guarda log de RESPUESTA (salida).

        Args:
            obj_transaction: Header/ResComun COMPLETO ya construido
            str_operacion: Nombre de la operacion
            str_metodo: Nombre del metodo
            str_clase: Nombre de la clase
        """
        # Fire-and-forget: No bloquear la ejecución principal
        # Si wsLogs está deshabilitado, _send_logs_to_services guardará en TXT local
        self._create_background_task(
            self._armar_objeto(
                str_tipo="RESPUESTA",
                obj_transaccion=obj_transaction,
                str_operacion=str_operacion,
                str_metodo=str_metodo,
                str_clase=str_clase,
                str_tipo_error="",
                str_error=""
            )
        )
    
    async def add_save_exception_logs(
        self,
        obj_transaction: Any,
        str_operacion: str,
        str_metodo: str,
        str_clase: str,
        obj_error: Exception
    ) -> None:
        """
        Guarda log de EXCEPCION.

        Args:
            obj_transaction: Header/ResComun COMPLETO ya construido
            str_operacion: Nombre de la operacion
            str_metodo: Nombre del metodo
            str_clase: Nombre de la clase
            obj_error: Excepcion capturada
        """
        str_error_detalle = self._remover_saltos_linea(
            f"{str(obj_error)}\n{traceback.format_exc()}"
        )
        
        # Fire-and-forget: No bloquear la ejecución principal
        # Si wsLogs está deshabilitado, _send_logs_to_services guardará en TXT local
        self._create_background_task(
            self._armar_objeto(
                str_tipo="RESPUESTA",
                obj_transaccion=obj_transaction,
                str_operacion=str_operacion,
                str_metodo=str_metodo,
                str_clase=str_clase,
                str_tipo_error="CODE",
                str_error=str_error_detalle
            )
        )
    
    def _extract_header_fields_from_transaction(self, obj_transaction: Any) -> Dict[str, Any]:
        """Extrae campos de Header desde cualquier tipo de transacción."""
        from src.Application.Common.ISO20022.Header import Header
        from src.Application.Common.ISO20022.ResComun import ResComun
        
        header_fields = [
            'str_id_transaccion', 'str_login', 'str_nemonico_canal',
            'str_id_sistema', 'str_ente', 'str_app', 'str_id_servicio',
            'str_ip_dispositivo', 'str_identificador'
        ]
        
        # Convertir a dict según el tipo
        if isinstance(obj_transaction, (Header, ResComun)):
            source = {f: getattr(obj_transaction, f, None) for f in header_fields if hasattr(obj_transaction, f)}
        elif hasattr(obj_transaction, 'model_dump'):
            dic = obj_transaction.model_dump(mode='json')
            source = {f: dic.get(f) for f in header_fields if f in dic}
        elif isinstance(obj_transaction, dict):
            source = {f: obj_transaction.get(f) for f in header_fields if f in obj_transaction}
        else:
            source = {}
        
        return source
    
    def _convert_transaction_to_dict(self, obj_transaction: Any) -> Dict[str, Any]:
        """Convierte obj_transaction a diccionario.
        
        Args:
            obj_transaction: Header, ResComun, dict u otro objeto
            
        Returns:
            Dict con los campos de la transacción
        """
        from src.Application.Common.ISO20022.ResComun import ResComun
        from src.Application.Common.ISO20022.Header import Header
        
        if isinstance(obj_transaction, dict):
            return obj_transaction
        
        if isinstance(obj_transaction, (ResComun, Header)):
            return obj_transaction.model_dump(mode='json', exclude_none=False)
        
        # Fallback: extraer campos manualmente
        return self._extract_header_fields_from_transaction(obj_transaction)
    
    def _ensure_http_error_fields(
        self, 
        res_dict: Dict[str, Any], 
        str_error_detalle: str,
        is_from_audit: bool,
        str_clase: str,
        str_metodo: str
    ) -> None:
        """Asegura que el diccionario tenga todos los campos requeridos para errores HTTP.
        
        Args:
            res_dict: Diccionario a completar (se modifica in-place)
            str_error_detalle: Detalle del error
            is_from_audit: Si viene de AuditMiddleware (ya tiene campos completos)
            str_clase: Clase donde ocurrió el error
            str_metodo: Método donde ocurrió el error
        """
        # Campos requeridos siempre
        res_dict.setdefault('str_tipo_error', "HTTP")
        res_dict.setdefault('str_error', str_error_detalle)
        res_dict.setdefault('str_res_original_id_servicio', "HttpError")
        
        # Campos solo si NO viene de AuditMiddleware
        if not is_from_audit:
            res_dict.setdefault('str_res_codigo', "500")
            res_dict.setdefault('str_res_mensaje', "Error HTTP")
            res_dict.setdefault('str_res_info_adicional', f"Error en {str_clase}.{str_metodo}")
    
    async def add_save_http_error_logs(
        self,
        obj_transaction: Any,
        obj_error: Exception,
        str_metodo: str,
        str_clase: str
    ) -> None:
        """
        Guarda log de ERROR HTTP (coleccion errores_http en MongoDB).

        Args:
            obj_transaction: Header/ResComun o dict
            obj_error: Excepcion HTTP capturada
            str_metodo: Metodo HTTP (GET, POST, etc)
            str_clase: Clase donde ocurrio (ej: HttpService)
        """
        try:
            str_error_detalle = self._remover_saltos_linea(
                f"{str(obj_error)}\n{traceback.format_exc()}"
            )
            
            # Convertir a diccionario
            res_comun_dict = self._convert_transaction_to_dict(obj_transaction)
            
            # Completar campos de error HTTP
            is_from_audit = isinstance(obj_transaction, dict)
            self._ensure_http_error_fields(
                res_comun_dict, str_error_detalle, is_from_audit, str_clase, str_metodo
            )
            
            # Enviar como RESPUESTA con dict completo
            await self._armar_objeto(
                str_tipo="RESPUESTA",
                obj_transaccion=res_comun_dict,
                str_operacion="HttpError",
                str_metodo=str_metodo,
                str_clase=str_clase,
                str_tipo_error="HTTP",
                str_error=str_error_detalle
            )
        except Exception as ex:
            error_msg = f"WsLogsService.add_save_http_error_logs ERROR: {type(ex).__name__}: {str(ex)}"
            FileLogService.error(error_msg)
            self._logger.warning(error_msg)
    
    async def add_save_excepcion_database(
        self,
        obj_transaction: Any,
        obj_error: Exception,
        str_metodo: str,
        str_clase: str
    ) -> None:
        """
        Guarda log de ERROR de BASE DE DATOS.

        Args:
            obj_transaction: Header/ResComun COMPLETO ya construido
            obj_error: Excepcion de DB capturada
            str_metodo: Metodo donde ocurrio
            str_clase: Clase donde ocurrio
        """
        try:
            str_error_detalle = self._remover_saltos_linea(
                f"{str(obj_error)}\n{traceback.format_exc()}"
            )
            
            self._create_background_task(
                self._armar_objeto(
                    str_tipo="RESPUESTA",
                    obj_transaccion=obj_transaction,
                    str_operacion="RespuestaTransaccion",
                    str_metodo=str_metodo,
                    str_clase=str_clase,
                    str_tipo_error="DATABASE",
                    str_error=str_error_detalle
                )
            )
        except Exception as ex:
            self._logger.warning(f"WsLogsService.add_save_excepcion_database ERROR: {str(ex)}")
    
    # ==========================================================================
    # Core Logic - Armar y Enviar
    # ==========================================================================
    
    def _extract_transaction_id(self, obj_transaccion: Any) -> str:
        """Extrae el ID de transacción del objeto."""
        try:
            if hasattr(obj_transaccion, 'str_id_transaccion'):
                return getattr(obj_transaccion, 'str_id_transaccion', '') or ''
        except Exception:
            pass
        return ""
    
    def _serialize_transaction_to_dict(self, obj_transaccion: Any) -> dict:
        """Serializa la transacción a diccionario.
        
        El obj_transaccion puede ser:
        - Un dict completo (Header/ResComun + obj_request_body/obj_response_body)
        - Un objeto Pydantic (Header, ResComun)
        - Un dict simple
        """
        try:
            # Si ya es un dict, usarlo directamente (viene del AuditMiddleware)
            if isinstance(obj_transaccion, dict):
                return obj_transaccion.copy()
            
            # Si es un objeto Pydantic, serializarlo
            if hasattr(obj_transaccion, 'model_dump'):
                return obj_transaccion.model_dump(mode='json')
            if hasattr(obj_transaccion, 'dict'):
                return obj_transaccion.dict()
            if hasattr(obj_transaccion, '__dict__'):
                return obj_transaccion.__dict__
                
            return obj_transaccion
        except Exception:
            return obj_transaccion if isinstance(obj_transaccion, dict) else {}
    
    def _add_error_fields_to_response(
        self, 
        dic_obj_transaccion: dict,
        str_tipo_error: str,
        str_error: str
    ) -> dict:
        """Agrega campos de error al ResComun en respuestas."""
        if 'str_tipo_error' not in dic_obj_transaccion or not dic_obj_transaccion.get('str_tipo_error'):
            dic_obj_transaccion['str_tipo_error'] = str_tipo_error
        if 'str_error' not in dic_obj_transaccion or not dic_obj_transaccion.get('str_error'):
            dic_obj_transaccion['str_error'] = str_error
        return dic_obj_transaccion
    
    def _build_wslogs_request(
        self,
        str_id_transaccion: str,
        str_tipo: str,
        dic_obj_transaccion: dict,
        str_clase: str,
        str_metodo: str,
        str_operacion: str,
        str_nombre_coleccion: str = ""
    ) -> dict:
        """Construye la solicitud completa para wsLogs."""
        # Obtener Trace ID para correlación
        trace_id = self._get_trace_id()
        
        return {
            # Campos de InfoLog
            "str_id_transaccion": f"{trace_id}_{str_id_transaccion}",  # Prefijo con trace_id
            "dtt_fecha": datetime.now(timezone.utc).isoformat(),
            "str_tipo": str_tipo,
            "str_webservice": self._database_name,
            "str_clase": str_clase,
            "str_metodo": str_metodo,
            "str_operacion": str_operacion,
            "obj_objeto": dic_obj_transaccion,
            
            # Campos adicionales de ReqAddLog
            "bln_save_log_txt": True,
            "str_nombre_bd": "",
            "str_nombre_coleccion": str_nombre_coleccion,  # Ahora puede especificarse explícitamente
            "str_nemonico_parametro": "",
            "str_tipo_parametro": "",
            "str_ip_cliente": "0.0.0.0",
            "str_host_cliente": "wsValidadorDocumentosIA",
            
            # Metadata de correlación
            "str_trace_id": trace_id,  # Campo adicional para correlación
            "str_span_id": self._get_span_id()
        }
    
    async def _send_logs_to_services(
        self,
        dic_solicitud: dict,
        str_tipo: str,
        str_clase: str,
        str_metodo: str,
        str_tipo_error: str,
        str_error: str
    ) -> None:
        """Envia logs a wsLogs. Si falla, guarda en TXT como fallback.
        
        Estrategia:
        1. Intenta enviar a wsLogs (MongoDB)
        2. Si falla o wsLogs deshabilitado -> guarda en FileLogService (TXT)
        3. NO guarda en ambos simultaneamente
        """
        if self._is_closing:
            return
        
        # Intentar enviar a wsLogs
        wslogs_success, wslogs_error = await self._try_send_to_wslogs(dic_solicitud)
        
        # FALLBACK: Solo guardar en TXT si wsLogs fallo
        if not wslogs_success:
            self._save_to_txt_fallback(
                dic_solicitud, str_tipo, str_clase, str_metodo, 
                str_tipo_error, str_error, wslogs_error
            )
    
    async def _try_send_to_wslogs(self, dic_solicitud: dict) -> tuple[bool, str | None]:
        """Intenta enviar a wsLogs. Retorna (success, error_message)."""
        if not self._enabled:
            return False, None
            
        try:
            await self._send_to_wslogs(dic_solicitud)
            return True, None
        except (httpx.ReadError, httpx.ReadTimeout, httpx.ConnectError, httpx.ConnectTimeout) as exc_http:
            if self._is_closing:
                return False, None
            error_msg = f"{type(exc_http).__name__}: {str(exc_http)[:100]}"
            self._logger.warning(f" wsLogs no disponible: {error_msg}")
            return False, error_msg
        except Exception as exc_general:
            error_msg = f"{type(exc_general).__name__}: {str(exc_general)[:100]}"
            self._logger.error(f" Error enviando a wsLogs: {error_msg}")
            return False, error_msg
    
    def _save_to_txt_fallback(
        self,
        dic_solicitud: dict,
        str_tipo: str,
        str_clase: str,
        str_metodo: str,
        str_tipo_error: str,
        str_error: str,
        wslogs_error: str | None
    ) -> None:
        """Guarda log en TXT SOLO cuando wsLogs falla (fallback).
        
        Formato: Linea resumen + JSON completo
        """
        try:
            from datetime import datetime
            import json
            
            # Extraer campos del objeto wsLogs
            str_id_transaccion = dic_solicitud.get('str_id_transaccion', 'N/A')
            str_operacion = dic_solicitud.get('str_operacion', str_metodo)
            str_nombre_coleccion = dic_solicitud.get('str_nombre_coleccion', '')
            obj_objeto = dic_solicitud.get('obj_objeto', {})
            
            # Fecha/hora de procesamiento
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]  # Milisegundos
            
            # ========== LÍNEA 1: RESUMEN ESTRUCTURADO ==========
            log_parts = [
                f"[{timestamp}]",
                f"[{str_tipo}]",
                "[FALLBACK]",  # Indicador de que es fallback
                f"{str_clase}.{str_metodo}",
                f"TxID={str_id_transaccion}",
                f"Op={str_operacion}"
            ]
            
            # Agregar colección si existe
            if str_nombre_coleccion:
                log_parts.append(f"Col={str_nombre_coleccion}")
            
            # Agregar información de error si existe
            if str_tipo_error:
                log_parts.append(f"ErrorType={str_tipo_error}")
                log_parts.append(f"ErrorMsg=\"{str_error[:200]}\"")
            
            # Agregar razon del fallback
            if wslogs_error:
                log_parts.append(f"WsLogsError=\"{wslogs_error}\"")
            else:
                log_parts.append("WsLogsStatus=DISABLED")
            
            # Extraer campos importantes del objeto para logging
            self._add_relevant_fields(log_parts, obj_objeto, str_tipo)
            
            # Unir línea de resumen
            summary_line = " | ".join(log_parts)
            
            # ========== LÍNEA 2: JSON COMPLETO (truncando base64) ==========
            obj_objeto_limpio = self._clean_base64_for_logging(obj_objeto)
            json_line = json.dumps(obj_objeto_limpio, ensure_ascii=False, default=str)
            
            # Construir log completo: RESUMEN + JSON
            full_log = f"{summary_line}\n{json_line}"
            
            # Guardar según nivel
            if str_tipo_error:
                FileLogService.error(full_log)
            else:
                FileLogService.information(full_log)
            
        except Exception as ex_file:
            self._logger.warning(
                f" CRÍTICO: No se pudo guardar log en TXT (FileLogService): {str(ex_file)}"
            )
    
    def _clean_base64_for_logging(self, obj: Any) -> Any:
        """Limpia campos base64 largos del objeto para logging."""
        if isinstance(obj, dict):
            cleaned = {}
            for key, value in obj.items():
                # Truncar campos base64 largos
                if isinstance(value, str) and len(value) > 100 and (
                    'base64' in key.lower() or 
                    key.startswith('str_documento') or
                    key.startswith('str_imagen')
                ):
                    cleaned[key] = f"[BASE64_TRUNCATED_{len(value)}_chars]"
                elif isinstance(value, (dict, list)):
                    cleaned[key] = self._clean_base64_for_logging(value)
                else:
                    cleaned[key] = value
            return cleaned
        elif isinstance(obj, list):
            return [self._clean_base64_for_logging(item) for item in obj]
        else:
            return obj
    
    def _add_relevant_fields(self, log_parts: list, obj_objeto: dict, str_tipo: str) -> None:
        """Agrega campos relevantes del objeto según el tipo de log."""
        if not isinstance(obj_objeto, dict):
            return
        
        # Campos comunes
        self._add_common_fields(log_parts, obj_objeto)
        
        # Campos específicos según tipo
        if str_tipo == "SOLICITUD":
            self._add_request_fields(log_parts, obj_objeto)
        elif str_tipo == "RESPUESTA":
            self._add_response_fields(log_parts, obj_objeto)
    
    def _add_common_fields(self, log_parts: list, obj_objeto: dict) -> None:
        """Agrega campos comunes a todos los logs."""
        if 'str_codigo' in obj_objeto:
            log_parts.append(f"Codigo={obj_objeto['str_codigo']}")
        if 'str_mensaje' in obj_objeto:
            msg = str(obj_objeto['str_mensaje']).replace('\n', ' ')[:100]
            log_parts.append(f"Mensaje=\"{msg}\"")
    
    def _add_request_fields(self, log_parts: list, obj_objeto: dict) -> None:
        """Agrega campos específicos de solicitudes."""
        if 'str_url' in obj_objeto:
            log_parts.append(f"URL={obj_objeto['str_url']}")
        if 'str_metodo' in obj_objeto:
            log_parts.append(f"HttpMethod={obj_objeto['str_metodo']}")
        
        # Headers y Body
        self._add_request_headers(log_parts, obj_objeto.get('obj_header', {}))
        self._add_request_body(log_parts, obj_objeto.get('obj_body', {}))
    
    def _add_request_headers(self, log_parts: list, headers: dict) -> None:
        """Agrega headers relevantes del request."""
        if not isinstance(headers, dict):
            return
        if 'content-type' in headers:
            log_parts.append(f"ContentType={headers['content-type']}")
        if 'user-agent' in headers:
            ua = str(headers['user-agent'])[:50]
            log_parts.append(f"UserAgent=\"{ua}\"")
    
    def _add_request_body(self, log_parts: list, body: dict) -> None:
        """Agrega campos relevantes del body (sin base64)."""
        if not isinstance(body, dict):
            return
        for key, value in body.items():
            if 'base64' not in key.lower() and not key.startswith('str_documento'):
                if isinstance(value, (str, int, float, bool)):
                    log_parts.append(f"{key}={value}")
    
    def _add_response_fields(self, log_parts: list, obj_objeto: dict) -> None:
        """Agrega campos específicos de respuestas."""
        # Resultados de detección
        if 'int_cantidad_firmas' in obj_objeto:
            log_parts.append(f"CantidadFirmas={obj_objeto['int_cantidad_firmas']}")
        if 'bln_tiene_firmas' in obj_objeto:
            log_parts.append(f"TieneFirmas={obj_objeto['bln_tiene_firmas']}")
        if 'int_cantidad_paginas' in obj_objeto:
            log_parts.append(f"Paginas={obj_objeto['int_cantidad_paginas']}")
        
        # Errores en respuesta
        if 'str_error_tipo' in obj_objeto:
            log_parts.append(f"ErrorTipo={obj_objeto['str_error_tipo']}")
        if 'str_error_detalle' in obj_objeto:
            detalle = str(obj_objeto['str_error_detalle'])[:150]
            log_parts.append(f"ErrorDetalle=\"{detalle}\"")
        
        # Listas de resultados
        if 'lst_imagenes_con_detecciones' in obj_objeto and isinstance(obj_objeto['lst_imagenes_con_detecciones'], list):
            log_parts.append(f"ImagenesConDetecciones={len(obj_objeto['lst_imagenes_con_detecciones'])}")
        if 'lst_detecciones' in obj_objeto and isinstance(obj_objeto['lst_detecciones'], list):
            log_parts.append(f"TotalDetecciones={len(obj_objeto['lst_detecciones'])}")

    async def _armar_objeto(
        self,
        str_tipo: str,
        obj_transaccion: Any,
        str_operacion: str,
        str_metodo: str,
        str_clase: str,
        str_tipo_error: str,
        str_error: str = ""
    ) -> None:
        """
        Arma el objeto de log y lo envía a wsLogs + FileLogService.
        
        IMPORTANTE: wsLogs espera obj_objeto = Header/ResComun DIRECTO
        NO enviar metadata wrapper. wsLogs hace:
          header = JsonSerializer.Deserialize<Header>((JsonElement)reqAddLog.obj_objeto)
        
        Por lo tanto, obj_objeto DEBE SER el diccionario del Header/ResComun directamente.
        
        Patrón Fire-and-Forget:

        - Python: asyncio.create_task(self._armar_objeto(...))
        
        Never Fails:
        - Wraps todo en try-catch
        - Fallback a print() si falla todo
        
        Args:
            str_tipo: "SOLICITUD" o "RESPUESTA"
            obj_transaccion: Objeto completo (Header, Command, Response, ResComun, dict)
            str_operacion: Nombre de la operación
            str_metodo: Método que ejecuta
            str_clase: Clase que ejecuta
            str_tipo_error: Tipo de error (CODE, DATABASE, vacío)
            str_error: Mensaje de error
        """
        try:
            # 1. Extraer ID de transacción
            str_id_transaccion = self._extract_transaction_id(obj_transaccion)
            
            # 2. Serializar transacción a diccionario
            dic_obj_transaccion = self._serialize_transaction_to_dict(obj_transaccion)
            
            # 3. Procesar campos base64 según el tipo de petición
            if isinstance(dic_obj_transaccion, dict):
                dic_obj_transaccion = self._procesar_campos_base64(
                    dic_obj_transaccion, str_tipo
                )
            
            # 4. Extraer ID de transacción del diccionario si no se encontró
            if not str_id_transaccion and isinstance(dic_obj_transaccion, dict):
                str_id_transaccion = dic_obj_transaccion.get('str_id_transaccion', '')
            
            # 5. Agregar campos de error en respuestas con error
            if str_tipo == "RESPUESTA" and str_tipo_error and isinstance(dic_obj_transaccion, dict):
                dic_obj_transaccion = self._add_error_fields_to_response(
                    dic_obj_transaccion, str_tipo_error, str_error
                )
            
            # 6. Construir solicitud para wsLogs
            # Para errores HTTP, especificar explícitamente la colección
            str_nombre_coleccion = "errores_http" if str_tipo_error == "HTTP" else ""
            dic_solicitud = self._build_wslogs_request(
                str_id_transaccion, str_tipo, dic_obj_transaccion,
                str_clase, str_metodo, str_operacion, str_nombre_coleccion
            )
            
            # 7. Enviar a servicios de logging (con fallback automático a TXT)
            await self._send_logs_to_services(
                dic_solicitud, str_tipo, str_clase, str_metodo, str_tipo_error, str_error
            )
        
        except Exception as ex:
            # Error crítico en preparación del log - guardar en TXT como último recurso
            error_msg = f"WsLogsService._armar_objeto ERROR: {type(ex).__name__}: {str(ex)}"
            FileLogService.error(error_msg)
            # NO re-lanzar - el servicio debe ser resiliente (Never Fails)
    
    def _procesar_campos_base64(self, dic_obj_transaccion: dict, str_tipo: str) -> dict:
        """Procesa campos base64 según tipo de petición y configuración."""
        if str_tipo == "SOLICITUD":
            # En SOLICITUDES: Ocultar base64 en todo el objeto (Header + Body)
            return self._ocultar_campos_base64(
                dic_obj_transaccion, 
                str_tipo="SOLICITUD"
            )
        
        if str_tipo == "RESPUESTA":
            # En RESPUESTAS: Procesar base64 según configuración
            # Siempre eliminar documento original si existe
            if 'str_documento_base64' in dic_obj_transaccion:
                del dic_obj_transaccion['str_documento_base64']
            
            # Procesar lst_imagenes_con_detecciones según WSLOGS_SAVE_IMAGE_BASE64_ENABLED
            if not self._save_images_base64:
                # Si está deshabilitado, reemplazar base64 con marcador
                return self._ocultar_campos_base64(
                    dic_obj_transaccion, 
                    str_tipo="RESPUESTA"
                )
            # Si está habilitado, mantener lst_imagenes_con_detecciones completas
        
        return dic_obj_transaccion

    # ==========================================================================
    # HTTP Client Management
    # ==========================================================================
    
    def _get_http_client(self) -> httpx.AsyncClient:
        """Obtiene o crea el cliente HTTP (lazy initialization)."""
        if self._http_client is None:
            # Timeout configurable desde .env (por defecto 15s)
            # Como es async/fire-and-forget, no bloquea la respuesta al usuario
            self._http_client = httpx.AsyncClient(
                base_url=self._base_url,
                timeout=httpx.Timeout(
                    connect=10.0,   # 10s para conectar (primera conexión + DNS + TLS puede tardar)
                    read=self._timeout,  # Timeout configurable desde WS_LOGS_TIMEOUT_SECONDS
                    write=10.0,     # 10s para escribir
                    pool=10.0       # 10s para pool
                ),
                limits=httpx.Limits(
                    max_connections=10,      # Máximo 10 conexiones simultáneas
                    max_keepalive_connections=5,  # Mantener 5 conexiones vivas
                    keepalive_expiry=30.0   # Expirar keep-alive tras 30s
                ),
                verify=self._verify_ssl,
                follow_redirects=False,  # No seguir redirects
                http2=False,  # Forzar HTTP/1.1 para compatibilidad
                transport=httpx.AsyncHTTPTransport(retries=0)  # Sin retries automáticos
            )
            self._logger.info(f"Cliente HTTP wsLogs creado - connect: 10s, read: {self._timeout}s, write: 10s")
        return self._http_client
    
    async def close(self):
        """Cierra el cliente HTTP y marca el servicio como cerrando."""
        self._is_closing = True  # Marcar que estamos cerrando para evitar nuevos logs
        
        # Esperar un momento para que tasks pendientes terminen
        await asyncio.sleep(0.1)
        
        if self._http_client:
            await self._http_client.aclose()
            self._http_client = None
    
    def _handle_connect_timeout_error(self, ex: Exception):
        """Maneja errores de timeout de conexión."""
        error_msg = (
            f"Timeout conectando a wsLogs (connect timeout: 10s): {self._base_url}\n"
            f"Verifica que wsLogs esté corriendo y accesible en la URL configurada\n"
            f"Detalle: {type(ex).__name__} - {str(ex) if str(ex) else 'Sin mensaje de error'}"
        )
        FileLogService.error(error_msg)
        raise ErrorServicioExterno(f"wsLogs connect timeout (10s): {self._base_url}") from ex

    def _handle_connect_error(self, ex: Exception):
        """Maneja errores de conexión."""
        raise ErrorServicioExterno(f"wsLogs connection error: {str(ex)}") from ex

    def _handle_unexpected_error(self, ex: Exception):
        """Maneja errores inesperados con logging detallado."""
        import traceback
        error_detail = (
            f"wsLogs unexpected error:\n"
            f"  Tipo: {type(ex).__name__}\n"
            f"  Mensaje: {str(ex) if str(ex) else 'Sin mensaje'}\n"
            f"  URL: {self._base_url}/ADD_LOG\n"
            f"  Traceback:\n{traceback.format_exc()}"
        )
        FileLogService.error(error_detail)
        error_msg = str(ex) if str(ex) else type(ex).__name__
        raise ErrorServicioExterno(f"wsLogs unexpected error: {error_msg}") from ex

    async def _send_to_wslogs(self, dic_solicitud: Dict[str, Any]) -> bool:
        """
        Envía log a wsLogs mediante HTTP POST.
        
        Args:
            dic_solicitud: Diccionario con estructura wsLogs
            
        Returns:
            bool: True si se envió correctamente
        """
        try:
            # Obtener cliente HTTP configurado
            client = self._get_http_client()
            
            # Headers con autenticación
            headers = {
                "Content-Type": CONTENT_TYPE_JSON,
                "Authorization-Mego": f"Auth-Mego {self._auth_header}", 
                "Accept": CONTENT_TYPE_JSON
            }
            
            # Debug: Log antes de intentar conectar (solo en primera petición)
            if not hasattr(self, '_first_request_logged'):
                self._first_request_logged = True
                if self._logger.isEnabledFor(logging.DEBUG):
                    self._logger.debug(f"Enviando primera petición a wsLogs: {self._base_url}/ADD_LOG (connect timeout: 10s, read timeout: {self._timeout}s)")
            
            response = await client.post(
                "/ADD_LOG",
                json=dic_solicitud,
                headers=headers
            )
            
            if response.status_code == 200:
                # Log de éxito solo en el primer envío exitoso
                if not hasattr(self, '_first_success_logged'):
                    self._first_success_logged = True
                    self._logger.info("wsLogs conectado correctamente")
                return True
            else:
                # SECURITY: Sanitizar response text antes de loguear
                sanitized_response = self._sanitize_response_text(response.text, 200)
                error_msg = f"wsLogs respondió con código {response.status_code}: {sanitized_response}"
                FileLogService.warning(error_msg)
                sanitized_short = self._sanitize_response_text(response.text, 100)
                raise ErrorServicioExterno(f"wsLogs HTTP {response.status_code}: {sanitized_short}")
        
        except httpx.ConnectTimeout as ex:
            self._handle_connect_timeout_error(ex)
            
        except httpx.ConnectError as ex:
            self._handle_connect_error(ex)
        
        except Exception as ex:
            self._handle_unexpected_error(ex)
    
    async def _send_http_error_to_wslogs(
        self,
        res_comun_dict: Dict[str, Any],
        obj_error: Exception,
        str_id_transaccion: str
    ) -> bool:
        """
        Envía error HTTP a wsLogs mediante el endpoint específico /ADD_HTTP_ERROR.
        
        Este endpoint llama directamente a GuardaErroresHttp(Object any, object excepcion, String str_id_transaccion)
        en lugar del flujo genérico GuardarNormal.
        
        Args:
            res_comun_dict: Diccionario ResComun con todos los campos
            obj_error: Excepción capturada
            str_id_transaccion: ID de la transacción
            
        Returns:
            bool: True si se envió correctamente
        """
        try:
            client = self._get_http_client()
            
            # Construir el payload específico para GuardaErroresHttp
            payload = {
                "any": res_comun_dict,  # Object any = ResComun completo
                "excepcion": {
                    "Message": str(obj_error),
                    "StackTrace": traceback.format_exc(),
                    "Type": type(obj_error).__name__
                },
                "str_id_transaccion": str_id_transaccion
            }
            
            
            headers = {
                "Content-Type": CONTENT_TYPE_JSON,
                "Authorization-Mego": f"Auth-Mego {self._auth_header}",
                "Accept": CONTENT_TYPE_JSON
            }
            
            response = await client.post(
                "/ADD_HTTP_ERROR",
                json=payload,
                headers=headers
            )
            
            if response.status_code == 200:
                return True
            else:
                sanitized_response = self._sanitize_response_text(response.text, 200)
                error_msg = f"wsLogs /ADD_HTTP_ERROR respondió con código {response.status_code}: {sanitized_response}"
                FileLogService.warning(error_msg)
                raise ErrorServicioExterno(f"wsLogs HTTP {response.status_code}")
                
        except httpx.ConnectTimeout as ex:
            error_msg = f"Timeout enviando error HTTP a wsLogs: {str(ex)}"
            FileLogService.error(error_msg)
            raise ErrorServicioExterno(f"wsLogs timeout: {str(ex)}") from ex
            
        except httpx.ConnectError as ex:
            error_msg = f"Error de conexión enviando error HTTP a wsLogs: {str(ex)}"
            FileLogService.error(error_msg)
            raise ErrorServicioExterno(f"wsLogs connection error: {str(ex)}") from ex
            
        except Exception as ex:
            import traceback
            error_detail = (
                f"Error inesperado enviando error HTTP a wsLogs:\n"
                f"  Tipo: {type(ex).__name__}\n"
                f"  Mensaje: {str(ex) if str(ex) else 'Sin mensaje'}\n"
                f"  URL: {self._base_url}/ADD_HTTP_ERROR\n"
                f"  Traceback:\n{traceback.format_exc()}"
            )
            FileLogService.error(error_detail)
            error_msg = str(ex) if str(ex) else type(ex).__name__
            raise ErrorServicioExterno(f"wsLogs error: {error_msg}") from ex
    
    # ==========================================================================
    # Utilities
    # ==========================================================================
    
    def _is_base64_field(self, key: str, value: Any) -> bool:
        """Verifica si un campo es base64 que debe ocultarse."""
        return isinstance(value, str) and len(value) > 100 and 'base64' in key.lower()
    
    def _hide_base64_value(self, value: str) -> str:
        """Oculta un valor base64 mostrando su longitud."""
        return f"[BASE64_OCULTO_{len(value)}_BYTES]"
    
    def _process_dict(self, obj: dict, str_tipo: str, parent_key: str) -> dict:
        """Procesa diccionario recursivamente."""
        resultado = {}
        for key, value in obj.items():
            if self._is_base64_field(key, value):
                resultado[key] = self._hide_base64_value(value)
            else:
                nuevo_parent = f"{parent_key}.{key}" if parent_key else key
                resultado[key] = self._ocultar_campos_base64(value, str_tipo, nuevo_parent)
        return resultado
    
    def _process_list(self, obj: list, str_tipo: str, parent_key: str) -> list:
        """Procesa lista recursivamente."""
        return [
            self._ocultar_campos_base64(item, str_tipo, f"{parent_key}[{i}]")
            for i, item in enumerate(obj)
        ]
    
    def _ocultar_campos_base64(self, obj: Any, str_tipo: str = "SOLICITUD", parent_key: str = "") -> Any:
        """
        Oculta campos base64 de forma GENÉRICA y RECURSIVA.
        
        Busca cualquier campo que:
        - Contenga "base64" en el nombre (case-insensitive)
        - Sea un string de más de 100 caracteres
        - Esté en una SOLICITUD (en RESPUESTAS se mantiene)
        
        Funciona con cualquier estructura:
        - str_documento_base64
        - str_imagen_base64
        - obj_archivo.str_contenido_base64
        - lst_documentos[0].str_base64
        
        Args:
            obj: Objeto a procesar (dict, list, o primitivo)
            str_tipo: "SOLICITUD" o "RESPUESTA"
            parent_key: Clave del padre (para logging)
            
        Returns:
            Objeto procesado con campos base64 ocultos
        """
        try:
            if isinstance(obj, dict):
                return self._process_dict(obj, str_tipo, parent_key)
            elif isinstance(obj, list):
                return self._process_list(obj, str_tipo, parent_key)
            else:
                return obj
        except Exception as ex:
            FileLogService.warning(f"Error ocultando campos base64: {str(ex)}")
            return obj
    
    @staticmethod
    def _remover_saltos_linea(texto: str) -> str:
        """
        Remueve saltos de línea del texto.
        
        """
        return texto.replace('\n', ' ').replace('\r', ' ')
    
    def _get_trace_id(self) -> str:
        """
        Obtiene el Trace ID actual de OpenTelemetry para correlación.
        
        Returns:
            Trace ID en formato hexadecimal (16 caracteres)
        """
        try:
            current_span = trace.get_current_span()
            if current_span and current_span.get_span_context().is_valid:
                trace_id_int = current_span.get_span_context().trace_id
                return format(trace_id_int, '032x')[:16]
            else:
                return datetime.now().strftime("%Y%m%d%H%M%S%f")[:16]
        except Exception:
            return datetime.now().strftime("%Y%m%d%H%M%S%f")[:16]
    
    def _get_span_id(self) -> str:
        """
        Obtiene el Span ID actual de OpenTelemetry.
        
        Returns:
            Span ID en formato hexadecimal (16 caracteres)
        """
        try:
            current_span = trace.get_current_span()
            if current_span and current_span.get_span_context().is_valid:
                span_id_int = current_span.get_span_context().span_id
                return format(span_id_int, '016x')
            else:
                return "0" * 16
        except Exception:
            return "0" * 16


# ==============================================================================
# Singleton Global
# ==============================================================================

_wslogs_service_instance = None


def get_wslogs_service() -> WsLogsService:
    """
    Obtiene la instancia global del servicio wsLogs (Singleton).

    Returns:
        WsLogsService: Servicio configurado
    """
    global _wslogs_service_instance
    if _wslogs_service_instance is None:
        _wslogs_service_instance = WsLogsService()
    return _wslogs_service_instance
