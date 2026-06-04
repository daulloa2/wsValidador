import sys
import os

# Configurar entorno para modelos offline (evitar descargas automáticas)
os.environ.setdefault("HF_HUB_OFFLINE", "1")

# Agregar raiz del proyecto al PYTHONPATH
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if project_root not in sys.path:
    sys.path.append(project_root)

# Limitar hilos internos de OpenCV para evitar sobresubscripcion en CPU
import cv2
cv2.setNumThreads(int(os.environ.get('OMP_NUM_THREADS', '4')))

import logging
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Response
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST

from src.Application.Common.Config.FactoryConfiguration import get_obtener_configuracion_sistema
from src.Application.Common.Constants import (
    APP_STARTUP_MESSAGE,
    APP_STARTUP_SUCCESS_MESSAGE,
    APP_SHUTDOWN_MESSAGE,
    APP_SHUTDOWN_SUCCESS_MESSAGE,
    APP_STARTUP_ERROR_MESSAGE,
    APP_SHUTDOWN_ERROR_MESSAGE,
    APP_DESCRIPTION
)
from src.Infrastructure.DependencyInjection import add_inicializar_dependencias, add_cerrar_dependencias
from src.Infrastructure.Telemetry import configure_telemetry, shutdown_telemetry
from src.Infrastructure.Services.ModelWarmupService import warmup_models_on_startup
from src.WebApi.Middleware.MetricsMiddleware import MetricsMiddleware
from src.WebApi.Middleware.AuditMiddleware import AuditMiddleware
from src.WebApi.Middleware.BasicAuthMiddleware import BasicAuthMiddleware
from src.WebApi.Middleware.JwtAuthMiddleware import JwtAuthMiddleware
from src.WebApi.Middleware.SecurityHeadersMiddleware import SecurityHeadersMiddleware
from src.WebApi.Middleware.TracingContextMiddleware import TracingContextMiddleware
from src.WebApi.Controllers.DeteccionFirmaManuscritaController import router as router_deteccion_firmas
from src.WebApi.Controllers.ValidacionOCRController import router as router_validacion_ocr
from src.WebApi.Controllers.ValidacionCompletaOp1Controller import router as router_validacion_completa_op1
from src.WebApi.Controllers.HealthCheckController import router as router_health_checks
from src.WebApi.Middleware import MiddlewareConfigurator
from src.Application.Common.ExceptionHandlers import ApplicationExceptionHandlers
from src.Infrastructure.Services import WsLogsService, get_wslogs_service, FileLogService

# ==============================================================================
# CONFIGURACION INICIAL
# ==============================================================================

# Cargar configuracion del sistema desde .env (seleccionado por APP_ENV)
configuracion = get_obtener_configuracion_sistema()

# Configurar Logger global para el modulo Main
logger = logging.getLogger(__name__)

# ============================================================================== 
# CICLO DE VIDA (Startup/Shutdown)
# ==============================================================================

async def _ejecutar_startup():
    """Inicializa telemetria, dependencias y precalentamiento de modelos."""
    # VALIDACION CRITICA: Verificar que modelo es ONNX antes de continuar
    modelo_path = configuracion.obj_ia.str_modelo_path
    if not modelo_path.endswith('.onnx'):
        error_msg = (
            f"CONFIGURACION INVALIDA: El modelo debe ser ONNX (.onnx). "
            f"Recibido: {modelo_path}. "
            f"Verifique YOLO_MODEL_PATH en archivo .env.{os.getenv('APP_ENV', 'development')}"
        )
        logger.error(error_msg)
        raise RuntimeError(error_msg)

    logger.info(f"Modelo ONNX validado: {modelo_path}")

    from src.Infrastructure.Telemetry.OtelConfig import OTelConfig
    otel_config = OTelConfig()
    configure_telemetry(otel_config)
    logger.info("Telemetría configurada correctamente")

    await add_inicializar_dependencias()
    logger.info(" Dependencias inicializadas")

    from src.Infrastructure.DependencyInjection import get_obtener_container
    container = get_obtener_container()

    # Precalentamiento de modelos de IA
    await _precalentar_modelos(container)

    # Obtener servicios de background
    cleanup_service = container.get_obtener_servicio("cleanup_service")
    keep_warm_service = container.get_obtener_servicio("ModelKeepWarmService")
    await keep_warm_service.start()
    if keep_warm_service.enabled:
        logger.info(f"ModelKeepWarmService iniciado - Intervalo: {keep_warm_service.interval_seconds}s")

    ocr_keep_warm_service = container.get_obtener_servicio("OCRKeepWarmService")
    await ocr_keep_warm_service.start()
    if ocr_keep_warm_service.enabled:
        logger.info(f"OCRKeepWarmService iniciado - Intervalo: {ocr_keep_warm_service.interval_seconds}s")

    # Conectar OCR keep-warm con el procesador OCR para notificar inferencias reales
    try:
        procesador_ocr = container.get_obtener_servicio("procesador_ocr")
        if hasattr(procesador_ocr, 'set_keep_warm_service'):
            procesador_ocr.set_keep_warm_service(ocr_keep_warm_service)
    except Exception:
        pass  # OCR keep-warm funciona sin esta conexión, solo pierde idle-guard

    # Inyectar RateLimiter Redis ahora que el container DI está disponible
    _inyectar_rate_limiter_redis(container)

    return container, cleanup_service, keep_warm_service, ocr_keep_warm_service


