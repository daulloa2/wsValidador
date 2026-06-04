from typing import Dict, Any, Optional, Callable, List
import time
import uuid
import json
import logging
import asyncio
import os

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from opentelemetry import trace

from src.Infrastructure.Services import get_wslogs_service
from src.Infrastructure.Services.TramasLogService import TramasLogService
from src.Application.Common.Helpers.DateTimeHelper import now_local, format_iso
from src.Application.Common.Helpers.AuditHelper import get_trace_id_from_span, should_exclude_path
from src.Application.Common.ISO20022.Header import Header

class AuditMiddleware(BaseHTTPMiddleware):
    """Middleware para auditoria de peticiones HTTP.

    Captura informacion de peticiones y respuestas para su envio asincrono
    a un servicio de logs.
    
    OPTIMIZACIÓN: No bloquea el request principal. Envío de logs es fire-and-forget.
    Variables de entorno:
        - DISABLE_AUDIT_MIDDLEWARE=1 : Deshabilita el middleware completamente (debugging)
    """

    def __init__(self, app, excluded_paths: Optional[list] = None):
        """Inicializa el Middleware de auditoria.

        Args:
            app: Aplicacion FastAPI.
            excluded_paths (list, opcional): Rutas a excluir del logging.
        """
        super().__init__(app)
        self._logger = logging.getLogger(__name__)
        self._background_tasks: set = set()
        
        # Permitir deshabilitar temporalmente para debugging
        self._enabled = os.getenv("DISABLE_AUDIT_MIDDLEWARE") != "1"

        self.excluded_paths = excluded_paths or [
            "/health", "/metrics", "/docs", "/openapi.json", "/favicon.ico", "/static",
            "/status", "/debug", "/ping"
        ]

    def _get_trace_id(self) -> str:
        """Obtiene el Trace ID de OpenTelemetry para trazabilidad completa con Jaeger.
        
        Returns:
            str: Trace ID en formato hexadecimal (16 caracteres) o timestamp como fallback.
        """
        try:
            current_span = trace.get_current_span()
            
            if current_span and current_span.get_span_context().is_valid:
                trace_id_int = current_span.get_span_context().trace_id
                trace_id_hex = format(trace_id_int, '032x')[:16]
                return trace_id_hex
            else:
                # Fallback: generar timestamp
                from src.Application.Common.Helpers.DateTimeHelper import now_local
                return now_local().strftime("%Y%m%d%H%M%S%f")[:16]
        except Exception as e:
            self._logger.error(f"Error obteniendo trace_id: {str(e)}")
            from src.Application.Common.Helpers.DateTimeHelper import now_local
            return now_local().strftime("%Y%m%d%H%M%S%f")[:16]

    def _should_process_request(self, request: Request) -> bool:
        """Verifica si el request debe ser procesado por el middleware.
        
        Args:
            request: Request HTTP
            
        Returns:
            bool: True si debe procesarse, False si debe saltarse
        """
        if not self._enabled:
            return False
        
        if self._should_exclude_path(request.url.path):
            return False
        
        return True
    
    _MAX_AUDIT_BODY_SIZE = 10 * 1024 * 1024  # 10 MB max for audit capture

    async def _capture_request_body_raw(self, request: Request, request_info: Dict[str, Any]) -> None:
        """Captura el body del request SIN consumir el stream.
        
        Usa await request.body() que FastAPI cachea automáticamente,
        permitiendo que FastAPI lo lea después sin problemas.
        
        Args:
            request: Request HTTP
            request_info: Dict donde guardar la info (se modifica in-place)
        """
        try:
            # Verificar Content-Length antes de leer para evitar OOM en audit
            content_length = request.headers.get("content-length")
            if content_length and int(content_length) > self._MAX_AUDIT_BODY_SIZE:
                request_info['body'] = f"<body too large for audit: {content_length} bytes>"
                return

            # request.body() cachea automáticamente el contenido para reutilización
            body_bytes = await request.body()
            
            if not body_bytes:
                return
            
            try:
                body_str = body_bytes.decode('utf-8')
                body_data = json.loads(body_str)
                request_info['body'] = body_data
                if self._logger.isEnabledFor(logging.DEBUG):
                    self._logger.debug(f" Body capturado (JSON) para {request.url.path}")
            except json.JSONDecodeError:
                # Si no es JSON válido, guardar extracto como string
                request_info['body'] = body_str[:500] if 'body_str' in locals() else None
                if self._logger.isEnabledFor(logging.DEBUG):
                    self._logger.debug(f" Body capturado (no-JSON) para {request.url.path}")
            except UnicodeDecodeError:
                request_info['body'] = f"<binary data, {len(body_bytes)} bytes>"
                if self._logger.isEnabledFor(logging.DEBUG):
                    self._logger.debug(f" Body capturado (binario) para {request.url.path}")
                
        except Exception as e:
            # Si falla, no es crítico - continuar sin body
            if self._logger.isEnabledFor(logging.DEBUG):
                self._logger.debug(f" No se pudo capturar body: {type(e).__name__}: {str(e)}")
    
    def _capture_request_body_from_cache(self, request: Request, request_info: Dict[str, Any]) -> None:
        """Captura el body del request desde el caché de FastAPI (después de call_next).
        
        FastAPI cachea el body en request._body después de leerlo, así que podemos
        accederlo sin consumir el stream. Esto funciona incluso en errores de validación.
        
        Args:
            request: Request HTTP
            request_info: Dict donde guardar la info (se modifica in-place)
        """
        try:
            # Si ya tenemos el body, no hacer nada
            if request_info.get('body'):
                return
            
            # Intentar leer desde el caché de FastAPI
            if hasattr(request, '_body') and request._body:
                body_bytes = request._body
                try:
                    body_str = body_bytes.decode('utf-8')
                    body_data = json.loads(body_str)
                    request_info['body'] = body_data
                    self._logger.debug(f" Body capturado desde caché FastAPI para {request.url.path}")
                except (json.JSONDecodeError, UnicodeDecodeError) as e:
                    # Si no es JSON válido, guardar un extracto como string
                    request_info['body'] = body_str[:500] if 'body_str' in locals() else None
                    self._logger.debug(f" Body desde caché no es JSON válido: {type(e).__name__}")
        except Exception as e:
            # Si falla, simplemente no capturamos el body (no es crítico)
            self._logger.debug(f" No se pudo capturar body desde caché: {type(e).__name__}")
    
    def _capture_request_command(self, request: Request, request_info: Dict[str, Any]) -> None:
        """Captura el command del request desde request.state (si existe).
        
        Si el endpoint se ejecutó correctamente y validó el request con Pydantic,
        el comando validado sobrescribirá el body raw capturado al inicio.
        Si hubo un error de validación, intentará capturar desde validation_error_body.
        
        Args:
            request: Request HTTP
            request_info: Dict donde guardar la info (se modifica in-place)
        """
        # Prioridad 1: request_command
        if self._try_capture_from_request_command(request, request_info):
            return
        
        # Prioridad 2: validation_error_body
        if self._try_capture_from_validation_error(request, request_info):
            return
        
        # Prioridad 3: request._body
        if self._try_capture_from_cached_body(request, request_info):
            return
        
        # No hay body disponible
        if self._logger.isEnabledFor(logging.DEBUG):
            self._logger.debug(f" No hay body disponible para {request.url.path}")
    
    def _try_capture_from_request_command(self, request: Request, request_info: Dict[str, Any]) -> bool:
        """Intenta capturar body desde request.state.request_command.
        
        Returns:
            bool: True si se capturó exitosamente
        """
        request_command = getattr(request.state, 'request_command', None)
        if not request_command:
            return False
        
        if hasattr(request_command, 'model_dump'):
            request_info['body'] = request_command.model_dump(mode='json')
            if self._logger.isEnabledFor(logging.DEBUG):
                self._logger.debug(f" Body sobrescrito con request_command Pydantic para {request.url.path}")
            return True
        
        if isinstance(request_command, dict):
            request_info['body'] = request_command
            if self._logger.isEnabledFor(logging.DEBUG):
                self._logger.debug(f" Body sobrescrito con request_command dict para {request.url.path}")
            return True
        
        return False
    
    def _try_capture_from_validation_error(self, request: Request, request_info: Dict[str, Any]) -> bool:
        """Intenta capturar body desde request.state.validation_error_body.
        
        Returns:
            bool: True si se capturó exitosamente
        """
        validation_error_body = getattr(request.state, 'validation_error_body', None)
        if validation_error_body:
            request_info['body'] = validation_error_body
            self._logger.debug(f" Body capturado desde validation_error_body para {request.url.path}")
            return True
        return False
    
    def _try_capture_from_cached_body(self, request: Request, request_info: Dict[str, Any]) -> bool:
        """Intenta capturar body desde request._body (cache de FastAPI).
        
        Returns:
            bool: True si se capturó exitosamente
        """
        if not (hasattr(request, '_body') and request._body):
            return False
        
        try:
            body_bytes = request._body
            body_str = body_bytes.decode('utf-8')
            body_json = json.loads(body_str)
            request_info['body'] = body_json
            if self._logger.isEnabledFor(logging.DEBUG):
                self._logger.debug(f" Body capturado desde request._body (cache) para {request.url.path}")
            return True
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError) as e:
            if self._logger.isEnabledFor(logging.DEBUG):
                self._logger.debug(f" No se pudo parsear request._body: {type(e).__name__}")
            return False
    
    def _capture_pydantic_response(self, request: Request) -> Optional[Dict[str, Any]]:
        """Captura el response Pydantic completo desde request.state.
        
        Args:
            request: Request HTTP
            
        Returns:
            Dict con el response completo o None si no existe
        """
        pydantic_response = getattr(request.state, 'pydantic_response', None)
        if not pydantic_response:
            self._logger.debug("No se encontró pydantic_response en request.state")
            return None
        
        # Si es un dict, retornarlo directamente (ya serializado desde el controller)
        if isinstance(pydantic_response, dict):
            return pydantic_response
        
        # Si es un objeto Pydantic, serializarlo
        if hasattr(pydantic_response, 'model_dump'):
            response_data_for_logs = pydantic_response.model_dump(mode='json')
            return response_data_for_logs
        
        return None
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """Procesa la peticion y respuesta capturando datos para auditoria.

        Args:
            request (Request): Peticion HTTP.
            call_next (Callable): Siguiente middleware o handler.

        Returns:
            Response: Respuesta HTTP.
        """
        # Validación rápida de si debe procesarse
        if not self._should_process_request(request):
            return await call_next(request)
        
        request_id = str(uuid.uuid4())
        start_time = time.time()
        
        # Capturar metadata del request (NO bloqueante - solo headers/metadata)
        request_info = self._capture_request_info_safe(request, request_id)
        
        # Guardar transaction_id en request.state para que esté disponible en exception handlers
        request.state.transaction_id = request_info['transaction_id']
        
        # Log de debug para verificar el transaction_id capturado
        if self._logger.isEnabledFor(logging.DEBUG):
            self._logger.debug(f"Transaction ID capturado: {request_info['transaction_id']} para {request.url.path}")

        response_body = b""
        response_data = None
        response_data_for_logs = None
        response = None
        error_occurred = False
        error_message = None

        try:
            response = await call_next(request)
            
            # Capturar command del request.state (DESPUÉS de call_next cuando ya fue validado)
            self._capture_request_command(request, request_info)
            
            response_data_for_logs = self._capture_pydantic_response(request)
            
            if response_data_for_logs:
                # pydantic_response existe — solo capturar bytes para body_length y recrear response si necesario
                response_body = await self._capture_response_body_bytes_only(response)
            else:
                # Fallback: capturar body completo y parsear JSON
                response_body, response_data = await self._capture_response_body(response)
                response_data_for_logs = response_data

            if hasattr(response, 'body_iterator') and response_body:
                response = self._recreate_response(response, response_body)

        except Exception as e:
            error_occurred = True
            error_message = str(e)
            # En caso de error, response_data_for_logs puede ya estar asignado
            # desde pydantic_response o response_data; no sobrescribir con None
            if not response_data_for_logs:
                response_data_for_logs = None
            
            # IMPORTANTE: Capturar el body del request AQUÍ antes de que se ejecute el finally
            # porque el exception handler aún no ha sido llamado
            self._capture_request_command(request, request_info)
            
            self._logger.error(f"Error en la peticion {request_id}: {error_message}")
            raise

        finally:
            end_time = time.time()
            duration_ms = (end_time - start_time) * 1000

            response_info = self._capture_response_info(
                response, response_body, duration_ms, request_id, error_occurred, error_message
            )

            # Enviar logs en background (fire-and-forget, NO bloqueante)
            self._send_audit_logs(request_info, response_info, error_occurred, response_data_for_logs)

        return response

    async def _capture_response_body(self, response: Response) -> tuple[bytes, Optional[Dict[str, Any]]]:
        """Captura el cuerpo de la respuesta y lo parsea si es JSON.

        Args:
            response (Response): Respuesta HTTP.

        Returns:
            tuple: Cuerpo de la respuesta y datos parseados.
        """
        response_body = b""
        response_data = None

        if hasattr(response, 'body') and response.body:
            response_body = response.body
            response_data = self._parse_response_json_body(response_body)

        elif hasattr(response, 'body_iterator'):
            async for chunk in response.body_iterator:
                response_body += chunk

            response_data = self._parse_response_json_body(response_body)

        return response_body, response_data

    async def _capture_response_body_bytes_only(self, response: Response) -> bytes:
        """Captura solo los bytes del response body SIN parsear JSON.
        
        OPTIMIZACIÓN: Cuando ya tenemos pydantic_response (dict), no necesitamos
        parsear el body JSON (~0.1-0.5s ahorrado). Solo capturamos bytes para
        body_length en métricas y para recrear el response si usa body_iterator.

        Args:
            response (Response): Respuesta HTTP.

        Returns:
            bytes: Cuerpo de la respuesta en bytes.
        """
        if hasattr(response, 'body') and response.body:
            return response.body
        
        if hasattr(response, 'body_iterator'):
            response_body = b""
            async for chunk in response.body_iterator:
                response_body += chunk
            return response_body
        
        return b""

    def _parse_response_json_body(self, response_body: bytes) -> Optional[Dict[str, Any]]:
        """Parsea el cuerpo de la respuesta como JSON.

        Args:
            response_body (bytes): Cuerpo de la respuesta.

        Returns:
            Optional[Dict[str, Any]]: Datos parseados o None si falla.
        """
        try:
            response_text = response_body.decode('utf-8')
            if response_text:
                return json.loads(response_text)
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._logger.warning("Error parseando el cuerpo de la respuesta como JSON.")
        return None

    def _recreate_response(self, response: Response, response_body: bytes) -> Response:
        """Recrea la respuesta con el cuerpo capturado.

        Args:
            response (Response): Respuesta original.
            response_body (bytes): Cuerpo capturado.

        Returns:
            Response: Nueva respuesta con el cuerpo capturado.
        """
        return Response(
            content=response_body,
            status_code=response.status_code,
            headers=dict(response.headers),
            media_type=response.media_type
        )

    def _should_exclude_path(self, path: str) -> bool:
        """Determina si una ruta debe ser excluida del logging.

        Args:
            path (str): Ruta de la peticion.

        Returns:
            bool: True si debe ser excluida.
        """
        return should_exclude_path(path, self.excluded_paths)


    def _send_audit_logs(
        self,
        request_info: Dict[str, Any],
        response_info: Dict[str, Any],
        error_occurred: bool = False,
        response_data: Optional[Dict[str, Any]] = None
    ):
        """Envía logs de auditoria al servicio de logs de forma asíncrona y no bloqueante.

        Args:
            request_info (Dict[str, Any]): Informacion de la peticion.
            response_info (Dict[str, Any]): Informacion de la respuesta.
            error_occurred (bool, opcional): Indica si ocurrio un error.
            response_data (Optional[Dict[str, Any]], opcional): Datos de la respuesta.
        """
        transaction_id = request_info.get('transaction_id', 'UNKNOWN')

        # Fire-and-forget: crear tarea en background sin esperar
        # Guardar referencia para evitar garbage collection prematura
        try:
            _task = asyncio.create_task(self._send_logs_background(
                request_info, response_info, error_occurred, response_data, transaction_id
            ))
            self._background_tasks.add(_task)
            _task.add_done_callback(self._background_tasks.discard)
        except RuntimeError:
            # Si el event loop está cerrado, ignorar
            pass
    
    async def _send_logs_background(
        self,
        request_info: Dict[str, Any],
        response_info: Dict[str, Any],
        error_occurred: bool,
        response_data: Optional[Dict[str, Any]],
        transaction_id: str
    ):
        """Método background para enviar logs sin bloquear el request principal.
        
        OPTIMIZACIÓN: Timeout de 3 segundos para evitar bloqueos prolongados.
        
        Args:
            request_info: Información de la petición.
            response_info: Información de la respuesta.
            error_occurred: Si ocurrió un error.
            response_data: Datos de la respuesta (puede contener campos del request original).
            transaction_id: ID de la transacción.
        """
        try:
            # Timeout de 3 segundos para envío de logs (evita acumulación)
            # Usar wait_for en lugar de asyncio.timeout (compatible Python 3.10)
            async def _send_logs():
                logs_service = get_wslogs_service()

                # CLAVE: Pasar response_data al prepare_request_log para extraer campos del request
                obj_solicitud = self._prepare_request_log(request_info, response_data)
                if obj_solicitud:
                    self._save_request_log(obj_solicitud, request_info, logs_service)
                    # Checkpoint para evitar cancelación prematura
                    await asyncio.sleep(0)

                obj_respuesta = self._prepare_response_log(response_data, response_info, request_info)
                if obj_respuesta:
                    self._save_response_log(obj_respuesta, request_info, error_occurred, logs_service)

            await asyncio.wait_for(_send_logs(), timeout=3.0)

        except asyncio.TimeoutError:
            # Timeout alcanzado - no bloquear
            self._logger.warning(f"Timeout enviando logs para {transaction_id} (>3s) - Continuando")
        except Exception as e:
            # Log del error pero NO lanzar excepción (fire-and-forget pattern)
            self._logger.warning(f"Error enviando logs para {transaction_id}: {str(e)} - Continuando sin bloquear request")

    def _capture_request_info_safe(self, request: Request, request_id: str) -> Dict[str, Any]:
        """Captura informacion de la peticion HTTP SIN leer el body.

        Args:
            request (Request): Peticion HTTP.
            request_id (str): ID unico de la peticion.

        Returns:
            Dict[str, Any]: Informacion de la peticion.
        """
        try:
            
            # Usar el Trace ID de OpenTelemetry para mantener consistencia con Jaeger
            trace_id = self._get_trace_id()
            
            # Debug: verificar si es timestamp (significa que no hay span activo)
            if trace_id.isdigit():
                self._logger.debug(f"Trace ID es timestamp (no hay span activo): {trace_id} para {request.url.path}")
            else:
                self._logger.debug(f"Trace ID de OpenTelemetry: {trace_id} para {request.url.path}")
            
            # Si el cliente envía un Transaction-ID en el header, lo registramos pero usamos el trace_id
            client_transaction_id = request.headers.get('X-Transaction-ID', None)
            
            request_info = {
                'request_id': request_id,
                'transaction_id': trace_id,  # Usar trace_id de OpenTelemetry
                'client_transaction_id': client_transaction_id,  # Guardar el ID del cliente si existe
                'method': request.method,
                'url': str(request.url),
                'path': request.url.path,
                'query_params': dict(request.query_params),
                'headers': {k: v for k, v in request.headers.items() if k.lower() not in ['authorization', 'cookie']},  # Excluir headers sensibles
                'client_host': request.client.host if request.client else None,
                'client_port': request.client.port if request.client else None,
                'body': None,  # No capturar body aquí
                'timestamp': format_iso(now_local())
            }
            
            return request_info
            
        except Exception as e:
            self._logger.error(f"Error capturando request info: {str(e)}")
            return {
                'request_id': request_id,
                'transaction_id': self._get_trace_id(),  # Usar trace_id incluso en error
                'error': str(e),
                'timestamp': format_iso(now_local())
            }

    async def _capture_request_info(self, request: Request, request_id: str) -> Dict[str, Any]:
        """Captura informacion de la peticion HTTP.

        Args:
            request (Request): Peticion HTTP.
            request_id (str): ID unico de la peticion.

        Returns:
            Dict[str, Any]: Informacion de la peticion.
        """
        try:
            # Leer el body de la peticion de forma segura
            body = b""
            body_data = None
            
            # Intentar leer el body solo si no ha sido leído
            try:
                # Usar receive para leer sin consumir el stream completamente
                if hasattr(request, '_body'):
                    body = request._body
                else:
                    # Si el body no ha sido cacheado, lo leemos pero lo guardamos para reutilizar
                    body = await request.body()
                
                # Parsear JSON si es posible
                if body:
                    body_str = body.decode('utf-8')
                    try:
                        body_data = json.loads(body_str)
                    except json.JSONDecodeError:
                        body_data = body_str[:1000]  # Limitar preview
            except RuntimeError:
                # El body ya fue consumido, skip
                pass
            
            # Generar transaction_id desde el header o crear uno nuevo
            transaction_id = request.headers.get('X-Transaction-ID', str(uuid.uuid4()))
            
            request_info = {
                'request_id': request_id,
                'transaction_id': transaction_id,
                'method': request.method,
                'url': str(request.url),
                'path': request.url.path,
                'query_params': dict(request.query_params),
                'headers': {k: v for k, v in request.headers.items() if k.lower() not in ['authorization', 'cookie']},  # Excluir headers sensibles
                'client_host': request.client.host if request.client else None,
                'client_port': request.client.port if request.client else None,
                'body': body_data,
                'timestamp': format_iso(now_local())
            }
            
            return request_info
            
        except Exception as e:
            self._logger.error(f"Error capturando request info: {str(e)}")
            return {
                'request_id': request_id,
                'transaction_id': str(uuid.uuid4()),
                'error': str(e),
                'timestamp': format_iso(now_local())
            }

    def _capture_response_info(
        self,
        response: Optional[Response],
        response_body: bytes,
        duration_ms: float,
        request_id: str,
        error_occurred: bool = False,
        error_message: Optional[str] = None
    ) -> Dict[str, Any]:
        """Captura informacion de la respuesta HTTP.

        Args:
            response (Optional[Response]): Respuesta HTTP.
            response_body (bytes): Cuerpo de la respuesta.
            duration_ms (float): Duracion de la peticion en ms.
            request_id (str): ID de la peticion.
            error_occurred (bool): Si ocurrio un error.
            error_message (Optional[str]): Mensaje de error.

        Returns:
            Dict[str, Any]: Informacion de la respuesta.
        """
        response_info = {
            'request_id': request_id,
            'duration_ms': round(duration_ms, 2),
            'timestamp': format_iso(now_local()),
            'error_occurred': error_occurred,
            'error_message': error_message
        }
        
        if response:
            response_info.update({
                'status_code': response.status_code,
                'headers': dict(response.headers) if hasattr(response, 'headers') else {},
                'body_length': len(response_body)
            })
        
        return response_info

    def _prepare_request_log(
        self, 
        request_info: Dict[str, Any],
        response_data: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        """Prepara el objeto completo para logging de SOLICITUD.
        
        wsLogs espera obj_objeto = Request Body COMPLETO preservando todos los campos originales.
        Prioridad:
        1. request_info['body'] - Capturado del request.state.request_command (cuando el endpoint se ejecuta)
        2. request_info['body'] - Capturado del request body raw (disponible incluso en errores de validación)
        3. response_data - Fallback si no hay body capturado

        Args:
            request_info (Dict[str, Any]): Informacion de la peticion HTTP.
            response_data (Optional[Dict[str, Any]]): Datos de la respuesta (fallback si no hay body).

        Returns:
            Optional[Dict[str, Any]]: Body completo del request con todos los campos preservados.
        """
        try:
            request_body = request_info.get('body', {})
            
            # Si el body fue capturado (ya sea de request.state o del request raw), usarlo directamente
            if request_body and isinstance(request_body, dict):
                # NOTA: str_id_transaccion ya debe venir asignado desde el validator de Header (usa trace_id)
                # Este código es solo fallback de seguridad - usa transaction_id de request_info
                if not request_body.get('str_id_transaccion'):
                    transaction_id = request_info.get('transaction_id', 'UNKNOWN')
                    request_body['str_id_transaccion'] = transaction_id
                    self._logger.warning(f" str_id_transaccion vacío - asignado desde request_info: {transaction_id}")
                
                return request_body
            
            # FALLBACK: Si no hay body, intentar extraer del response
            if response_data and isinstance(response_data, dict):
                request_body = {}
                
                # Extraer campos comunes ISO20022
                campos_iso20022 = [
                    'str_id_transaccion', 'str_login', 'str_id_usuario', 'str_nemonico_canal',
                    'str_id_sistema', 'str_ente', 'str_app', 'str_id_servicio',
                    'str_ip_dispositivo', 'str_remitente', 'str_receptor', 'str_tipo_peticion',
                    'str_latitud', 'str_longitud', 'str_nombre_dispositivo', 'str_version_servicio',
                    'str_mac_dispositivo', 'str_pais', 'str_sesion', 'str_numero_identificacion'
                ]
                
                for campo in campos_iso20022:
                    if campo in response_data:
                        request_body[campo] = response_data[campo]
                
                return request_body
            
            # Si todo falla, crear metadata mínima
            self._logger.warning(" Request body vacío - generando metadata mínima")
            header = Header.create_request_header(
                transaction_id=request_info.get('transaction_id', str(uuid.uuid4())),
                request_id=request_info.get('request_id', ''),
                method=request_info.get('method', 'HTTP'),
                path=request_info.get('path', ''),
                client_ip=request_info.get('client_host', '0.0.0.0'),
                user_agent=request_info.get('headers', {}).get('user-agent', 'Unknown'),
                str_login='AUDIT_MIDDLEWARE'
            )
            return header.model_dump(mode='json')
            
        except Exception as e:
            self._logger.error(f"Error preparando request log: {str(e)}")
            return None

    def _prepare_response_log(
        self,
        response_data: Optional[Dict[str, Any]],
        response_info: Dict[str, Any],
        request_info: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Prepara el objeto completo para logging de RESPUESTA.
        
        wsLogs espera que el objeto sea un ResComun completo (hereda de Header + campos de respuesta).
        Incluye TODAS las imágenes Base64 en las detecciones (str_base64_imagen).

        Args:
            response_data (Optional[Dict[str, Any]]): Datos de la respuesta (YA incluye str_base64_imagen).
            response_info (Dict[str, Any]): Informacion de la respuesta.
            request_info (Dict[str, Any]): Informacion de la peticion original.

        Returns:
            Optional[Dict[str, Any]]: ResComun completo serializado CON todas las imágenes.
        """
        try:
            # Si response_data ya es un dict completo (viene de request.state.pydantic_response),
            # usarlo directamente porque ya tiene TODOS los campos incluyendo str_id_transaccion
            if response_data and isinstance(response_data, dict):
                # Verificar que tenga str_id_transaccion
                if not response_data.get('str_id_transaccion'):
                    # Prioridad 1: Usar transaction_id de request_info (YA tiene el trace_id correcto)
                    if request_info.get('transaction_id'):
                        response_data['str_id_transaccion'] = request_info['transaction_id']
                        self._logger.debug(f" str_id_transaccion asignado desde request_info: {request_info['transaction_id']}")
                    # Prioridad 2: intentar obtener del request body
                    elif isinstance(request_info.get('body'), dict) and request_info['body'].get('str_id_transaccion'):
                        response_data['str_id_transaccion'] = request_info['body']['str_id_transaccion']
                    else:
                        # Último fallback: trace_id actual (puede ser timestamp si no hay span)
                        trace_id = self._get_trace_id()
                        response_data['str_id_transaccion'] = trace_id
                        self._logger.warning(f" str_id_transaccion asignado desde trace_id fallback: {trace_id}")
                
                return response_data
            
            # Fallback: crear header mínimo si no hay response_data
            self._logger.warning(" Response data vacío - creando header mínimo")
            str_login = self._extract_login({}, request_info)
            res_comun = self._create_response_header(response_info, request_info, str_login)
            return res_comun.model_dump(mode='json', exclude_none=False)
            
        except Exception as e:
            self._logger.error(f"Error preparando response log: {str(e)}", exc_info=True)
            return None
    
    def _extract_response_fields(self, response_body: Dict[str, Any]) -> Dict[str, str]:
        """Extrae campos de respuesta del body.
        
        Args:
            response_body: Cuerpo de la respuesta.
        
        Returns:
            Dict con campos extraídos (str_res_codigo, str_res_mensaje, etc).
        """
        return {
            'str_res_codigo': response_body.get('str_res_codigo', '000') if response_body else '000',
            'str_res_mensaje': response_body.get('str_res_mensaje', 'OK') if response_body else 'OK',
            'str_res_info_adicional': response_body.get('str_res_info_adicional', '') if response_body else '',
            'str_tipo_error': response_body.get('str_tipo_error', 'NINGUNO') if response_body else 'NINGUNO'
        }
    
    def _extract_login(self, response_body: Dict[str, Any], request_info: Dict[str, Any]) -> str:
        """Extrae str_login del response o request body.
        
        Args:
            response_body: Cuerpo de la respuesta.
            request_info: Información de la petición.
        
        Returns:
            str_login extraído o 'AUDIT_MIDDLEWARE' por defecto.
        """
        str_login = response_body.get('str_login') if response_body else None
        if not str_login:
            request_body = request_info.get('body', {}) if request_info else {}
            str_login = request_body.get('str_login', 'AUDIT_MIDDLEWARE') if isinstance(request_body, dict) else 'AUDIT_MIDDLEWARE'
        return str_login
    
    def _create_response_header(
        self, 
        response_info: Dict[str, Any], 
        request_info: Dict[str, Any], 
        str_login: str
    ):
        """Crea Header de respuesta ISO20022.
        
        Args:
            response_info: Información de la respuesta HTTP.
            request_info: Información de la petición HTTP.
            str_login: Usuario que realizó la petición.
        
        Returns:
            Instancia de Header.
        """
        return Header.create_response_header(
            transaction_id=request_info.get('transaction_id', str(uuid.uuid4())),
            request_id=response_info.get('request_id', ''),
            method=request_info.get('method', 'HTTP'),
            path=request_info.get('path', ''),
            client_ip=request_info.get('client_host', '0.0.0.0'),
            user_agent=request_info.get('headers', {}).get('user-agent', 'Unknown'),
            status_code=response_info.get('status_code', 0),
            str_login=str_login
        )
    
    def _preserve_response_fields(
        self, 
        res_comun_dict: Dict[str, Any], 
        response_fields: Dict[str, str], 
        str_login: str
    ) -> None:
        """Preserva campos importantes del response body en res_comun_dict.
        
        Args:
            res_comun_dict: Diccionario de ResComun (se modifica in-place).
            response_fields: Campos extraídos del response body.
            str_login: Usuario que realizó la petición.
        """
        res_comun_dict['str_res_codigo'] = response_fields['str_res_codigo']
        res_comun_dict['str_res_mensaje'] = response_fields['str_res_mensaje']
        res_comun_dict['str_res_info_adicional'] = response_fields['str_res_info_adicional']
        res_comun_dict['str_tipo_error'] = response_fields['str_tipo_error']
        res_comun_dict['str_login'] = str_login
    
    def _merge_additional_fields(self, res_comun_dict: Dict[str, Any], response_body: Dict[str, Any]) -> None:
        """Agrega campos adicionales del response body sin sobrescribir campos preservados.
        
        Args:
            res_comun_dict: Diccionario de ResComun (se modifica in-place).
            response_body: Cuerpo de la respuesta con campos adicionales.
        """
        campos_preservados = {'str_res_codigo', 'str_res_mensaje', 'str_res_info_adicional', 'str_tipo_error', 'str_login'}
        for key, value in response_body.items():
            if key not in res_comun_dict or key not in campos_preservados:
                res_comun_dict[key] = value
    
    def _extract_images_for_logs(self, response_body: Dict[str, Any]) -> Optional[List]:
        """Extrae imágenes para wsLogs del response body.
        
        Las imágenes están en dic_metricas_deteccion._lst_imagenes_para_logs
        Este campo NO se serializa en el HTTP response (filtrado por model_dump),
        pero está disponible aquí para capturarlo y enviarlo a wsLogs.
        
        Args:
            response_body: Cuerpo de la respuesta parseado (dict).
        
        Returns:
            Lista de imágenes Base64 o None si no hay.
        """
        if not response_body or not isinstance(response_body, dict):
            return None
        
        # Buscar en dic_metricas_deteccion
        dic_metricas = response_body.get('dic_metricas_deteccion')
        if not dic_metricas or not isinstance(dic_metricas, dict):
            return None
        
        # Extraer lista de imágenes (campo privado con '_')
        lst_imagenes = dic_metricas.get('_lst_imagenes_para_logs')
        
        if lst_imagenes and isinstance(lst_imagenes, list) and len(lst_imagenes) > 0:
            # Nota: NO hacemos pop aquí porque el response_body ya está parseado y 
            # el model_dump() de ResDeteccionFirmaManuscrita ya filtró este campo
            return lst_imagenes
        
        return None

    def _save_request_log(
        self,
        obj_solicitud: Dict[str, Any],  # Puede ser dict o Header
        request_info: Dict[str, Any],
        logs_service: Any
    ):
        """Guarda el log de la peticion en el servicio de logs.

        Args:
            obj_solicitud (Dict[str, Any]): Dict completo del request con todos los campos.
            request_info (Dict[str, Any]): Informacion de la peticion HTTP.
            logs_service (Any): Servicio de logs (WsLogsService).
        """
        try:
            # Usar el método correcto del WsLogsService (acepta dict o Pydantic)
            # Fire-and-forget: no bloquear la respuesta esperando wsLogs
            if hasattr(logs_service, 'add_save_header_logs'):
                # Guardar task para prevenir garbage collection prematura
                self._log_task = asyncio.create_task(logs_service.add_save_header_logs(
                    obj_transaction=obj_solicitud,
                    str_operacion="HTTP_REQUEST",
                    str_metodo=request_info.get('method', 'UNKNOWN'),
                    str_clase="AuditMiddleware"
                ))
            else:
                self._logger.error(" logs_service NO tiene método add_save_header_logs")
                
        except Exception as e:
            # Si falla el envío a wsLogs, log detallado del error
            self._logger.error(f" Error guardando REQUEST log en wsLogs: {type(e).__name__}: {str(e)}", exc_info=True)
            try:
                if hasattr(logs_service, 'add_save_http_error_logs'):
                    # Guardar task para prevenir garbage collection prematura
                    self._error_task = asyncio.create_task(logs_service.add_save_http_error_logs(
                        obj_transaction=obj_solicitud,
                        obj_error=e,
                        str_metodo=request_info.get('method', 'UNKNOWN'),
                        str_clase="AuditMiddleware"
                    ))
            except Exception as ex_fallback:
                self._logger.error(f" Error en fallback de errores_http: {str(ex_fallback)}")

    def _is_http_error_code(self, str_res_codigo: str) -> bool:
        """Determina si el código de respuesta indica error HTTP (4xx, 5xx).
        
        Args:
            str_res_codigo: Código de respuesta HTTP
            
        Returns:
            bool: True si es código de error (>= 400)
        """
        try:
            return int(str_res_codigo) >= 400
        except (ValueError, TypeError):
            return False
    
    def _ensure_rescomun_mandatory_fields(self, res_dict: Dict[str, Any], request_info: Dict[str, Any]):
        """Asegura los campos ResComun que NO pueden estar vacíos (IsNullOrWhiteSpace).
        
        Args:
            res_dict: Diccionario ResComun (se modifica in-place)
            request_info: Información del request
        """
        from src.Application.Common.Helpers.DateTimeHelper import now_local
        
        # str_res_original_id_servicio: OBLIGATORIO
        if not res_dict.get('str_res_original_id_servicio'):
            req_servicio = self._extract_from_request(request_info, 'str_id_servicio', 'REQ_HTTP_ERROR')
            res_dict['str_res_original_id_servicio'] = req_servicio or 'REQ_HTTP_ERROR'
        
        # dt_res_fecha_msj_crea: OBLIGATORIO
        if not res_dict.get('dt_res_fecha_msj_crea'):
            dt_op = self._extract_from_request(request_info, 'dt_fecha_operacion', None)
            dt_value = dt_op or now_local()
            res_dict['dt_res_fecha_msj_crea'] = (
                dt_value.isoformat() if hasattr(dt_value, 'isoformat') else str(dt_value)
            )
        
        # str_res_estado_transaccion: OBLIGATORIO
        res_dict.setdefault('str_res_estado_transaccion', "ERR")
        
        # str_res_codigo: OBLIGATORIO
        res_dict.setdefault('str_res_codigo', "500")
    
    def _ensure_rescomun_nullable_fields(self, res_dict: Dict[str, Any]):
        """Asegura los campos ResComun que pueden estar vacíos pero NO null.
        
        Args:
            res_dict: Diccionario ResComun (se modifica in-place)
        """
        # str_res_info_adicional: NO puede ser null
        if res_dict.get('str_res_info_adicional') is None:
            res_dict['str_res_info_adicional'] = "Error HTTP capturado por AuditMiddleware"
        
        # str_res_id_servidor: NO debe ser "Unauthorized"
        servidor_actual = res_dict.get('str_res_id_servidor')
        if not servidor_actual or servidor_actual == "Unauthorized":
            res_dict['str_res_id_servidor'] = "WSVALIDADOR"
    
    def _ensure_rescomun_optional_fields(self, res_dict: Dict[str, Any], request_info: Dict[str, Any]):
        """Completa campos ResComun opcionales.
        
        Args:
            res_dict: Diccionario ResComun (se modifica in-place)
            request_info: Información del request
        """
        res_dict.setdefault(
            'str_res_original_id_msj',
            self._extract_from_request(request_info, 'str_id_msj', 'HTTP_ERROR')
        )
        res_dict.setdefault(
            'str_res_id_solicitud',
            self._extract_from_request(request_info, 'str_id_solicitud', '')
        )
    
    def _set_rescomun_fields(self, res_dict: Dict[str, Any], request_info: Dict[str, Any]):
        """Establece campos ResComun obligatorios
        
        CRÍTICO: Estos campos NO pueden ser vacíos (IsNullOrWhiteSpace):
        - str_res_original_id_servicio
        - str_res_estado_transaccion
        - str_res_codigo
        - dt_res_fecha_msj_crea (DateTime)
        
        CRÍTICO: Este campo NO puede ser null (pero puede ser ""):
        - str_res_info_adicional
        """
        self._ensure_rescomun_mandatory_fields(res_dict, request_info)
        self._ensure_rescomun_nullable_fields(res_dict)
        self._ensure_rescomun_optional_fields(res_dict, request_info)
    
    def _ensure_header_mandatory_text_fields(self, res_dict: Dict[str, Any], request_info: Dict[str, Any]):
        """Asegura campos Header de texto que NO pueden estar vacíos.
        
        Args:
            res_dict: Diccionario (se modifica in-place)
            request_info: Información del request
        """
        res_dict.setdefault('str_id_transaccion', request_info.get('transaction_id', self._get_trace_id()))
        res_dict.setdefault('str_nemonico_canal', self._extract_from_request(request_info, 'str_nemonico_canal', 'API'))
        res_dict.setdefault('str_id_sistema', self._extract_from_request(request_info, 'str_id_sistema', 'wsValidadorDocumentosIA'))
        res_dict.setdefault('str_app', self._extract_from_request(request_info, 'str_app', 'ValidadorIA'))
        res_dict.setdefault('str_version_servicio', self._extract_from_request(request_info, 'str_version_servicio', '1.0'))
        res_dict.setdefault('str_id_usuario', self._extract_from_request(request_info, 'str_id_usuario', 'SYSTEM'))
        res_dict.setdefault('str_ip_dispositivo', request_info.get('client_host', '0.0.0.0'))
        res_dict.setdefault('str_tipo_peticion', 'RES')
    
    def _ensure_header_service_fields(self, res_dict: Dict[str, Any], request_info: Dict[str, Any]):
        """Asegura campos de servicio y comunicación.
        
        Args:
            res_dict: Diccionario (se modifica in-place)
            request_info: Información del request
        """
        if not res_dict.get('str_id_servicio'):
            req_servicio = self._extract_from_request(request_info, 'str_id_servicio', 'REQ_HTTP_ERROR')
            res_dict['str_id_servicio'] = req_servicio.replace('REQ', 'RES')
        
        res_dict.setdefault('str_remitente', self._extract_from_request(request_info, 'str_receptor', 'MEGO'))
        res_dict.setdefault('str_receptor', self._extract_from_request(request_info, 'str_remitente', 'CLIENTE'))
    
    def _ensure_header_datetime_fields(self, res_dict: Dict[str, Any]):
        """Asegura campo datetime obligatorio.
        
        Args:
            res_dict: Diccionario (se modifica in-place)
        """
        from src.Application.Common.Helpers.DateTimeHelper import now_local
        
        if not res_dict.get('dt_fecha_operacion'):
            dt_value = now_local()
            res_dict['dt_fecha_operacion'] = (
                dt_value.isoformat() if hasattr(dt_value, 'isoformat') else str(dt_value)
            )
    
    def _ensure_header_nullable_fields(self, res_dict: Dict[str, Any], request_info: Dict[str, Any]):
        """Asegura campos que pueden estar vacíos pero NO null.
        
        Args:
            res_dict: Diccionario (se modifica in-place)
            request_info: Información del request
        """
        nullable_defaults = {
            'str_mac_dispositivo': '',
            'str_login': 'SYSTEM',
            'str_sesion': '',
            'str_id_oficina': '',
            'str_id_perfil': ''
        }
        
        for field, default in nullable_defaults.items():
            if res_dict.get(field) is None:
                res_dict[field] = self._extract_from_request(request_info, field, default)
    
    def _ensure_header_additional_fields(self, res_dict: Dict[str, Any], request_info: Dict[str, Any]):
        """Completa campos adicionales del Header.
        
        Args:
            res_dict: Diccionario (se modifica in-place)
            request_info: Información del request
        """
        additional_defaults = {
            'str_id_msj': '',
            'bl_posible_duplicado': False,
            'str_prioridad': '',
            'str_latitud': '0.0',
            'str_longitud': '0.0',
            'str_firma_digital': '',
            'str_num_sim': '',
            'str_clave_secreta': '',
            'str_pais': 'EC',
            'str_ente': 'MEGO'
        }
        
        for field, default in additional_defaults.items():
            if not res_dict.get(field):
                res_dict[field] = self._extract_from_request(request_info, field, default)
    
    def _set_header_required_fields(self, res_dict: Dict[str, Any], request_info: Dict[str, Any]):
        """Establece campos Header obligatorios
        
        CRÍTICO - IsNullOrWhiteSpace (NO pueden estar vacíos):
        - str_id_transaccion, str_nemonico_canal, str_id_sistema, str_app
        - str_id_servicio, str_version_servicio, str_id_usuario
        - str_ip_dispositivo, str_remitente, str_receptor, str_tipo_peticion
        - dt_fecha_operacion
        
        CRÍTICO - != null (NO pueden ser null, pero SÍ pueden estar vacíos ""):
        - str_mac_dispositivo, str_login, str_sesion, str_id_oficina, str_id_perfil
        """
        self._ensure_header_mandatory_text_fields(res_dict, request_info)
        self._ensure_header_service_fields(res_dict, request_info)
        self._ensure_header_datetime_fields(res_dict)
        self._ensure_header_nullable_fields(res_dict, request_info)
        self._ensure_header_additional_fields(res_dict, request_info)
    
    def _extract_from_request(self, request_info: Dict[str, Any], field: str, default: Any) -> Any:
        """Extrae un campo del request body o retorna default.
        
        Args:
            request_info: Diccionario con información del request
            field: Nombre del campo a extraer
            default: Valor por defecto si no existe
            
        Returns:
            Valor extraído o default
        """
        request_body = request_info.get('body', {})
        if isinstance(request_body, dict):
            return request_body.get(field, default)
        return default
    
    def _complete_rescomun_required_fields(
        self,
        res_dict: Dict[str, Any],
        request_info: Dict[str, Any]
    ):
        """Completa campos obligatorios ISO20022 en diccionario ResComun."""
        self._set_rescomun_fields(res_dict, request_info)
        self._set_header_required_fields(res_dict, request_info)
    
    def _convert_to_rescomun(self, obj_respuesta: Any) -> Dict[str, Any]:
        """Convierte cualquier tipo de respuesta a diccionario ResComun.
        
        IMPORTANTE: Retorna un DICT en lugar de ResComun para evitar problemas
        de serialización con model_construct(). El dict se completará con todos
        los campos requeridos y luego se enviará directamente a wsLogs.
        
        Args:
            obj_respuesta: Respuesta a convertir (dict, ResComun, Header, u otro)
            
        Returns:
            Diccionario con campos de ResComun
        """
        from src.Application.Common.ISO20022.ResComun import ResComun
        from src.Application.Common.ISO20022.Header import Header
        
        # Si ya es ResComun o Header, convertir a dict
        if isinstance(obj_respuesta, (ResComun, Header)):
            if hasattr(obj_respuesta, 'model_dump'):
                res_dict = obj_respuesta.model_dump(mode='json', exclude_none=False)
            else:
                res_dict = obj_respuesta.dict()
            # Corregir typo si existe
            if 'dtt_res_fecha_msj_crea' in res_dict:
                res_dict['dt_res_fecha_msj_crea'] = res_dict.pop('dtt_res_fecha_msj_crea')
            return res_dict
        
        # Inicializar diccionario vacío
        res_dict = {}
        
        if isinstance(obj_respuesta, dict):
            # Copiar campos desde dict, manejando el TYPO dtt_ -> dt_
            for key, value in obj_respuesta.items():
                # Corregir typo: dtt_res_fecha_msj_crea -> dt_res_fecha_msj_crea
                correct_key = key.replace('dtt_res_fecha_msj_crea', 'dt_res_fecha_msj_crea')
                res_dict[correct_key] = value
        elif hasattr(obj_respuesta, 'model_dump'):
            # Copiar desde otro Pydantic model (ResArgumentException, ResException, etc.)
            dic_data = obj_respuesta.model_dump(mode='json')
            for key, value in dic_data.items():
                # Corregir typo: dtt_res_fecha_msj_crea -> dt_res_fecha_msj_crea
                correct_key = key.replace('dtt_res_fecha_msj_crea', 'dt_res_fecha_msj_crea')
                res_dict[correct_key] = value
        
        return res_dict
    
    def _save_http_error_response(
        self,
        obj_respuesta: Dict[str, Any],
        request_info: Dict[str, Any],
        logs_service: Any,
        str_res_codigo: str
    ):
        """Guarda respuesta con código de error HTTP (4xx, 5xx) en errores_http."""
        if not hasattr(logs_service, 'add_save_http_error_logs'):
            self._logger.error(" logs_service NO tiene método add_save_http_error_logs")
            return
        
        try:
            # Convertir a ResComun
            res_comun = self._convert_to_rescomun(obj_respuesta)
            
            # Completar campos obligatorios ISO20022
            self._complete_rescomun_required_fields(res_comun, request_info)
            
            # Construir mensaje de error descriptivo
            error_msg = obj_respuesta.get('str_res_info_adicional', 
                                          obj_respuesta.get('str_res_mensaje', 'HTTP Error'))
            fake_error = Exception(f"HTTP {str_res_codigo}: {error_msg}")
            
            _task = asyncio.create_task(logs_service.add_save_http_error_logs(
                obj_transaction=res_comun,  # ResComun válido y completo
                obj_error=fake_error,
                str_metodo=request_info.get('method', 'UNKNOWN'),
                str_clase="AuditMiddleware"
            ))
            self._background_tasks.add(_task)
            _task.add_done_callback(self._background_tasks.discard)
            
        except Exception as e:
            self._logger.error(f" Error en _save_http_error_response: {str(e)}", exc_info=True)
    
    def _save_exception_response(
        self,
        obj_respuesta: Dict[str, Any],
        request_info: Dict[str, Any],
        logs_service: Any
    ):
        """Guarda respuesta con excepción capturada."""
        if not hasattr(logs_service, 'add_save_exception_logs'):
            self._logger.error(" logs_service NO tiene método add_save_exception_logs")
            return
        
        error_msg = f"HTTP Error - Status: {obj_respuesta.get('str_identificador', 'UNKNOWN')}"
        _task = asyncio.create_task(logs_service.add_save_exception_logs(
            obj_transaction=obj_respuesta,
            str_operacion="HTTP_RESPONSE",
            str_metodo=request_info.get('method', 'UNKNOWN'),
            str_clase="AuditMiddleware",
            obj_error=Exception(error_msg)
        ))
        self._background_tasks.add(_task)
        _task.add_done_callback(self._background_tasks.discard)
    
    def _save_success_response(
        self,
        obj_respuesta: Dict[str, Any],
        request_info: Dict[str, Any],
        logs_service: Any
    ):
        """Guarda respuesta exitosa (2xx, 3xx)."""
        if not hasattr(logs_service, 'add_save_response_logs'):
            self._logger.error(" logs_service NO tiene método add_save_response_logs")
            return
        
        # Debug: Verificar str_id_servicio
        str_id_servicio = obj_respuesta.get('str_id_servicio', 'NO_CONFIGURADO')
        str_path = request_info.get('path', 'unknown')
        if self._logger.isEnabledFor(logging.DEBUG):
            self._logger.debug(f"Guardando response para {str_path} con str_id_servicio={str_id_servicio}")
        
        _task = asyncio.create_task(logs_service.add_save_response_logs(
            obj_transaction=obj_respuesta,
            str_operacion="HTTP_RESPONSE",
            str_metodo=request_info.get('method', 'UNKNOWN'),
            str_clase="AuditMiddleware"
        ))
        self._background_tasks.add(_task)
        _task.add_done_callback(self._background_tasks.discard)
    
    def _save_response_log(
        self,
        obj_respuesta: Dict[str, Any],  # Puede ser dict o Header
        request_info: Dict[str, Any],
        error_occurred: bool,
        logs_service: Any
    ):
        """Guarda el log de la respuesta en el servicio de logs.

        Args:
            obj_respuesta (Dict[str, Any]): Dict completo del response (ResComun).
            request_info (Dict[str, Any]): Informacion de la peticion HTTP.
            error_occurred (bool): Si ocurrio un error.
            logs_service (Any): Servicio de logs (WsLogsService).
        """
        try:
            str_res_codigo = obj_respuesta.get('str_res_codigo', '000') if isinstance(obj_respuesta, dict) else '000'
            
            # Detectar si es error HTTP por código de respuesta (4xx, 5xx)
            is_http_error = self._is_http_error_code(str_res_codigo)
            
            if not hasattr(logs_service, 'add_save_header_logs'):
                return
            
            # Decidir dónde guardar según el tipo de respuesta
            if is_http_error:
                # Códigos 4xx/5xx  errores_http
                self._save_http_error_response(obj_respuesta, request_info, logs_service, str_res_codigo)
            elif error_occurred:
                # Hubo excepción  add_save_exception_logs
                self._save_exception_response(obj_respuesta, request_info, logs_service)
            else:
                # Respuesta exitosa (2xx, 3xx)  add_save_response_logs
                self._save_success_response(obj_respuesta, request_info, logs_service)
                
        except Exception as e:
            # Si falla el envío a wsLogs, log detallado del error
            self._logger.error(f" Error guardando RESPONSE log en wsLogs: {type(e).__name__}: {str(e)}", exc_info=True)
            try:
                if hasattr(logs_service, 'add_save_http_error_logs'):
                    _task = asyncio.create_task(logs_service.add_save_http_error_logs(
                        obj_transaction=obj_respuesta,
                        obj_error=e,
                        str_metodo=request_info.get('method', 'UNKNOWN'),
                        str_clase="AuditMiddleware"
                    ))
                    self._background_tasks.add(_task)
                    _task.add_done_callback(self._background_tasks.discard)
            except Exception as ex_fallback:
                self._logger.error(f" Error en fallback de errores_http: {str(ex_fallback)}")
