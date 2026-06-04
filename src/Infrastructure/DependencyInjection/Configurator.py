"""
Configuracion y registro de dependencias para la inyeccion de dependencias.

Este modulo define funciones y wrappers para inicializar y registrar servicios en el contenedor DI.
"""

import asyncio
import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

from src.Infrastructure.DependencyInjection.Container import DIContainer, ILifecycleManager
from src.Infrastructure.Config import (
    get_obtener_configuracion_sistema
)

from src.Application.Common.Config.FactoryConfiguration import (
    get_obtener_configuracion_negocio
)

# Importar Services
from src.Infrastructure.MLServices.DetectorFirmasML import DetectorFirmasYOLO
from src.Infrastructure.MLServices.ProcesadorDocumentosPDFML import ProcesadorDocumentosPDF
from src.Infrastructure.MLServices.ProcesadorOCRML import ProcesadorOCRML
from src.Infrastructure.Optimization.ModelKeepWarmService import ModelKeepWarmService
from src.Infrastructure.Optimization.OCRKeepWarmService import OCRKeepWarmService
from src.Domain.Services.DeteccionFirmasService import ServicioDeteccionFirmas
from src.Application.Common.Services.DocumentFileManager import DocumentFileManager
from src.Application.Common.Services.ProcesamientoOCRService import ProcesamientoOCRService
from src.WebApi.Common.Services.WsLogsResponseService import WsLogsResponseService
from src.Domain.Services.AnalisisDocumentoService import ServicioAnalisisDocumento
from src.Domain.Services.ValidacionService import ServicioValidacion
from src.Domain.Services.ValidacionOCRService import ValidacionOCRService
from src.Domain.Services.GeneradorMensajesService import GeneradorMensajesService
from src.Infrastructure.Security.Authentication.JwtHandler import JWTHandler
from src.Infrastructure.Security.Authentication.PasswordHandler import PasswordHandler
from src.Infrastructure.Security.Authentication.AuthService import AuthService
from src.Infrastructure.Security.ServicioCifradoConexiones import ServicioCifradoConexiones
from src.Infrastructure.Cache.CacheRedisService import ServicioCacheRedis
from src.Infrastructure.Telemetry.TelemetriaAdapter import TelemetriaAdapter, LoggingAdapter
from src.Application.Common.MediaTr.Factory import MediatrFactory
from src.Application.Common.MediaTr.Mediator import IMediator
from src.Application.Features.DeteccionFirmaManuscrita.ReqDeteccionFirmaManuscrita import DeteccionFirmaManuscritaCommand
from src.Application.Features.DeteccionFirmaManuscrita.ResDeteccionFirmaManuscrita import ResDeteccionFirmaManuscrita
from src.Application.Features.DeteccionFirmaManuscrita.DeteccionFirmaManuscritaHandler import DeteccionFirmaManuscritaCommandHandler
from src.Application.Features.ValidacionOCR.ReqValidacionOCR import ValidacionOCRCommand
from src.Application.Features.ValidacionOCR.ResValidacionOCR import ResValidacionOCR
from src.Application.Features.ValidacionOCR.ValidacionOCRHandler import ValidacionOCRHandler
from src.Application.Features.ValidacionCompletaOp1.ReqValidacionCompletaOp1 import ValidacionCompletaOp1Command
from src.Application.Features.ValidacionCompletaOp1.ResValidacionCompletaOp1 import ResValidacionCompletaOp1
from src.Application.Features.ValidacionCompletaOp1.ValidacionCompletaOp1Handler import ValidacionCompletaOp1Handler

# Importar Ports y Adapters para wsLogs
from src.Domain.Ports.ILogsService import ILogsService
from src.Infrastructure.Services import WsLogsService

# Importar Ports y Adapters para HttpService
from src.Domain.Ports.HttpServicePort import IHttpService
from src.Infrastructure.Services.HttpService import HttpService