async def _precalentar_modelos(container):
    """Precalienta modelos YOLO y Tesseract OCR."""
    try:
        await warmup_models_on_startup(container)
        logger.info("Modelo YOLO precalentado")
    except Exception as e:
        logger.error(f"Error precalentando YOLO: {e}")

    try:
        from src.Domain.Ports.ProcesadorOCRPort import IProcesadorOCR
        procesador_ocr: IProcesadorOCR = container.get_obtener_servicio("procesador_ocr")
        await procesador_ocr.add_precargar_modelo()
        logger.info("Tesseract OCR precalentado")
    except Exception as e:
        logger.warning(f"No se pudo precalentar Tesseract OCR (no critico): {e}")


async def _ejecutar_shutdown(container, cleanup_service, keep_warm_service, ocr_keep_warm_service):
    """Libera recursos: modelos, servicios, middleware, telemetria."""
    # 1. Cerrar detector de firmas (ThreadPoolExecutor + modelo YOLO)
    await _cerrar_servicio(container, "detector_firmas", "add_finalizar", is_async=True)

    # 2. Detener servicios Keep-Warm
    await _detener_servicio(keep_warm_service, "ModelKeepWarmService")
    await _detener_servicio(ocr_keep_warm_service, "OCRKeepWarmService")

    # 3. Cerrar procesador OCR (ThreadPool global de Tesseract)
    await _cerrar_servicio(container, "procesador_ocr", "add_liberar_recursos", is_async=False)

    # 4. Cerrar procesador PDF (ThreadPoolExecutor)
    await _cerrar_servicio(container, "procesador_documentos", "add_liberar_recursos", is_async=False)

    # 5. Cancelar cleanup task del RateLimitMiddleware
    _cancelar_rate_limit_middleware()

    # 6. Cerrar dependencias del contenedor DI (Redis, etc.)
    await add_cerrar_dependencias()

    # 7. Detener servicio de limpieza
    await _detener_servicio(cleanup_service, "CleanupService")

    # 8. Cerrar wsLogs
    wslogs_service = get_wslogs_service()
    await wslogs_service.close()

    # 9. Cerrar telemetria
    shutdown_telemetry()
    logger.info(" Telemetria cerrada")


async def _cerrar_servicio(container, nombre: str, metodo: str, is_async: bool = True):
    """Cierra un servicio del contenedor DI de forma segura."""
    try:
        servicio = container.get_obtener_servicio(nombre)
        if servicio and hasattr(servicio, metodo):
            if is_async:
                await getattr(servicio, metodo)()
            else:
                getattr(servicio, metodo)()
            logger.info(f"{nombre} cerrado")
    except Exception as e:
        logger.warning(f"Error cerrando {nombre}: {e}")


async def _detener_servicio(servicio, nombre: str):
    """Detiene un servicio de background de forma segura."""
    try:
        await servicio.stop()
        logger.info(f"{nombre} detenido")
    except Exception as e:
        logger.warning(f"Error deteniendo {nombre}: {e}")


