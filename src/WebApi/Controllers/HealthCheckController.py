import logging
import asyncio
import psutil
from typing import Dict, Any, Optional
from datetime import datetime
from fastapi import APIRouter, status, Depends
from fastapi.responses import JSONResponse
from src.Infrastructure.DependencyInjection import get_obtener_container_fastapi, DIContainer

logger = logging.getLogger(__name__)

# Router para health checks
router = APIRouter(tags=["Health Checks"])

class HealthChecker:
    """Realiza validaciones de salud para componentes del sistema."""

    MIN_DISK_SPACE_GB: float = 1.0
    MIN_MEMORY_PERCENT: float = 10.0
    REDIS_TIMEOUT_SECONDS: float = 2.0
    MODEL_WARMUP_TIMEOUT_SECONDS: float = 5.0
    _last_memory_healthy: Optional[bool] = None
    _last_overall_status: Optional[str] = None
    _last_failed_checks_signature: Optional[str] = None

    @staticmethod
    async def check_redis(container: DIContainer) -> Dict[str, Any]:
        """Verifica la conectividad con Redis.

        Args:
            container (DIContainer): Contenedor de dependencias.

        Returns:
            Dict[str, Any]: Estado de Redis, incluyendo latencia y version.
        """
        try:
            from src.Infrastructure.Cache.CacheRedisService import ServicioCacheRedis

            cache_service: ServicioCacheRedis = container.get_obtener_servicio("cache_redis")

            if not cache_service or not cache_service.bln_connected or not cache_service.obj_redis:
                return {
                    "healthy": False,
                    "error": "redis_not_connected"
                }

            try:
                # Redis-py sync client - ejecutar en thread pool
                loop = asyncio.get_event_loop()
                await asyncio.wait_for(
                    loop.run_in_executor(None, cache_service.obj_redis.ping),
                    timeout=HealthChecker.REDIS_TIMEOUT_SECONDS
                )

                info = await loop.run_in_executor(None, cache_service.obj_redis.info, "server")

                return {
                    "healthy": True,
                    "latency_ms": 0,
                    "version": info.get("redis_version", "unknown"),
                    "uptime_seconds": info.get("uptime_in_seconds", 0)
                }
            except asyncio.TimeoutError:
                logger.warning(f"Redis ping timeout ({HealthChecker.REDIS_TIMEOUT_SECONDS}s)")
                return {
                    "healthy": False,
                    "error": "timeout",
                    "timeout_seconds": HealthChecker.REDIS_TIMEOUT_SECONDS
                }

        except Exception as e:
            logger.warning(f"Error verificando Redis: {str(e)}")
            return {
                "healthy": False,
                "error": str(e)
            }

    @staticmethod
    async def check_cleanup_service(container: DIContainer) -> Dict[str, Any]:
        """Verifica el estado del servicio de limpieza automática.

        Args:
            container (DIContainer): Contenedor de dependencias.

        Returns:
            Dict[str, Any]: Estado del servicio de limpieza con métricas.
        """
        try:
            cleanup_service = container.get_obtener_servicio("cleanup_service")
            metrics = cleanup_service.get_metrics()
            
            return {
                "healthy": metrics["enabled"] and metrics["is_running"],
                **metrics
            }
        except KeyError:
            # Servicio no registrado (puede estar deshabilitado)
            return {
                "healthy": True,  # No es crítico
                "enabled": False,
                "message": "Servicio de limpieza no configurado"
            }
        except Exception as e:
            logger.warning(f"Error verificando CleanupService: {str(e)}", exc_info=True)
            return {
                "healthy": False,
                "error": str(e)
            }

    @staticmethod
    async def check_ml_model(container: DIContainer) -> Dict[str, Any]:
        """Verifica que el modelo ML este cargado y funcional.

        Args:
            container (DIContainer): Contenedor de dependencias.

        Returns:
            Dict[str, Any]: Estado del modelo ML, incluyendo inicializacion y dispositivo.
        """
        try:
            from src.Infrastructure.MLServices.DetectorFirmasML import DetectorFirmasYOLO

            detector: DetectorFirmasYOLO = container.get_obtener_servicio("detector_firmas")

            if not detector._bln_esta_inicializado:
                return {
                    "healthy": False,
                    "error": "model_not_initialized",
                    "initialized": False
                }

            model_info = detector.dic_informacion_modelo
            warmth_status = getattr(detector, "_warmth_status", 0)

            return {
                "healthy": True,
                "initialized": True,
                "model_name": model_info.get("str_nombre", "unknown"),
                "model_type": "YOLO",
                "input_size": model_info.get("int_image_size", 1280),
                "num_classes": model_info.get("int_num_clases", 1),
                "classes": model_info.get("lst_clases", ["firma"]),
                "warmth_status": warmth_status,
                "device": model_info.get("str_dispositivo", "unknown"),
                "model_path": model_info.get("str_ruta_archivo", "unknown")
            }

        except Exception as e:
            logger.error(f"Error verificando modelo ML: {str(e)}", exc_info=True)
            return {
                "healthy": False,
                "error": str(e),
                "initialized": False
            }

    @staticmethod
    async def check_disk_space() -> Dict[str, Any]:
        """Verifica el espacio disponible en disco.

        Returns:
            Dict[str, Any]: Estado del disco, incluyendo espacio libre y porcentaje usado.
        """
        try:
            disk_usage = psutil.disk_usage("/")

            free_gb = disk_usage.free / (1024 ** 3)
            total_gb = disk_usage.total / (1024 ** 3)
            percent_used = disk_usage.percent

            healthy = free_gb >= HealthChecker.MIN_DISK_SPACE_GB

            if not healthy:
                logger.warning(
                    f"Espacio en disco bajo: {free_gb:.2f}GB libre",
                    extra={
                        "free_gb": free_gb,
                        "total_gb": total_gb,
                        "percent_used": percent_used
                    }
                )

            return {
                "healthy": healthy,
                "free_gb": round(free_gb, 2),
                "total_gb": round(total_gb, 2),
                "percent_used": round(percent_used, 2),
                "threshold_gb": HealthChecker.MIN_DISK_SPACE_GB
            }

        except Exception as e:
            logger.error(f"Error verificando disco: {str(e)}", exc_info=True)
            return {
                "healthy": False,
                "error": str(e)
            }

    @staticmethod
    async def check_memory() -> Dict[str, Any]:
        """Verifica la memoria RAM disponible.

        Returns:
            Dict[str, Any]: Estado de la memoria, incluyendo porcentaje usado y disponible.
        """
        try:
            memory = psutil.virtual_memory()

            available_gb = memory.available / (1024 ** 3)
            total_gb = memory.total / (1024 ** 3)
            percent_used = memory.percent
            percent_available = 100 - percent_used

            healthy = percent_available >= HealthChecker.MIN_MEMORY_PERCENT

            if not healthy:
                if HealthChecker._last_memory_healthy is not False:
                    logger.warning(
                        "Memoria RAM baja: %.2f%% disponible",
                        percent_available,
                        extra={
                            "available_gb": available_gb,
                            "total_gb": total_gb,
                            "percent_used": percent_used
                        }
                    )
            elif HealthChecker._last_memory_healthy is False:
                logger.info("Memoria RAM recuperada: %.2f%% disponible", percent_available)

            HealthChecker._last_memory_healthy = healthy

            return {
                "healthy": healthy,
                "available_gb": round(available_gb, 2),
                "total_gb": round(total_gb, 2),
                "percent_used": round(percent_used, 2),
                "percent_available": round(percent_available, 2),
                "threshold_percent": HealthChecker.MIN_MEMORY_PERCENT
            }

        except Exception as e:
            logger.error(f"Error verificando memoria: {str(e)}", exc_info=True)
            return {
                "healthy": False,
                "error": str(e)
            }

