import logging
from typing import Optional
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, status, Request
from fastapi.responses import JSONResponse
from src.Application.Common.MediaTr.Mediator import IMediator
from src.WebApi.Controllers.BaseController import BaseController
from src.WebApi.Common.Services.WsLogsResponseService import WsLogsResponseService
from src.Application.Features.DeteccionFirmaManuscrita import (
    DeteccionFirmaManuscritaCommand,
    ResDeteccionFirmaManuscrita
)
from src.Application.Common.ISO20022 import ResException, ResBadRequestException
from src.Infrastructure.DependencyInjection import get_obtener_container_fastapi, DIContainer
from src.Domain.Exceptions import (
    ErrorDominio, 
    ErrorValidacion, 
    ErrorDocumentoInvalido,
    ErrorAnalisisDocumento
)
from src.Infrastructure.Telemetry.Tracer import trace_async_function
from src.WebApi.Middleware.MetricsMiddleware import ValidationMetricsMiddleware

# Router para los endpoints de deteccion de firmas
router = APIRouter(
    tags=["Deteccion de Firmas Manuscritas"],
    responses={
        400: {"model": ResBadRequestException, "description": "Error de validacion"},
        404: {"model": ResBadRequestException, "description": "Recurso no encontrado"},
        500: {"model": ResException, "description": "Error interno del servidor"}
    }
)

Logger = logging.getLogger(__name__)

# Constante para media type
MEDIA_TYPE_JSON = "application/json"

class DeteccionFirmaManuscritaControlador(BaseController):
    """
    Controlador REST para la deteccion de firmas manuscritas en documentos.

    Expone endpoints para el analisis de documentos PDF e imagenes,
    proporcionando deteccion automatizada de firmas manuscritas.
    """

    def __init__(self, mediator: IMediator):
        """
        Inicializa el controlador con sus dependencias.

        Args:
            mediator (IMediator): Mediador para ejecutar comandos y consultas.
        """
        super().__init__()

        if not mediator:
            raise ValueError("El Mediator no puede ser None")

        self._mediator = mediator
        self._logger = logging.getLogger(__name__)

    def _log_inicio_deteccion(self, command: DeteccionFirmaManuscritaCommand, str_request_id: Optional[str]):
        """
        Registra el inicio de la deteccion de firmas.

        Args:
            command (DeteccionFirmaManuscritaCommand): Comando de deteccion.
            str_request_id (Optional[str]): Identificador unico de la peticion.
        """

    def _log_completado(self, command: DeteccionFirmaManuscritaCommand, respuesta, str_request_id: Optional[str]):
        """
        Registra la finalizacion exitosa de la deteccion.

        Args:
            command (DeteccionFirmaManuscritaCommand): Comando de deteccion.
            respuesta (Any): Respuesta del analisis.
            str_request_id (Optional[str]): Identificador unico de la peticion.
        """

    def _log_error(self, command, error: Exception, str_request_id=None, nivel: str = "warning"):
        """Delegación a BaseController.log_error para compatibilidad."""
        self.log_error(command, error, str_request_id, nivel)

    async def add_detectar_firmas_manuscritas(
        self,
        command: DeteccionFirmaManuscritaCommand,
        str_request_id: Optional[str] = None
    ) -> ResDeteccionFirmaManuscrita:
        """
        Procesa la deteccion de firmas manuscritas en un documento.

        Args:
            command (DeteccionFirmaManuscritaCommand): Comando con los datos del documento a analizar.
            str_request_id (Optional[str]): Identificador unico de la peticion.

        Returns:
            ResDeteccionFirmaManuscrita: Resultado del analisis con las firmas detectadas.
        """
        try:
            if not command:
                raise ErrorValidacion("El comando no puede estar vacio")

            self._log_inicio_deteccion(command, str_request_id)

            respuesta = await self.mediator.add_send(command)

            self._log_completado(command, respuesta, str_request_id)

            return respuesta

        except ErrorValidacion as exc_validacion:
            self._log_error(command, exc_validacion, str_request_id)
            raise

        except (ErrorDocumentoInvalido, ErrorAnalisisDocumento) as exc_dominio:
            self._log_error(command, exc_dominio, str_request_id)
            raise

        except Exception as exc_general:
            self._log_error(command, exc_general, str_request_id, nivel="error")
            raise


def get_obtener_controlador(obj_container: DIContainer = Depends(get_obtener_container_fastapi)) -> DeteccionFirmaManuscritaControlador:
    """
    Factory function para crear el controlador con inyeccion de dependencias.

    Args:
        obj_container (DIContainer, opcional): Contenedor de dependencias.

    Returns:
        DeteccionFirmaManuscritaControlador: Instancia configurada del controlador.
    """
    mediator: IMediator = obj_container.get_obtener_servicio("Mediator")
    return DeteccionFirmaManuscritaControlador(mediator=mediator)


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
    "/deteccion_firma_manuscrita",
    # Alias para compatibilidad con convención PascalCase de otros servicios
    # Ambas rutas funcionan: /deteccion_firma_manuscrita y /DeteccionFirmaManuscrita
    name="deteccion_firma_manuscrita",
    response_model=ResDeteccionFirmaManuscrita,
    status_code=status.HTTP_200_OK,
    summary="Detectar firmas manuscritas en documentos",
    description="Analiza documentos PDF o imagenes para detectar firmas manuscritas y cuenta el numero de firmas distintas encontradas",
    responses={
        200: {"description": "Analisis completado exitosamente"},
        400: {"description": "Error en los datos enviados"},
        422: {"description": "Error de validacion"},
        500: {"description": "Error interno del servidor"}
    }
)
@trace_async_function(str_span_name="endpoint.DeteccionFirmaManuscrita")
async def add_detectar_firmas_manuscritas(
    request: Request,
    command: DeteccionFirmaManuscritaCommand,
    controlador: DeteccionFirmaManuscritaControlador = Depends(get_obtener_controlador),
    wslogs_service: WsLogsResponseService = Depends(get_wslogs_service)
) -> ResDeteccionFirmaManuscrita:
    """
    Endpoint para detectar firmas manuscritas en documentos.

    Args:
        command (DeteccionFirmaManuscritaCommand): Datos del documento a analizar.
        controlador (DeteccionFirmaManuscritaControlador): Controlador inyectado automaticamente.
        wslogs_service: Servicio para preparar respuestas wsLogs

    Returns:
        ResDeteccionFirmaManuscrita: Resultado del analisis con firmas detectadas y metricas.
    """
    try:
        str_request_id = f"req_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')}"

        # GUARDAR command original en request.state para AuditMiddleware (sin leer body en middleware)
        request.state.request_command = command
        
        # Registrar métricas de negocio
        with ValidationMetricsMiddleware(document_type="signature_detection"):
            resultado = await controlador.add_detectar_firmas_manuscritas(command, str_request_id)
        
        # Serializar UNA SOLA VEZ
        resultado_dict = resultado.model_dump(mode='json')
        
        # Usar WsLogsResponseService para preparar respuesta
        return wslogs_service.preparar_respuesta(resultado_dict, request, "imagenes")

    except ErrorValidacion as exc_validacion:
        return controlador.crear_respuesta_error_validacion(request, str(exc_validacion))

    except (ErrorDocumentoInvalido, ErrorAnalisisDocumento) as exc_dominio:
        return controlador.crear_respuesta_error_procesamiento(request, str(exc_dominio))

    except Exception as exc:
        return controlador.crear_respuesta_error_interno(request, exc)