def _obtener_rate_limit_middleware():
    """Busca la instancia de RateLimitMiddleware en el middleware stack."""
    from src.WebApi.Middleware.RateLimitMiddleware import RateLimitMiddleware
    middleware_stack = app.middleware_stack
    while middleware_stack is not None:
        if isinstance(middleware_stack, RateLimitMiddleware):
            return middleware_stack
        middleware_stack = getattr(middleware_stack, 'app', None)
    return None


def _inyectar_rate_limiter_redis(container):
    """Inyecta RateLimiter Redis en el middleware después del startup con límites configurables."""
    try:
        from src.Infrastructure.RateLimiting.RateLimiter import RateLimiter
        cache_redis = container.get_obtener_servicio("cache_redis")
        if cache_redis and cache_redis.bln_connected:
            # Construir custom_limits desde SecurityConfig (.env per-endpoint)
            custom_limits = None
            try:
                config_seguridad = container.get_obtener_servicio("config_seguridad")
                if config_seguridad:
                    custom_limits = {
                        'deteccion_firmas': {
                            'requests': getattr(config_seguridad, 'int_rate_limit_ep1_firmas', 10),
                            'window_seconds': 60
                        },
                        'validacion_ocr': {
                            'requests': getattr(config_seguridad, 'int_rate_limit_ep2_ocr', 8),
                            'window_seconds': 60
                        },
                        'validacion_completa': {
                            'requests': getattr(config_seguridad, 'int_rate_limit_ep3_completa', 5),
                            'window_seconds': 60
                        },
                        'default': {
                            'requests': getattr(config_seguridad, 'int_rate_limit_default', 20),
                            'window_seconds': 60
                        }
                    }
            except Exception as cfg_err:
                logger.debug(f"Config per-endpoint no disponible, usando defaults: {cfg_err}")

            rate_limiter = RateLimiter(cache_redis, custom_limits=custom_limits)
            middleware = _obtener_rate_limit_middleware()
            if middleware:
                middleware.rate_limiter = rate_limiter
                logger.info("RateLimiter Redis inyectado en middleware (multi-instancia ready)")
        else:
            logger.warning("Redis no disponible - RateLimiter usará in-memory (single-instance ONLY)")
    except Exception as e:
        logger.warning(f"No se pudo inyectar RateLimiter Redis: {e} - Usando in-memory fallback")


def _cancelar_rate_limit_middleware():
    """Cancela la tarea de limpieza del RateLimitMiddleware."""
    try:
        middleware = _obtener_rate_limit_middleware()
        if middleware:
            middleware.shutdown()
            logger.info("RateLimitMiddleware cleanup task cancelada")
    except Exception as e:
        logger.warning(f"Error cancelando RateLimitMiddleware: {e}")


@asynccontextmanager
async def add_ciclo_vida_app(obj_app: FastAPI):
    """Gestiona startup (telemetria, dependencias, precalentamiento YOLO) y shutdown."""
    logger.info(f"=== Iniciando {configuracion.get_str_name} v{configuracion.get_str_version} ===")
    container = cleanup_service = keep_warm_service = ocr_keep_warm_service = None
    try:
        container, cleanup_service, keep_warm_service, ocr_keep_warm_service = (
            await _ejecutar_startup()
        )
        str_msg_ready = "=== Servicio listo para usar y recibir peticiones ==="
        if logger.isEnabledFor(logging.INFO):
            logger.info(str_msg_ready)
        else:
            logger.warning(str_msg_ready)
        yield
    except Exception as obj_exc:
        logger.error(APP_STARTUP_ERROR_MESSAGE.format(error=str(obj_exc)))
        raise
    finally:
        logger.info("=== Cerrando servicio ===")
        try:
            if container:
                await _ejecutar_shutdown(
                    container, cleanup_service, keep_warm_service, ocr_keep_warm_service
                )
            logger.info("=== Servicio cerrado correctamente ===")
        except Exception as obj_exc:
            logger.error(APP_SHUTDOWN_ERROR_MESSAGE.format(error=str(obj_exc)))


# ==============================================================================
# APLICACION FASTAPI
# ==============================================================================

try:
    from fastapi.responses import ORJSONResponse
    default_response_class = ORJSONResponse
