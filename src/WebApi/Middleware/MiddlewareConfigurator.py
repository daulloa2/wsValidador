from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.Application.Common.Config.FactoryConfiguration import ConfiguracionSistema
from .RateLimitMiddleware import RateLimitMiddleware
from .MethodFilterMiddleware import MethodFilterMiddleware

class MiddlewareConfigurator:
    """Configura y registra los middlewares necesarios para FastAPI."""

    @staticmethod
    def add_configurar_cors_middleware(app: FastAPI, obj_configuracion: ConfiguracionSistema) -> None:
        """Configura el middleware de CORS.

        Args:
            app (FastAPI): Aplicacion FastAPI.
            obj_configuracion (ConfiguracionSistema): Configuracion del sistema.
        """
        app.add_middleware(
            CORSMiddleware,
            allow_origins=obj_configuracion.obj_cors.origins,
            allow_credentials=obj_configuracion.obj_cors.credentials,
            allow_methods=obj_configuracion.obj_cors.methods,
            allow_headers=obj_configuracion.obj_cors.headers,
        )

    @staticmethod
    def add_configurar_rate_limit_middleware(
        app: FastAPI, 
        obj_configuracion: ConfiguracionSistema,
        rate_limiter=None
    ) -> None:
        """Configura el middleware de limitacion de tasa.

        Args:
            app (FastAPI): Aplicacion FastAPI.
            obj_configuracion (ConfiguracionSistema): Configuracion del sistema.
            rate_limiter (RateLimiter, opcional): Rate limiter Redis para multi-instancia.
        """
        if obj_configuracion.obj_seguridad.bln_rate_limit_enabled:
            app.add_middleware(
                RateLimitMiddleware, 
                obj_config_seguridad=obj_configuracion.obj_seguridad,
                rate_limiter=rate_limiter  # Inyectar RateLimiter Redis si está disponible
            )

    @staticmethod
    def add_configurar_method_filter_middleware(app: FastAPI, obj_configuracion: ConfiguracionSistema) -> None:
        """Configura el middleware de filtrado de métodos HTTP.

        Args:
            app (FastAPI): Aplicacion FastAPI.
            obj_configuracion (ConfiguracionSistema): Configuracion del sistema.
        """
        app.add_middleware(
            MethodFilterMiddleware,
            allowed_methods=obj_configuracion.obj_cors.methods,
            excluded_paths=["/health", "/metrics", "/docs", "/redoc", "/openapi.json"]
        )

