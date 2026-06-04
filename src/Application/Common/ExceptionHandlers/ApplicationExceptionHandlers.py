import json
import logging
from typing import Any, Dict

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from src.Application.Common.Constants import (
    HttpErrorMappings,
    VALIDATION_ERROR_REQUEST_MESSAGE,
    INTERNAL_ERROR_MESSAGE,
    ATTR_ERROR_TYPE,
    ATTR_HTTP_STATUS_CODE,
    ATTR_ERROR_MESSAGE
)
from src.Application.Common.ISO20022 import ResException, ResBadRequestException
from src.Application.Common.Config.FactoryConfiguration import get_obtener_configuracion_sistema

# Constantes para atributos de telemetría
ATTR_TRANSACTION_ID = "transaction.id"

# Constantes para media types
MEDIA_TYPE_JSON = "application/json"
CONTENT_TYPE_JSON_UTF8 = "application/json; charset=utf-8"
CACHE_CONTROL_NO_CACHE = "no-cache, no-store, must-revalidate"

# Configurar Logger
Logger = logging.getLogger(__name__)

class ApplicationExceptionHandlers:
    """
    Manejadores centralizados para excepciones en la aplicacion.

    Proporciona metodos estandarizados para manejar errores de validacion, excepciones HTTP y errores generales.
    """

    @staticmethod
    def _limpiar_mensaje_error(mensaje: str) -> str:
        """
        Limpia un mensaje de error técnico de Pydantic para hacerlo amigable al usuario.
        
        Elimina:
        - Prefijos técnicos: "Value error, ", "Input should be ", etc.
        - Información redundante del campo
        
        Args:
            mensaje (str): Mensaje de error original de Pydantic.
            
        Returns:
            str: Mensaje limpio y amigable para el usuario.
        """
        # Eliminar prefijos técnicos comunes de Pydantic
        prefijos_tecnicos = [
            'Value error, ',
            'value_error, ',
            'type_error, ',
            'assertion_error, ',
            'Input should be ',
            'Field required, ',
            'String should match pattern ',
        ]
        
        mensaje_limpio = mensaje
        for prefijo in prefijos_tecnicos:
            if mensaje_limpio.startswith(prefijo):
                mensaje_limpio = mensaje_limpio[len(prefijo):]
                break
        
        # Si el mensaje resultante está vacío, devolver el original
        return mensaje_limpio.strip() if mensaje_limpio.strip() else mensaje

    @staticmethod
    def _construir_mensaje_errores(dic_detalles_errores: dict) -> str:
        """
        Construye un mensaje de error amigable desde el diccionario de errores de validación.
        
        Args:
            dic_detalles_errores (dict): Diccionario con campo -> mensaje de error.
            
        Returns:
            str: Mensaje consolidado amigable para el usuario.
        """
        if not dic_detalles_errores:
            return "Los datos enviados no cumplen con el formato requerido"
        
        # Si es un solo error, mostrar el campo y mensaje claramente
        if len(dic_detalles_errores) == 1:
            campo, mensaje = next(iter(dic_detalles_errores.items()))
            # Extraer el nombre real del campo desde la ruta completa
            campo_real = ApplicationExceptionHandlers._extraer_nombre_campo(campo)
            mensaje_limpio = ApplicationExceptionHandlers._limpiar_mensaje_error(mensaje)
            
            # Si el mensaje es genérico "Field required", especificar el campo
            if mensaje_limpio.lower() in ["field required", "campo requerido"]:
                return f"Campo requerido: '{campo_real}' no fue enviado en el request"
            
            return f"{campo_real}: {mensaje_limpio}"
        
        # Si hay múltiples errores, listar cada uno con su campo
        mensajes = []
        for campo, mensaje in dic_detalles_errores.items():
            campo_real = ApplicationExceptionHandlers._extraer_nombre_campo(campo)
            mensaje_limpio = ApplicationExceptionHandlers._limpiar_mensaje_error(mensaje)
            
            # Si el mensaje es genérico "Field required", especificar el campo
            if mensaje_limpio.lower() in ["field required", "campo requerido"]:
                mensajes.append(f"Campo requerido: '{campo_real}'")
            else:
                mensajes.append(f"{campo_real}: {mensaje_limpio}")
        
        return "; ".join(mensajes)
    
    @staticmethod
    def _extraer_nombre_campo(ruta_campo: str) -> str:
        """
        Extrae el nombre real del campo desde la ruta completa de Pydantic.
        
        Ejemplos:
            "body.dic_variables_deteccion.flt_max_tamano_mb" -> "flt_max_tamano_mb"
            "body.str_tipo_documento" -> "str_tipo_documento"
            "dic_variables_ocr.str_documento_base64" -> "str_documento_base64"
        
        Args:
            ruta_campo (str): Ruta completa del campo desde Pydantic
            
        Returns:
            str: Nombre del campo sin prefijos
        """
        # Eliminar 'body.' al inicio
        campo = ruta_campo.replace('body.', '')
        
        # Si tiene un prefijo de dic_variables_*, extraer solo el campo
        partes = campo.split('.')
        if len(partes) > 1 and partes[0].startswith('dic_variables'):
            return partes[-1]  # Retornar el último elemento (el campo real)
        
        return campo

    @staticmethod
    async def get_handle_validation_error(obj_request: Request, obj_exc: RequestValidationError) -> JSONResponse:
        """
        Maneja errores de validacion de Pydantic y genera una respuesta estandar.

        Args:
            obj_request (Request): Solicitud HTTP que genero el error.
            obj_exc (RequestValidationError): Excepcion de validacion capturada.

        Returns:
            JSONResponse: Respuesta HTTP con detalles del error de validacion.
        """
        str_transaction_id = getattr(obj_request.state, 'transaction_id', None)

        # CAPTURAR EL BODY DEL REQUEST PARA QUE EL MIDDLEWARE LO PUEDA LOGGEAR
        try:
            if hasattr(obj_request, "_body") and obj_request._body:
                body_bytes = obj_request._body
                try:
                    body_json = json.loads(body_bytes.decode('utf-8'))
                    obj_request.state.validation_error_body = body_json
                except (json.JSONDecodeError, UnicodeDecodeError):
                    obj_request.state.validation_error_body = body_bytes.decode('utf-8', errors='replace')
        except Exception:
            pass  # No bloqueamos el response

        # Extraer campos con error para log
        campos_error = []
        for dic_error in obj_exc.errors():
            str_campo = ".".join(str(loc) for loc in dic_error["loc"])
            campos_error.append(str_campo)

        tracer = trace.get_tracer(__name__)
        current_span = trace.get_current_span()

        if current_span and current_span.is_recording():
            current_span.set_status(Status(StatusCode.ERROR, "Validation error"))
            current_span.set_attribute(ATTR_ERROR_TYPE, "ValidationError")
            current_span.set_attribute(ATTR_HTTP_STATUS_CODE, 200)  # HTTP 200 pero con error interno
            current_span.set_attribute("internal.error_code", "001")
            current_span.set_attribute(ATTR_TRANSACTION_ID, str_transaction_id or "N/A")
            current_span.set_attribute(ATTR_ERROR_MESSAGE, str(obj_exc))
            current_span.record_exception(obj_exc)
        else:
            with tracer.start_as_current_span(
                "validation_error_handler",
                kind=trace.SpanKind.SERVER
            ) as error_span:
                error_span.set_status(Status(StatusCode.ERROR, "Validation error"))
                error_span.set_attribute(ATTR_ERROR_TYPE, "ValidationError")
                error_span.set_attribute(ATTR_HTTP_STATUS_CODE, 200)  # HTTP 200 pero con error interno
                error_span.set_attribute("internal.error_code", "001")
                error_span.set_attribute("http.method", obj_request.method)
                error_span.set_attribute("http.url", str(obj_request.url))
                error_span.set_attribute(ATTR_TRANSACTION_ID, str_transaction_id or "N/A")
                error_span.set_attribute(ATTR_ERROR_MESSAGE, str(obj_exc))
                error_span.record_exception(obj_exc)

        # Log resumido sin imprimir contenido completo del request
        Logger.warning(
            "Error de validacion en %s %s - Transaccion %s - Campos: %s",
            obj_request.method,
            obj_request.url.path,
            str_transaction_id or "N/A",
            ", ".join(campos_error) if campos_error else "N/A"
        )

        dic_detalles_errores = {}
        for dic_error in obj_exc.errors():
            str_campo = ".".join(str(loc) for loc in dic_error["loc"])
            dic_detalles_errores[str_campo] = dic_error["msg"]

        mensaje_amigable = ApplicationExceptionHandlers._construir_mensaje_errores(dic_detalles_errores)
        
        response = JSONResponse(
            status_code=200,
            content=ResBadRequestException(
                str_res_codigo="001",
                str_res_id_servidor="ValidationError",
                str_res_estado_transaccion="ERR",
                str_res_info_adicional=mensaje_amigable
            ).model_dump(mode='json'),
            media_type=MEDIA_TYPE_JSON
        )
        
        # Headers para evitar problemas con proxies
        response.headers["Content-Type"] = CONTENT_TYPE_JSON_UTF8
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = CACHE_CONTROL_NO_CACHE
        
        return response

    @staticmethod
    async def get_handle_http_exception(obj_request: Request, obj_exc: StarletteHTTPException) -> JSONResponse:
        """
        Maneja excepciones HTTP y genera una respuesta estandar.

        Args:
            obj_request (Request): Solicitud HTTP que genero el error.
            obj_exc (StarletteHTTPException): Excepcion HTTP capturada.

        Returns:
            JSONResponse: Respuesta HTTP con detalles del error.
        """
        str_transaction_id = getattr(obj_request.state, 'transaction_id', None)

        current_span = trace.get_current_span()
        if current_span and obj_exc.status_code >= 400:
            current_span.set_status(Status(StatusCode.ERROR, f"HTTP {obj_exc.status_code}"))
            current_span.set_attribute("error.type", "HTTPException")
            current_span.set_attribute("http.status_code", obj_exc.status_code)
            current_span.set_attribute(ATTR_TRANSACTION_ID, str_transaction_id or "N/A")
            current_span.set_attribute("error.message", str(obj_exc.detail))
            current_span.record_exception(obj_exc)

        Logger.warning(
            "Error HTTP %d en %s %s - Transaccion %s: %s",
            obj_exc.status_code,
            obj_request.method,
            obj_request.url.path,
            str_transaction_id or "N/A",
            obj_exc.detail,
        )

        str_error_type = HttpErrorMappings.get_error_type(obj_exc.status_code)

        # Mantener códigos HTTP reales para errores del servidor
        if obj_exc.status_code >= 500:
            response = JSONResponse(
                status_code=obj_exc.status_code,
                content=ResException(
                    str_res_codigo=str(obj_exc.status_code),
                    str_res_id_servidor=str_error_type.value,
                    str_res_estado_transaccion="ERR",
                    str_res_info_adicional=str(obj_exc.detail)
                ).model_dump(mode='json'),
                media_type=MEDIA_TYPE_JSON
            )
        else:
            response = JSONResponse(
                status_code=obj_exc.status_code,
                content=ResBadRequestException(
                    str_res_codigo=str(obj_exc.status_code),
                    str_res_id_servidor=str_error_type.value,
                    str_res_estado_transaccion="ERR",
                    str_res_info_adicional=str(obj_exc.detail)
                ).model_dump(mode='json'),
                media_type=MEDIA_TYPE_JSON
            )
        
        response.headers["Content-Type"] = CONTENT_TYPE_JSON_UTF8
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = CACHE_CONTROL_NO_CACHE
        return response

    @staticmethod
    async def get_handle_general_exception(obj_request: Request, obj_exc: Exception) -> JSONResponse:
        """
        Maneja excepciones generales no capturadas y genera una respuesta estandar.

        Args:
            obj_request (Request): Solicitud HTTP que genero el error.
            obj_exc (Exception): Excepcion generica capturada.

        Returns:
            JSONResponse: Respuesta HTTP con detalles del error.
        """
        obj_configuracion = get_obtener_configuracion_sistema()
        str_transaction_id = getattr(obj_request.state, 'transaction_id', None)

        current_span = trace.get_current_span()
        if current_span:
            current_span.set_status(Status(StatusCode.ERROR, "Internal server error"))
            current_span.set_attribute("error.type", type(obj_exc).__name__)
            current_span.set_attribute("http.status_code", 500)
            current_span.set_attribute(ATTR_TRANSACTION_ID, str_transaction_id or "N/A")
            current_span.set_attribute("error.message", str(obj_exc))
            current_span.record_exception(obj_exc)

        Logger.error(
            "Error no manejado en %s %s - Transaccion %s: %s",
            obj_request.method,
            obj_request.url.path,
            str_transaction_id or "N/A",
            str(obj_exc),
            exc_info=True,
        )

        str_info_adicional = INTERNAL_ERROR_MESSAGE
        if obj_configuracion.get_bln_debug:
            str_detalle = str(obj_exc)[:obj_configuracion.obj_negocio.int_error_message_max_length]
            str_tipo_excepcion = type(obj_exc).__name__
            str_info_adicional = f"{INTERNAL_ERROR_MESSAGE}: {str_tipo_excepcion} - {str_detalle}"

        # Mantener código HTTP 500 real para errores graves
        response = JSONResponse(
            status_code=obj_configuracion.obj_negocio.int_http_internal_server_error,
            content=ResException(
                str_res_codigo=str(obj_configuracion.obj_negocio.int_http_internal_server_error),
                str_res_id_servidor="Internal Server Error",
                str_res_estado_transaccion="ERR",
                str_res_info_adicional=str_info_adicional
            ).model_dump(mode='json'),
            media_type=MEDIA_TYPE_JSON
        )
        
        response.headers["Content-Type"] = CONTENT_TYPE_JSON_UTF8
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = CACHE_CONTROL_NO_CACHE
        return response
