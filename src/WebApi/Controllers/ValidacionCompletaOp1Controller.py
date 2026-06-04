import logging
from typing import Any
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, status, Request
from fastapi.responses import JSONResponse

from src.Application.Common.MediaTr.Mediator import IMediator
from src.WebApi.Controllers.BaseController import BaseController
from src.WebApi.Common.Services.WsLogsResponseService import WsLogsResponseService
from src.Application.Features.ValidacionCompletaOp1 import (
    ValidacionCompletaOp1Command,
    ResValidacionCompletaOp1
)
from src.Application.Common.ISO20022 import ResException, ResBadRequestException
from src.Infrastructure.DependencyInjection import get_obtener_container_fastapi, DIContainer
from src.Domain.Exceptions import (
    ErrorValidacion,
    ErrorDocumentoInvalido
)
from src.Infrastructure.Telemetry.Tracer import trace_async_function
from src.WebApi.Middleware.MetricsMiddleware import ValidationMetricsMiddleware

router = APIRouter(
    tags=["Validacion Completa Op1 - firmas manuscritas + OCR"],
    responses={
        400: {"model": ResBadRequestException, "description": "Error de validacion"},
        404: {"model": ResBadRequestException, "description": "Recurso no encontrado"},
        500: {"model": ResException, "description": "Error interno del servidor"}
    }
)

Logger = logging.getLogger(__name__)

MEDIA_TYPE_JSON = "application/json"


class ValidacionCompletaOp1Controller(BaseController):
    """
    Controlador REST para validación completa Op1: Detección de firmas manustritas + OCR en paralelo.
    
    Expone endpoint que ejecuta ambos procesos simultáneamente para optimizar
    el tiempo de respuesta al cliente.
    """
    
    def __init__(self, mediator: IMediator):
        """
        Inicializa el controlador con sus dependencias.
        
        Args:
            mediator: Mediador para ejecutar comandos
        """
        super().__init__()
        
        if not mediator:
            raise ValueError("El Mediator no puede ser None")
        
        self._mediator = mediator
        self._logger = logging.getLogger(__name__)
    
    async def add_validar_documento_completo(
        self,
        command: ValidacionCompletaOp1Command,
        str_request_id: str = None
    ) -> ResValidacionCompletaOp1:
        """
        Procesa validación completa (firmas manustritas + OCR) en paralelo.
        
        Args:
            command: Comando con datos del documento
            str_request_id: ID único de la petición
            
        Returns:
            ResValidacionCompletaOp1: Resultado consolidado de ambos procesos
        """
        try:
            if not command:
                raise ErrorValidacion("El comando no puede estar vacio")
            
            self._logger.debug(f"Iniciando validacion completa Op1, Request ID: {str_request_id}")
            
            respuesta = await self.mediator.add_send(command)
            
            self._logger.debug("Validacion completa Op1 completada exitosamente")
            
            return respuesta
        
        except ErrorValidacion as exc_validacion:
            self._logger.error(f"Error de validacion: {exc_validacion}", exc_info=True)
            raise
        
        except ErrorDocumentoInvalido as exc_dominio:
            self._logger.error(f"Error de documento: {exc_dominio}", exc_info=True)
            raise
        
        except Exception as exc_general:
            self._logger.error(f"Error inesperado: {exc_general}", exc_info=True)
            raise


def get_obtener_controlador(
    obj_container: DIContainer = Depends(get_obtener_container_fastapi)
) -> ValidacionCompletaOp1Controller:
    """
    Factory para crear el controlador con inyección de dependencias.
    
    Args:
        obj_container: Contenedor de dependencias
        
    Returns:
        ValidacionCompletaOp1Controller: Instancia configurada
    """
    mediator: IMediator = obj_container.get_obtener_servicio("Mediator")
    return ValidacionCompletaOp1Controller(mediator=mediator)


def get_wslogs_service(
    obj_container: DIContainer = Depends(get_obtener_container_fastapi)
) -> WsLogsResponseService:
    """
    Factory function para inyectar WsLogsResponseService.
    
    Args:
        obj_container: Contenedor de dependencias
        
    Returns:
        WsLogsResponseService: Servicio para preparar respuestas wsLogs
    """
    return obj_container.get_obtener_servicio("wslogs_response_service")


@router.post(
    "/validacion_documento_completo_op1",
    name="validacion_documento_completo_op1",
    response_model=ResValidacionCompletaOp1,
    status_code=status.HTTP_200_OK,
    summary="Validar documento completo (firmas manuscritas + OCR) en paralelo",
    description="Ejecuta detección de firmas manuscritas y validación OCR simultáneamente para optimizar tiempo de respuesta. Combina YOLO + Tesseract OCR en ejecución paralela.",
    responses={
        200: {"description": "Validación completa procesada exitosamente"},
        400: {"description": "Error en los datos enviados"},
        422: {"description": "Error de validación"},
        500: {"description": "Error interno del servidor"}
    }
)
@trace_async_function(str_span_name="endpoint.ValidacionCompletaOp1")
async def add_validar_documento_completo_op1(
    request: Request,
    command: ValidacionCompletaOp1Command,
    controlador: ValidacionCompletaOp1Controller = Depends(get_obtener_controlador),
    wslogs_service: WsLogsResponseService = Depends(get_wslogs_service)
) -> ResValidacionCompletaOp1:
    """
    Endpoint para validación completa Op1: firmas manustritas + OCR en paralelo.
    
    Args:
        request: Objeto Request de FastAPI
        command: Comando con datos del documento
        controlador: Controlador inyectado automáticamente
        wslogs_service: Servicio para preparar respuestas wsLogs
        
    Returns:
        ResValidacionCompletaOp1: Resultado consolidado con métricas de paralelización
    """
    import logging
    import traceback
    logger = logging.getLogger(__name__)
    
    try:
        str_request_id = f"req_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')}"
        logger.debug(f"Request completo Op1 recibido, ID: {str_request_id}")
        
        request.state.request_command = command
        
        # Registrar métricas de negocio
        with ValidationMetricsMiddleware(document_type="complete_validation"):
            resultado = await controlador.add_validar_documento_completo(command, str_request_id)
        logger.debug("Request completo Op1 procesado exitosamente")
        
        resultado_dict = resultado.model_dump(mode='json')
        
        # Usar WsLogsResponseService para preparar respuesta (ambos: imagenes + texto)
        return wslogs_service.preparar_respuesta(resultado_dict, request, "ambos")
    
    except ErrorValidacion as exc_validacion:
        logger.error(f"ErrorValidacion capturado: {exc_validacion}", exc_info=True)
        return controlador.crear_respuesta_error_validacion(request, str(exc_validacion))
    
    except ErrorDocumentoInvalido as exc_dominio:
        logger.error(f"ErrorDocumentoInvalido capturado: {exc_dominio}", exc_info=True)
        return controlador.crear_respuesta_error_procesamiento(request, str(exc_dominio))
    
    except Exception as exc:
        logger.error(f"EXCEPCION GENERAL CAPTURADA: {type(exc).__name__}: {exc}")
        logger.error(f"Traceback completo:\n{traceback.format_exc()}")
        return controlador.crear_respuesta_error_interno(request, exc)