except ImportError:
    from fastapi.responses import JSONResponse
    default_response_class = JSONResponse
    logger.warning("orjson no disponible, usando JSONResponse estándar")

# Configurar URLs de documentación según SWAGGER_ENABLED de la configuración
swagger_enabled = configuracion.obj_seguridad.bln_swagger_enabled
docs_url = "/docs" if swagger_enabled else None
redoc_url = "/redoc" if swagger_enabled else None
openapi_url = "/openapi.json" if swagger_enabled else None

app = FastAPI(
    title=configuracion.get_str_name,
    description=APP_DESCRIPTION,
    version=configuracion.get_str_version,
    lifespan=add_ciclo_vida_app,
    docs_url=docs_url,
    redoc_url=redoc_url,
    openapi_url=openapi_url,
    debug=configuracion.get_bln_debug,
    default_response_class=default_response_class,  # JSON optimizado
)

# Orden de middlewares optimizado para rechazar requests inválidos temprano

# 1. GZIP Compression (ejecuta ÚLTIMO - comprimir respuestas finales)
from starlette.middleware.gzip import GZipMiddleware
app.add_middleware(GZipMiddleware, minimum_size=1000)  # Comprimir respuestas > 1KB

# 2. Audit (auditoría ANTES de comprimir para logs completos)
app.add_middleware(AuditMiddleware, excluded_paths=["/health", "/metrics", "/docs", "/openapi.json"])

# 3. Metrics (registrar métricas de requests válidos)
app.add_middleware(MetricsMiddleware)

# 4. Tracing Context (propagar trace_id para observabilidad)
app.add_middleware(TracingContextMiddleware)

# 5. Security Headers (agregar headers de seguridad)
app.add_middleware(
    SecurityHeadersMiddleware,
    hsts_max_age=31536000,
    enable_hsts=False,
    remove_server_header=True
)

# 6. JWT Authentication (validar tokens)
app.add_middleware(JwtAuthMiddleware)

# 7. Basic Authentication (validar credenciales antes de procesar)
app.add_middleware(BasicAuthMiddleware)

# 8. Method Filter (rechazar métodos HTTP no permitidos)
MiddlewareConfigurator.add_configurar_method_filter_middleware(app, configuracion)

# 9. CORS (rechazar orígenes no permitidos)
MiddlewareConfigurator.add_configurar_cors_middleware(app, configuracion)

# 10. Rate Limiting (ejecuta PRIMERO - rechazar floods inmediatamente)
# Arranca sin Redis; se inyecta en startup via _inyectar_rate_limiter_redis()
MiddlewareConfigurator.add_configurar_rate_limit_middleware(app, configuracion, None)

# ==============================================================================
# EXCEPTION HANDLERS
# ==============================================================================

app.add_exception_handler(RequestValidationError, ApplicationExceptionHandlers.get_handle_validation_error)
app.add_exception_handler(StarletteHTTPException, ApplicationExceptionHandlers.get_handle_http_exception)
app.add_exception_handler(Exception, ApplicationExceptionHandlers.get_handle_general_exception)

# ==============================================================================
# RUTAS
# ==============================================================================

# Obtener el prefijo de la API desde la configuración de infraestructura
api_prefix = configuracion.obj_infraestructura.get_str_api_prefix
logger.info(f"Registrando rutas con prefijo: {api_prefix}")

app.include_router(router_deteccion_firmas, prefix=api_prefix)
app.include_router(router_validacion_ocr, prefix=api_prefix)
app.include_router(router_validacion_completa_op1, prefix=api_prefix)
app.include_router(router_health_checks)

logger.info("Rutas registradas exitosamente")
logger.info(f"Endpoint de detección de firmas: POST {api_prefix}/deteccion_firma_manuscrita")
logger.info(f"Endpoint de validación completa Op1: POST {api_prefix}/validacion_documento_completo_op1")

# ==============================================================================
# ENDPOINT METRICAS PROMETHEUS
# ==============================================================================

@app.get(
    "/metrics",
    summary="Metricas Prometheus",
    description="Expone metricas ML y HTTP para Prometheus/Grafana",
    tags=["Monitoring"],
    include_in_schema=False
)
async def metrics():
    """Endpoint de metricas en formato Prometheus."""
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST
    )

__all__ = ["app"]
