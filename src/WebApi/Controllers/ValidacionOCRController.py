import logging
from typing import Dict, Any, Optional
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status, Request
from fastapi.responses import JSONResponse

from src.Application.Common.MediaTr.Mediator import IMediator
from src.WebApi.Controllers.BaseController import BaseController
from src.WebApi.Common.Services.WsLogsResponseService import WsLogsResponseService
from src.Application.Features.ValidacionOCR import (
    ValidacionOCRCommand,
    ResValidacionOCR
)
from src.Application.Common.ISO20022 import ResException, ResBadRequestException
from src.Infrastructure.DependencyInjection import get_obtener_container_fastapi, DIContainer
from src.Domain.Exceptions import (
    ErrorDominio,
    ErrorValidacion,
    ErrorDocumentoInvalido
)
from src.Infrastructure.Telemetry.Tracer import trace_async_function
from src.WebApi.Middleware.MetricsMiddleware import ValidationMetricsMiddleware

router = APIRouter(
    tags=["Validacion OCR de Documentos"],
    responses={
        400: {"model": ResBadRequestException, "description": "Error de validacion"},
        404: {"model": ResBadRequestException, "description": "Recurso no encontrado"},
        500: {"model": ResException, "description": "Error interno del servidor"}
    }
)

Logger = logging.getLogger(__name__)

MEDIA_TYPE_JSON = "application/json"


class ValidacionOCRController(BaseController):
    """
    Controlador REST para la validacion OCR de documentos.
    
    Expone endpoints para el analisis de documentos PDF e imagenes,
    proporcionando extraccion automatizada de texto mediante OCR.
    """
    
    def __init__(self, mediator: IMediator):
        """
        Inicializa el controlador con sus dependencias.
        
        Args:
            mediator: Mediador para ejecutar comandos y consultas
        """
        super().__init__()
        
        if not mediator:
            raise ValueError("El Mediator no puede ser None")
        
        self._mediator = mediator
        self._logger = logging.getLogger(__name__)
    
    def _log_inicio_validacion(
        self,
        command: ValidacionOCRCommand,
        str_request_id: Optional[str]
    ):
        """Registra el inicio de la validacion OCR"""
        pass
    
    def _log_completado(
        self,
        command: ValidacionOCRCommand,
        respuesta,
        str_request_id: Optional[str]
    ):
        """Registra la finalizacion exitosa de la validacion"""
        pass
    
    def _log_error(
        self,
        command,
        error: Exception,
        str_request_id=None,
        nivel: str = "warning"
    ):
        """Delegación a BaseController.log_error para compatibilidad."""
        self.log_error(command, error, str_request_id, nivel)
    
    async def add_validar_ocr_documento(
        self,
        command: ValidacionOCRCommand,
        str_request_id: Optional[str] = None
    ) -> ResValidacionOCR:
        """
        Procesa la validacion OCR de un documento.
        
        Args:
            command: Comando con los datos del documento a analizar
            str_request_id: Identificador unico de la peticion
            
        Returns:
            ResValidacionOCR: Resultado del analisis con texto extraido
        """
        try:
            if not command:
                raise ErrorValidacion("El comando no puede estar vacio")
            
            self._log_inicio_validacion(command, str_request_id)
            
            respuesta = await self.mediator.add_send(command)
            
            self._log_completado(command, respuesta, str_request_id)
            
            return respuesta
        
        except ErrorValidacion as exc_validacion:
            self._log_error(command, exc_validacion, str_request_id)
            raise
        
        except ErrorDocumentoInvalido as exc_dominio:
            self._log_error(command, exc_dominio, str_request_id)
            raise
        
        except Exception as exc_general:
            self._log_error(command, exc_general, str_request_id, nivel="error")
            raise


def get_obtener_controlador(
    obj_container: DIContainer = Depends(get_obtener_container_fastapi)
) -> ValidacionOCRController:
    """
    Factory function para crear el controlador con inyeccion de dependencias.
    
    Args:
        obj_container: Contenedor de dependencias
        
    Returns:
        ValidacionOCRController: Instancia configurada del controlador
    """
    mediator: IMediator = obj_container.get_obtener_servicio("Mediator")
    return ValidacionOCRController(mediator=mediator)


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
    "/validacion_ocr_documento",
    name="validacion_ocr_documento",
    response_model=ResValidacionOCR,
    status_code=status.HTTP_200_OK,
    summary="Validar documento con OCR",
    description="Extrae y valida texto de documentos PDF o imagenes usando Tesseract OCR 5.x optimizado para español",
    responses={
        200: {"description": "Analisis OCR completado exitosamente"},
        400: {"description": "Error en los datos enviados"},
        422: {"description": "Error de validacion"},
        500: {"description": "Error interno del servidor"}
    }
)
@trace_async_function(str_span_name="endpoint.ValidacionOCR")
async def add_validar_ocr_documento(
    request: Request,
    command: ValidacionOCRCommand,
    controlador: ValidacionOCRController = Depends(get_obtener_controlador),
    wslogs_service: WsLogsResponseService = Depends(get_wslogs_service)
) -> ResValidacionOCR:
    """
    Endpoint para validacion OCR de documentos.
    
    Args:
        command: Datos del documento a analizar
        controlador: Controlador inyectado automaticamente
        wslogs_service: Servicio para preparar respuestas wsLogs
        
    Returns:
        ResValidacionOCR: Resultado del analisis con texto extraido y metricas
    """
    import logging
    import traceback
    logger = logging.getLogger(__name__)
    
    try:
        str_request_id = f"req_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')}"
        logger.debug(f"Request OCR recibido, ID: {str_request_id}")
        
        request.state.request_command = command
        
        # Registrar métricas de negocio
        with ValidationMetricsMiddleware(document_type="ocr_validation"):
            resultado = await controlador.add_validar_ocr_documento(command, str_request_id)
        logger.debug("Request OCR completado exitosamente")
        
        resultado_dict = resultado.model_dump(mode='json')
        
        # Usar WsLogsResponseService para preparar respuesta
        return wslogs_service.preparar_respuesta(resultado_dict, request, "texto")
    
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