@router.get(
    "/health",
    summary="Health Check Completo",
    description="Health check completo con todas las dependencias y metricas del sistema",
    status_code=status.HTTP_200_OK,
    responses={
        200: {"description": "Servicio saludable o con estado degradado"},
        503: {"description": "Servicio no disponible (dependencias criticas fallaron)"}
    }
)
async def health_check_complete(
    container: DIContainer = Depends(get_obtener_container_fastapi)
) -> JSONResponse:
    """Realiza un health check completo del sistema.

    Incluye validaciones de dependencias criticas como Redis, modelo ML, disco y memoria.

    Args:
        container (DIContainer): Contenedor de dependencias inyectado.

    Returns:
        JSONResponse: Respuesta con el estado general del sistema y sus dependencias.
    """
    from src.Application.Common.Config.FactoryConfiguration import get_obtener_configuracion_sistema

    configuracion = get_obtener_configuracion_sistema()

    checks_results = await asyncio.gather(
        HealthChecker.check_redis(container),
        HealthChecker.check_ml_model(container),
        HealthChecker.check_disk_space(),
        HealthChecker.check_memory(),
        HealthChecker.check_cleanup_service(container),
        return_exceptions=True
    )

    checks = {
        "redis": checks_results[0] if not isinstance(checks_results[0], Exception) else {"healthy": False, "error": str(checks_results[0])},
        "ml_model": checks_results[1] if not isinstance(checks_results[1], Exception) else {"healthy": False, "error": str(checks_results[1])},
        "disk": checks_results[2] if not isinstance(checks_results[2], Exception) else {"healthy": False, "error": str(checks_results[2])},
        "memory": checks_results[3] if not isinstance(checks_results[3], Exception) else {"healthy": False, "error": str(checks_results[3])},
        "cleanup": checks_results[4] if not isinstance(checks_results[4], Exception) else {"healthy": False, "error": str(checks_results[4])}
    }

    ml_healthy = checks.get("ml_model", {}).get("healthy", False)
    all_healthy = all(check.get("healthy", False) for check in checks.values())

    if not ml_healthy:
        overall_status = "unhealthy"
        status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    elif all_healthy:
        overall_status = "healthy"
        status_code = status.HTTP_200_OK
    else:
        overall_status = "degraded"
        status_code = status.HTTP_200_OK

    failed_checks = [name for name, check in checks.items() if not check.get("healthy", False)]
    failed_signature = ",".join(sorted(failed_checks))
    state_changed = (
        HealthChecker._last_overall_status != overall_status
        or HealthChecker._last_failed_checks_signature != failed_signature
    )

    if overall_status != "healthy" and state_changed:
        if failed_checks == ["redis"]:
            logger.info("Health check: Estado degraded por Redis no disponible")
        elif failed_checks == ["memory"]:
            logger.info("Health check: Estado degraded por memoria baja")
        else:
            logger.warning(
                f"Health check: Estado {overall_status} - Checks fallidos: {', '.join(failed_checks)}",
                extra={
                    "status": overall_status,
                    "failed_checks": failed_checks,
                    "checks": checks
                }
            )
    elif overall_status == "healthy" and HealthChecker._last_overall_status not in (None, "healthy"):
        logger.info("Health check: Estado healthy")

    HealthChecker._last_overall_status = overall_status
    HealthChecker._last_failed_checks_signature = failed_signature

    # Obtener capabilities integradas
    from src.Infrastructure.Config import ConfiguracionSistema
    config: ConfiguracionSistema = container.get_obtener_servicio("configuracion_sistema")
    
    capabilities = {
        "yolo": {
            "framework": "ONNX",
            "image_size": config.obj_ia.int_image_size,
            "confidence_threshold": config.obj_ia.flt_deteccion_confidence_threshold,
            "iou_threshold": config.obj_ia.flt_iou_threshold,
            "max_detections": config.obj_ia.int_max_detections,
        },
        "tesseract_ocr": {
            "version": "5.4.1",
            "languages": ["es", "en"],
            "language_active": config.obj_ocr.str_ocr_language,
            "gpu_enabled": False,
            "max_image_dimension": config.obj_ocr.int_ocr_max_image_dimension,
            "confidence_threshold": config.obj_ocr.flt_ocr_confidence_threshold,
        },
        "limits": {
            "max_file_size_mb": config.obj_ia.int_max_file_size_mb,
            "max_pages_pdf": 20,
            "supported_formats": ["PDF", "JPG", "JPEG", "PNG"],
            "timeout_seconds": config.obj_ia.int_request_timeout_seconds,
            "max_document_size_mb_note": "Ahora se env\u00eda como par\u00e1metro flt_max_tamano_mb en cada request (0.1-50.0 MB)"
        },
        "features": {
            "parallel_processing": True,
            "signature_detection": True,
            "ocr_validation": True,
            "document_validation": True,
            "image_preprocessing": config.obj_ocr.bln_ocr_preprocess_images,
        },
        "performance_estimate_ms": {
            "yolo_only": "300-500",
            "ocr_only": "700-1200",
            "complete_parallel": "900-1500",
        }
    }
    
    return JSONResponse(
        status_code=status_code,
        content={
            "status": overall_status,
            "timestamp": datetime.now().isoformat(),
            "service": "wsValidadorDocumentosIA",
            "version": configuracion.get_str_version,
            "checks": checks,
            "summary": {
                "healthy_count": sum(1 for check in checks.values() if check.get("healthy", False)),
                "total_count": len(checks),
                "critical_services_healthy": ml_healthy
            },
            "system": {
                "cpu_count": psutil.cpu_count(),
                "cpu_percent": psutil.cpu_percent(interval=0.1),
                "uptime_seconds": int(datetime.now().timestamp() - psutil.boot_time())
            },
            "capabilities": capabilities
        },
        media_type="application/json"
    )


__all__ = ["router", "HealthChecker"]