class ServicioCacheRedisWrapper(ILifecycleManager):
    """
    Wrapper para ServicioCacheRedis que implementa ILifecycleManager.

    Proporciona metodos para inicializar y finalizar la conexion Redis.

    Args:
        obj_servicio_cache (ServicioCacheRedis): Servicio de cache Redis.
    """
    
    def __init__(self, obj_servicio_cache: ServicioCacheRedis):
        """Inicializa el wrapper con el servicio Redis.

        Args:
            obj_servicio_cache (ServicioCacheRedis): Servicio de cache Redis.
        """
        self.obj_servicio_cache = obj_servicio_cache
    
    async def add_inicializar(self) -> None:
        """
        Inicializa la conexion Redis si esta habilitada.
        """
        if hasattr(self.obj_servicio_cache, 'obj_config') and self.obj_servicio_cache.obj_config.bln_redis_enabled:
            try:
                self.obj_servicio_cache.add_inicializar_conexion()
            except Exception as exc:
                # Redis no disponible - la aplicación puede continuar sin cache
                logger.warning(f" No se pudo conectar a Redis: {str(exc)}")
    
    async def add_finalizar(self) -> None:
        """
        Cierra la conexion Redis y libera el pool de conexiones.
        """
        if hasattr(self.obj_servicio_cache, 'add_finalizar'):
            # Ejecutar en loop (es un método sync, no async)
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self.obj_servicio_cache.add_finalizar)
    
    def __getattr__(self, name):
        """
        Delega todos los atributos al servicio Redis real.

        Args:
            name (str): Nombre del atributo.

        Returns:
            Any: Valor del atributo solicitado.
        """
        return getattr(self.obj_servicio_cache, name)


class DetectorFirmasWrapper(ILifecycleManager):
    """
    Wrapper para DetectorFirmasUltralytics que implementa ILifecycleManager.

    Proporciona metodos para inicializar y limpiar recursos del detector.

    Args:
        obj_detector: Detector de firmas (Ultralytics o YOLO).
    """
    
    def __init__(self, obj_detector):
        """Inicializa el wrapper con el detector de firmas.

        Args:
            obj_detector: Detector de firmas (Ultralytics o YOLO).
        """
        self.obj_detector = obj_detector
        self._configuracion = None
    
    async def add_inicializar(self) -> None:
        """
        Inicializa el modelo YOLO cargando el archivo ONNX.
        """
        if self._configuracion is None:
            self._configuracion = get_obtener_configuracion_sistema()
        
        # DetectorFirmasYOLO necesita cargar el modelo explícitamente
        if hasattr(self.obj_detector, 'add_inicializar_modelo'):
            str_modelo_path = self._configuracion.obj_ia.str_modelo_path
            await self.obj_detector.add_inicializar_modelo(str_modelo_path)
    
    async def add_finalizar(self) -> None:
        """
        Limpia los recursos del detector (ThreadPoolExecutor, modelo ONNX).
        """
        if hasattr(self.obj_detector, 'add_liberar_recursos'):
            try:
                self.obj_detector.add_liberar_recursos()
            except Exception as exc:
                logger.warning(f"Error liberando recursos del detector: {exc}")
    
    def __getattr__(self, name):
        """
        Delega todos los atributos al detector real.

        Args:
            name (str): Nombre del atributo.

        Returns:
            Any: Valor del atributo solicitado.
        """
        return getattr(self.obj_detector, name)


class ProcesadorOCRMLWrapper(ILifecycleManager):
    """
    Wrapper para ProcesadorOCRML que implementa ILifecycleManager.

    Garantiza la liberación del ThreadPoolExecutor global de OCR al cerrar la aplicación.
    """
    
    def __init__(self, obj_procesador):
        self.obj_procesador = obj_procesador
    
    async def add_inicializar(self) -> None:
        pass  # La precarga se hace en la factory
    
    async def add_finalizar(self) -> None:
        if hasattr(self.obj_procesador, 'add_liberar_recursos'):
            try:
                self.obj_procesador.add_liberar_recursos()
            except Exception as exc:
                logger.warning(f"Error liberando recursos OCR: {exc}")
    
    def __getattr__(self, name):
        return getattr(self.obj_procesador, name)


class HttpServiceWrapper(ILifecycleManager):
    """
    Wrapper para HttpService que implementa ILifecycleManager.

    Garantiza el cierre del httpx.AsyncClient al finalizar la aplicación.
    """
    
    def __init__(self, obj_service):
        self.obj_service = obj_service
    
    async def add_inicializar(self) -> None:
        # No initialization needed; lifecycle is managed by the wrapped HttpService
        pass
    
    async def add_finalizar(self) -> None:
        if hasattr(self.obj_service, 'add_cerrar'):
            try:
                await self.obj_service.add_cerrar()
            except Exception as exc:
                logger.warning(f"Error cerrando HttpService: {exc}")
    
    def __getattr__(self, name):
        return getattr(self.obj_service, name)


def add_configurar_servicios_produccion(obj_container: DIContainer) -> None:
    """Configura todos los servicios para el entorno de produccion.

    Args:
        obj_container (DIContainer): Contenedor de dependencias.
    """
    
    # 1. Configuraciones
    obj_container.add_registrar_servicio(
        "configuracion_sistema",
        lambda: get_obtener_configuracion_sistema(),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    obj_container.add_registrar_servicio(
        "configuracion_negocio", 
        lambda: get_obtener_configuracion_negocio(),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    # 2. Servicios de Infraestructura - Seguridad
    obj_container.add_registrar_servicio(
        "JwtHandler",
        lambda: _crear_jwt_handler(obj_container),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    obj_container.add_registrar_servicio(
        "PasswordHandler",
        lambda: PasswordHandler(),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    obj_container.add_registrar_servicio(
        "AuthService",
        lambda: _crear_auth_service(obj_container),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    obj_container.add_registrar_servicio(
        "ServicioCifradoConexiones",
        lambda: ServicioCifradoConexiones(
            obj_config_redis=None  # No usar DI para config_redis, se obtiene internamente
        ),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    # 3. Servicios de Infraestructura - Cache
    obj_container.add_registrar_servicio(
        "cache_redis",
        lambda: _crear_servicio_cache(obj_container),
        bln_singleton=True,
        bln_requires_async_init=True
    )
    
    # 3.5. Servicio de Limpieza Automática
    obj_container.add_registrar_servicio(
        "cleanup_service",
        lambda: _crear_cleanup_service(obj_container),
        bln_singleton=True,
        bln_requires_async_init=True
    )
    
    # 3.6. Servicios Compartidos - Application
    obj_container.add_registrar_servicio(
        "document_file_manager",
        lambda: DocumentFileManager(),
        bln_singleton=False,  # Nueva instancia por request para gestión de archivos
        bln_requires_async_init=False
    )
    
    # 3.7. Servicios Compartidos - WebApi
    obj_container.add_registrar_servicio(
        "wslogs_response_service",
        lambda: WsLogsResponseService(
            configuracion_sistema=obj_container.get_obtener_servicio("configuracion_sistema")
        ),
        bln_singleton=True,  # Singleton porque solo lee configuración
        bln_requires_async_init=False
    )
    
    # 4. Servicios de Infraestructura - ML
    obj_container.add_registrar_servicio(
        "detector_firmas",
        lambda: _crear_detector_firmas(obj_container),
        bln_singleton=True,
        bln_requires_async_init=True
    )
    
    obj_container.add_registrar_servicio(
        "procesador_documentos",
        lambda: _crear_procesador_documentos(obj_container),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    obj_container.add_registrar_servicio(
        "procesador_ocr",
        lambda: _crear_procesador_ocr(obj_container),
        bln_singleton=True,
        bln_requires_async_init=True  # Precarga Tesseract OCR al iniciar
    )
    
    # 4.5. Servicio de Keep-Warm para modelos ML
    obj_container.add_registrar_servicio(
        "ModelKeepWarmService",
        lambda: _crear_model_keep_warm_service(obj_container),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    # 4.6. Servicio de Keep-Warm para OCR (Tesseract)
    obj_container.add_registrar_servicio(
        "OCRKeepWarmService",
        lambda: _crear_ocr_keep_warm_service(obj_container),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    # 4.7. Servicio compartido de procesamiento OCR (Application layer)
    obj_container.add_registrar_servicio(
        "ocr_processing_service",
        lambda: _crear_ocr_processing_service(obj_container),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    # 5. Servicios de Dominio
    obj_container.add_registrar_servicio(
        "DeteccionFirmasService",
        lambda: _crear_servicio_deteccion_firmas(obj_container),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    obj_container.add_registrar_servicio(
        "AnalisisDocumentoService",
        lambda: _crear_servicio_analisis_documento(obj_container),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    obj_container.add_registrar_servicio(
        "ValidacionOCRService",
        lambda: _crear_servicio_validacion_ocr(obj_container),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    # 6. Servicios de Telemetría y Logging (NUEVOS)
    obj_container.add_registrar_servicio(
        "telemetria_service",
        lambda: _crear_telemetria_service(),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    obj_container.add_registrar_servicio(
        "logging_service",
        lambda: _crear_logging_service(),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    # 6.5. Servicio de wsLogs (ILogsService  LogsServiceAdapter)
    # Registro como Singleton opcional (puede estar None si wsLogs no está disponible)
    obj_container.add_registrar_servicio(
        "logs_service",
        lambda: _crear_logs_service(),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    # 6.6. Servicio HTTP genérico (IHttpService  HttpService)
    # Servicio para comunicación con APIs externas
    obj_container.add_registrar_servicio(
        "http_service",
        lambda: _crear_http_service(),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    # 7. Servicios de Validación (NUEVOS)
    obj_container.add_registrar_servicio(
        "validacion_service",
        lambda: _crear_validacion_service(),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    # 7.5. Servicio de Generación de Mensajes de Validación
    obj_container.add_registrar_servicio(
        "generador_mensajes_service",
        lambda: GeneradorMensajesService(),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    

    
    # 8. Mediator
    obj_container.add_registrar_servicio(
        "Mediator",
        lambda: _crear_mediator(obj_container),
        bln_singleton=True,
        bln_requires_async_init=False
    )


def add_configurar_servicios_test(obj_container: DIContainer) -> None:
    """Configura servicios para testing con configuraciones seguras.

    Args:
        obj_container (DIContainer): Contenedor de dependencias.
    """
    
    # Usar configuraciones de test
    obj_container.add_registrar_servicio(
        "configuracion_sistema",
        lambda: _crear_configuracion_test(),
        bln_singleton=True,
        bln_requires_async_init=False
    )
    
    # Para testing, usar Services reales pero con configuraciones de test
    add_configurar_servicios_produccion(obj_container)


# Funciones Factory para crear servicios
def _crear_jwt_handler(obj_container: DIContainer) -> JWTHandler:
    """Crea el manejador de JWT con la configuracion del sistema.

    Args:
        obj_container (DIContainer): Contenedor de dependencias.

    Returns:
        JWTHandler: Manejador de JWT configurado.
    """
    obj_config = obj_container.get_obtener_servicio("configuracion_sistema")
    return JWTHandler(
        str_secret_key=obj_config.obj_seguridad.str_jwt_secret_key,
        str_algorithm=obj_config.obj_seguridad.str_jwt_algorithm,
        int_access_token_expire_minutes=obj_config.obj_seguridad.int_jwt_access_token_expire_minutes,
        int_refresh_token_expire_days=obj_config.obj_seguridad.int_jwt_refresh_token_expire_days
    )


def _crear_auth_service(obj_container: DIContainer) -> AuthService:
    """Crea el servicio de autenticacion.

    Args:
        obj_container (DIContainer): Contenedor de dependencias.

    Returns:
        AuthService: Servicio de autenticacion configurado.
    """
    obj_jwt_handler = obj_container.get_obtener_servicio("JwtHandler")
    obj_password_handler = obj_container.get_obtener_servicio("PasswordHandler")
    return AuthService(obj_jwt_handler, obj_password_handler)


def _crear_servicio_cache(obj_container: DIContainer) -> ServicioCacheRedisWrapper:
    """Crea el servicio de cache Redis con soporte para cifrado de conexiones.

    Args:
        obj_container (DIContainer): Contenedor de dependencias.

    Returns:
        ServicioCacheRedisWrapper: Wrapper del servicio de cache Redis.
    """
    obj_config = obj_container.get_obtener_servicio("configuracion_sistema")
    
    # Intentar obtener ServicioCifradoConexiones si está disponible
    try:
        obj_servicio_cifrado = obj_container.get_obtener_servicio("ServicioCifradoConexiones")
    except KeyError:
        # Si no está registrado, continuar sin él (fallback a configuración individual)
        obj_servicio_cifrado = None
    
    obj_servicio_redis = ServicioCacheRedis(
        obj_config.obj_redis_config,
        obj_servicio_cifrado
    )
    return ServicioCacheRedisWrapper(obj_servicio_redis)


class CleanupServiceWrapper(ILifecycleManager):
    """
    Wrapper para CleanupService que implementa ILifecycleManager.

    Args:
        cleanup_service: Instancia de CleanupService.
    """
    
    def __init__(self, cleanup_service):
        self.cleanup_service = cleanup_service
    
    async def add_inicializar(self) -> None:
        """
        Inicia el servicio de limpieza en background.
        """
        await self.cleanup_service.start()
    
    async def add_finalizar(self) -> None:
        """
        Detiene el servicio de limpieza.
        """
        await self.cleanup_service.stop()
    
    def __getattr__(self, name):
        """
        Delega todos los atributos al servicio real.

        Args:
            name (str): Nombre del atributo.

        Returns:
            Any: Valor del atributo solicitado.
        """
        return getattr(self.cleanup_service, name)


def _crear_cleanup_service(obj_container: DIContainer) -> CleanupServiceWrapper:
    """Crea el servicio de limpieza automática.

    Args:
        obj_container (DIContainer): Contenedor de dependencias.

    Returns:
        CleanupServiceWrapper: Wrapper del servicio de limpieza.
    """
    from src.Infrastructure.Services.CleanupService import CleanupService
    
    obj_config = obj_container.get_obtener_servicio("configuracion_sistema")
    cleanup_config = obj_config.obj_cleanup_config
    
    cleanup_service = CleanupService(
        temp_dir=cleanup_config.str_temp_dir,
        logs_dir=cleanup_config.str_logs_dir,
        temp_max_age_hours=cleanup_config.int_temp_max_age_hours,
        logs_max_age_days=cleanup_config.int_logs_max_age_days,
        cleanup_interval_hours=cleanup_config.int_cleanup_interval_hours,
        enabled=cleanup_config.bln_enabled
    )
    
    return CleanupServiceWrapper(cleanup_service)


def _crear_detector_firmas(obj_container: DIContainer) -> DetectorFirmasWrapper:
    """Crea el detector de firmas YOLO.

    Args:
        obj_container (DIContainer): Contenedor de dependencias.

    Returns:
        DetectorFirmasWrapper: Wrapper del detector de firmas YOLO.
    """
    obj_config = obj_container.get_obtener_servicio("configuracion_sistema")
    
    # Obtener keep-warm service para que el detector notifique inferencias reales
    keep_warm_service = obj_container.get_obtener_servicio("ModelKeepWarmService")
    
    # Usar DetectorFirmasYOLO
    obj_detector = DetectorFirmasYOLO(
        configuracion=obj_config,
        keep_warm_service=keep_warm_service
    )
    
    return DetectorFirmasWrapper(obj_detector)


def _crear_procesador_documentos(obj_container: DIContainer) -> ProcesadorDocumentosPDF:
    """Crea el procesador de documentos PDF.

    Args:
        obj_container (DIContainer): Contenedor de dependencias.

    Returns:
        ProcesadorDocumentosPDF: Procesador de documentos PDF configurado.
    """
    obj_config = obj_container.get_obtener_servicio("configuracion_sistema")
    return ProcesadorDocumentosPDF(obj_config)


def _crear_model_keep_warm_service(obj_container: DIContainer) -> ModelKeepWarmService:
    """Crea el servicio de keep-warm para modelos ML.

    Args:
        obj_container (DIContainer): Contenedor de dependencias.

    Returns:
        ModelKeepWarmService: Servicio configurado para mantener modelos activos.
    """
    obj_config = obj_container.get_obtener_servicio("configuracion_sistema")
    
    # Pasar factory function para obtener detector de forma lazy (después de inicialización async)
    def get_detector():
        return obj_container.get_obtener_servicio("detector_firmas")
    
    return ModelKeepWarmService(obj_config, get_detector)


def _crear_ocr_keep_warm_service(obj_container: DIContainer) -> OCRKeepWarmService:
    """Crea el servicio de keep-warm para OCR (Tesseract).

    Args:
        obj_container (DIContainer): Contenedor de dependencias.

    Returns:
        OCRKeepWarmService: Servicio configurado para mantener OCR activo.
    """
    obj_config = obj_container.get_obtener_servicio("configuracion_sistema")
    
    # Factory lazy para obtener el procesador OCR después de inicialización
    def get_procesador_ocr():
        return obj_container.get_obtener_servicio("procesador_ocr")
    
    return OCRKeepWarmService(obj_config, get_procesador_ocr)


def _crear_ocr_processing_service(obj_container: DIContainer) -> ProcesamientoOCRService:
    """Crea el servicio compartido de procesamiento OCR (Application layer).

    Args:
        obj_container (DIContainer): Contenedor de dependencias.

    Returns:
        ProcesamientoOCRService: Servicio compartido para EP2 y EP3.
    """
    obj_procesador_ocr = obj_container.get_obtener_servicio("procesador_ocr")
    obj_servicio_validacion = obj_container.get_obtener_servicio("ValidacionOCRService")
    obj_configuracion = obj_container.get_obtener_servicio("configuracion_sistema")
    return ProcesamientoOCRService(obj_procesador_ocr, obj_servicio_validacion, obj_configuracion)


def _crear_servicio_deteccion_firmas(obj_container: DIContainer) -> ServicioDeteccionFirmas:
    """Crea el servicio de deteccion de firmas.

    Args:
        obj_container (DIContainer): Contenedor de dependencias.

    Returns:
        ServicioDeteccionFirmas: Servicio de deteccion de firmas configurado.
    """
    obj_config = obj_container.get_obtener_servicio("configuracion_negocio")
    obj_detector_firmas = obj_container.get_obtener_servicio("detector_firmas")
    return ServicioDeteccionFirmas(obj_config, detector_firmas=obj_detector_firmas)


def _crear_servicio_analisis_documento(obj_container: DIContainer) -> ServicioAnalisisDocumento:
    """Crea el servicio de analisis de documentos.

    Args:
        obj_container (DIContainer): Contenedor de dependencias.

    Returns:
        ServicioAnalisisDocumento: Servicio de analisis de documentos configurado.
    """
    from src.Infrastructure.Services.ConfigServiceAdapter import ConfigServiceAdapter
    from src.Infrastructure.Common.FileManagerAdapter import FileManagerAdapter
    from src.Infrastructure.Security.CryptographyAES import CryptographyAES
    from src.Infrastructure.Cache.FontCacheService import FontCacheService
    
    obj_servicio_deteccion = obj_container.get_obtener_servicio("DeteccionFirmasService")
    obj_configuracion = obj_container.get_obtener_servicio("configuracion_sistema")
    
    # Crear adaptadores para Dependency Inversion Principle
    config_adapter = ConfigServiceAdapter(obj_configuracion)
    file_adapter = FileManagerAdapter()
    crypto_service = CryptographyAES()
    font_provider = FontCacheService()
    
    # Crear servicio con todos los ports inyectados
    servicio = ServicioAnalisisDocumento(
        obj_servicio_deteccion, 
        config_adapter, 
        file_adapter,
        crypto_service,
        font_provider
    )
    
    # BACKWARD COMPATIBILITY: Inyectar obj_configuracion para código legacy
    servicio.obj_configuracion = obj_configuracion
    
    return servicio


async def _crear_procesador_ocr(obj_container: DIContainer) -> 'ProcesadorOCRMLWrapper':
    """Crea el procesador OCR ML.

    Args:
        obj_container (DIContainer): Contenedor de dependencias.

    Returns:
        ProcesadorOCRMLWrapper: Procesador OCR configurado con modelo precargado.
    """
    obj_config = obj_container.get_obtener_servicio("configuracion_sistema")
    obj_procesador = ProcesadorOCRML(obj_config.obj_ocr)
    
    # Precargar Tesseract OCR al iniciar la aplicacion
    await obj_procesador.add_precargar_modelo()
    
    return ProcesadorOCRMLWrapper(obj_procesador)


def _crear_servicio_validacion_ocr(obj_container: DIContainer) -> ValidacionOCRService:
    """Crea el servicio de validacion OCR.

    Args:
        obj_container (DIContainer): Contenedor de dependencias.

    Returns:
        ValidacionOCRService: Servicio de validacion OCR configurado.
    """
    configuracion_sistema = obj_container.get_obtener_servicio("configuracion_sistema")
    
    # Configuracion de validacion desde .env
    dic_configuracion = {
        "flt_umbral_confianza_minima": configuracion_sistema.obj_ocr.flt_ocr_confidence_threshold,
        "int_min_caracteres": configuracion_sistema.obj_ocr.int_ocr_min_caracteres_texto
    }
    
    return ValidacionOCRService(dic_configuracion_negocio=dic_configuracion)


def _crear_mediator(obj_container: DIContainer) -> IMediator:
    """Crea el Mediator con todas las dependencias necesarias.

    Args:
        obj_container (DIContainer): Contenedor de dependencias.

    Returns:
        IMediator: Mediador configurado con dependencias.
    """
    obj_factory = MediatrFactory()
    
    # Obtener Dependencias
    obj_servicio_analisis = obj_container.get_obtener_servicio("AnalisisDocumentoService")
    obj_detector_firmas = obj_container.get_obtener_servicio("detector_firmas")
    obj_procesador_documentos = obj_container.get_obtener_servicio("procesador_documentos")
    obj_procesador_ocr = obj_container.get_obtener_servicio("procesador_ocr")
    obj_servicio_validacion = obj_container.get_obtener_servicio("ValidacionOCRService")
    obj_servicio_deteccion_firmas = _crear_servicio_deteccion_firmas(obj_container)  # NUEVO: ServicioDeteccionFirmas
    obj_generador_mensajes = obj_container.get_obtener_servicio("generador_mensajes_service")  # NUEVO: GeneradorMensajesService
    obj_telemetria_service = obj_container.get_obtener_servicio("telemetria_service")
    obj_logging_service = obj_container.get_obtener_servicio("logging_service")
    obj_logs_service = obj_container.get_obtener_servicio("logs_service")  # NUEVO: wsLogs (puede ser None)
    obj_configuracion_sistema = obj_container.get_obtener_servicio("configuracion_sistema")  # NUEVO: Configuración del sistema
    obj_ocr_processing_service = obj_container.get_obtener_servicio("ocr_processing_service")  # Servicio compartido OCR
    
    # Registrar Dependencias
    obj_factory.add_register_dependency("obj_servicio_analisis_documento", obj_servicio_analisis)
    obj_factory.add_register_dependency("obj_detector_firmas", obj_detector_firmas)
    obj_factory.add_register_dependency("obj_procesador_documentos", obj_procesador_documentos)
    obj_factory.add_register_dependency("obj_procesador_ocr", obj_procesador_ocr)
    obj_factory.add_register_dependency("obj_servicio_validacion", obj_servicio_validacion)
    obj_factory.add_register_dependency("obj_servicio_deteccion_firmas", obj_servicio_deteccion_firmas)  # NUEVO: ServicioDeteccionFirmas
    obj_factory.add_register_dependency("obj_generador_mensajes", obj_generador_mensajes)  # NUEVO: GeneradorMensajesService
    obj_factory.add_register_dependency("obj_telemetria_service", obj_telemetria_service)
    obj_factory.add_register_dependency("obj_logging_service", obj_logging_service)
    obj_factory.add_register_dependency("obj_logs_service", obj_logs_service)
    obj_factory.add_register_dependency("configuracion_sistema", obj_configuracion_sistema)
    obj_factory.add_register_dependency("ocr_processing_service", obj_ocr_processing_service)
    
    # Servicio de caché Redis (opcional, puede ser None si Redis no está habilitado)
    try:
        obj_servicio_cache = obj_container.get_obtener_servicio("cache_redis")
    except Exception:
        obj_servicio_cache = None
    obj_factory.add_register_dependency("obj_servicio_cache", obj_servicio_cache)
    
    # NUEVO: Registrar document_file_manager - obtenerlo del container (ya registrado como per-request)
    obj_factory.add_register_dependency("document_file_manager", lambda: obj_container.get_obtener_servicio("document_file_manager"))
    
    # Registrar handler de Deteccion de Firmas
    obj_factory.add_register_handler(
        DeteccionFirmaManuscritaCommand,
        ResDeteccionFirmaManuscrita,
        DeteccionFirmaManuscritaCommandHandler,
        ["document_file_manager", "obj_servicio_analisis_documento", "obj_generador_mensajes", "configuracion_sistema", "obj_servicio_cache"]
    )
    
    # Registrar handler de Validacion OCR (servicio unificado incluye validacion documental fuzzy)
    obj_factory.add_register_handler(
        ValidacionOCRCommand,
        ResValidacionOCR,
        ValidacionOCRHandler,
        ["document_file_manager", "obj_procesador_ocr", "obj_servicio_validacion", "obj_generador_mensajes", "ocr_processing_service", "configuracion_sistema", "obj_servicio_cache"]
    )
    
    # Registrar handler de Validacion Completa Op1 (firmas manustritas + OCR en paralelo)
    obj_factory.add_register_handler(
        ValidacionCompletaOp1Command,
        ResValidacionCompletaOp1,
        ValidacionCompletaOp1Handler,
        ["document_file_manager", "obj_servicio_analisis_documento", "obj_procesador_ocr", "obj_servicio_deteccion_firmas", "obj_servicio_validacion", "obj_generador_mensajes", "ocr_processing_service", "configuracion_sistema", "obj_servicio_cache"]
    )
    
    return obj_factory.get_create_mediator()


def _crear_telemetria_service():
    """
    Crea el servicio de telemetria opcional.

    Returns:
        TelemetriaAdapter o LoggingAdapter: Servicio de telemetria configurado. Si TelemetriaAdapter falla, retorna LoggingAdapter como fallback.
    """
    try:
        from src.Infrastructure.Telemetry.TelemetriaAdapter import TelemetriaAdapter
        return TelemetriaAdapter()
    except Exception as ex:
        # Telemetria no disponible: usar logging como fallback
        logger.warning(f"Telemetria no disponible: {str(ex)}")
        from src.Infrastructure.Telemetry.TelemetriaAdapter import LoggingAdapter
        return LoggingAdapter()


def _crear_logging_service():
    """Crea el servicio de logging.

    Returns:
        LoggingAdapter: Servicio de logging configurado.
    """
    from src.Infrastructure.Telemetry.TelemetriaAdapter import LoggingAdapter
    return LoggingAdapter()


def _crear_validacion_service():
    """Crea el servicio de validacion.

    Returns:
        ServicioValidacion: Servicio de validacion configurado.
    """
    from src.Domain.Services.ValidacionService import ServicioValidacion
    return ServicioValidacion()


def _crear_logs_service() -> Optional[ILogsService]:
    """
    Crea el servicio de logs opcional.

    Returns:
        Optional[ILogsService]: Servicio de logs o None si no esta disponible.
    """
    try:
        return WsLogsService()
    except Exception as ex:
        # Servicio de logs no disponible: no afecta servicio principal
        logger.warning(f"WsLogsService no disponible: {str(ex)}")
        return None


def _crear_http_service() -> 'HttpServiceWrapper':
    """
    Crea el servicio HTTP generico con wrapper de lifecycle.

    Returns:
        HttpServiceWrapper: Servicio HTTP configurado con cleanup automático.
    """
    try:
        obj_service = HttpService(
            int_timeout_default=30,
            int_max_reintentos=3,
            bln_habilitar_logs=True
        )
        return HttpServiceWrapper(obj_service)
    except Exception as ex:
        logger.error(f"HttpService error al crear: {str(ex)}")
        raise  # HttpService es critico, debe fallar si no se puede crear


def _crear_configuracion_test():
    """Crea configuracion especifica para testing.

    Returns:
        ConfiguracionSistema: Configuracion de sistema para testing.
    """
    # Establecer variables de entorno para testing
    os.environ["ENVIRONMENT"] = "test"
    os.environ["REDIS_ENABLED"] = "false"  # Deshabilitar Redis en tests
    os.environ["DATABASE_URL"] = "sqlite:///:memory:"  # Base de datos en memoria
    
    return get_obtener_configuracion_sistema()
