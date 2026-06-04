"""
Configuración central de OpenTelemetry.

Proporciona configuración unificada para telemetría distribuida con soporte
para múltiples exporters y auto-instrumentación.
"""

import os
import logging
from typing import Optional, List, Dict, Any
from pydantic import Field, field_validator, AliasChoices
from pydantic_settings import BaseSettings, SettingsConfigDict

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.sdk.resources import Resource, SERVICE_NAME, SERVICE_VERSION
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.logging import LoggingInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.instrumentation.requests import RequestsInstrumentor
from opentelemetry import propagate
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

# Imports para métricas
from opentelemetry import metrics
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader

# Logs de OTLP: WARNING para evitar spam de retries cuando el collector no está disponible.
logging.getLogger('opentelemetry.exporter.otlp.proto.grpc.exporter').setLevel(logging.WARNING)
logging.getLogger('opentelemetry.sdk.trace.export').setLevel(logging.WARNING)

# Imports opcionales para Prometheus
try:
    from opentelemetry.exporter.prometheus import PrometheusMetricReader
    from prometheus_client import start_http_server
    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False
    logging.warning("Prometheus metrics exporter no disponible")

# Constantes de protocolo
HTTP_PROTOCOL = "http://"
HTTPS_PROTOCOL = "https://"
# Importar OTLP exporters (HTTP y gRPC)
try:
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter as OTLPSpanExporterHTTP
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter as OTLPMetricExporterHTTP
    OTLP_HTTP_AVAILABLE = True
except ImportError:
    OTLP_HTTP_AVAILABLE = False
    logging.warning("OTLP HTTP exporter no disponible")

try:
    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter as OTLPSpanExporterGRPC
    from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter as OTLPMetricExporterGRPC
    OTLP_GRPC_AVAILABLE = True
except ImportError:
    OTLP_GRPC_AVAILABLE = False
    logging.warning("OTLP gRPC exporter no disponible")


class OTelConfig(BaseSettings):
    """
    Configuración de OpenTelemetry para trazas y métricas.

    Permite configurar exporters, instrumentación automática y recursos
    adicionales para telemetría distribuida.
    """
    
    otlp_instance_name: Optional[str] = Field(default=None, env="OTLP_INSTANCE_NAME")
    
    # Configuración del servicio
    service_name: str = Field(default="wsValidadorDocumentosIA", alias="OTEL_SERVICE_NAME")
    service_version: str = Field(default="1.0.0", alias="OTEL_SERVICE_VERSION")
    service_namespace: str = Field(default="validador-documentos", alias="OTEL_SERVICE_NAMESPACE")
    deployment_environment: str = Field(default="development", alias="OTEL_DEPLOYMENT_ENVIRONMENT")
    
    # Configuración de trazas
    traces_enabled: bool = Field(default=True, alias='OTEL_TRACES_ENABLED')
    traces_exporter: str = Field(default="console", alias='OTEL_TRACES_EXPORTER')
    
    # Configuración de métricas
    metrics_enabled: bool = Field(default=True, alias="OTEL_METRICS_ENABLED")
    metrics_exporter: str = Field(default="prometheus", alias="OTEL_METRICS_EXPORTER")
    prometheus_port: int = Field(default=9090, alias="OTEL_PROMETHEUS_PORT")
    prometheus_bind_address: str = Field(default="0.0.0.0", alias="OTEL_METRICS_BIND_ADDRESS")
    metrics_export_interval: int = Field(default=60, alias="OTEL_METRICS_EXPORT_INTERVAL")
    
    # Configuración OTLP (con soporte para endpoint genérico y específicos)
    otlp_endpoint: Optional[str] = Field(default=None, alias="OTEL_EXPORTER_OTLP_ENDPOINT")
    otlp_traces_endpoint: Optional[str] = Field(default=None, alias="OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
    otlp_metrics_endpoint: Optional[str] = Field(default=None, alias="OTEL_EXPORTER_OTLP_METRICS_ENDPOINT")
    otlp_headers: Optional[str] = Field(default=None, alias="OTEL_EXPORTER_OTLP_HEADERS")
    otlp_protocol: str = Field(default="grpc", alias="OTEL_EXPORTER_OTLP_PROTOCOL")  # grpc o http/protobuf
    
    # Instrumentación automática
    auto_instrument_fastapi: bool = Field(default=True, alias="OTEL_AUTO_INSTRUMENT_FASTAPI")
    auto_instrument_redis: bool = Field(default=True, alias="OTEL_AUTO_INSTRUMENT_REDIS")
    auto_instrument_requests: bool = Field(default=True, alias="OTEL_AUTO_INSTRUMENT_REQUESTS")
    auto_instrument_logging: bool = Field(default=True, alias="OTEL_AUTO_INSTRUMENT_LOGGING")
    
    # Configuración de sampling
    trace_sampling_ratio: float = Field(default=1.0, alias="OTEL_TRACE_SAMPLING_RATIO")
    
    # Configuración de recursos adicionales
    resource_attributes: Optional[str] = Field(default=None, alias="OTEL_RESOURCE_ATTRIBUTES")

    # Configuración de Pydantic v2
    # NO usar env_file aquí porque Config.py ya carga el .env en os.environ
    model_config = SettingsConfigDict(
        case_sensitive=False,
        extra='ignore',
        populate_by_name=True  # Permite usar el alias O el nombre del campo
    )


def add_create_resource(obj_config: OTelConfig) -> Resource:
    """
    Crea un recurso de OpenTelemetry con la información del servicio.

    Args:
        obj_config (OTelConfig): Configuración de OpenTelemetry.

    Returns:
        Resource: Recurso configurado con atributos del servicio.
    """
    dic_attributes = {
        SERVICE_NAME: obj_config.service_name,
        SERVICE_VERSION: obj_config.service_version,
        "service.namespace": obj_config.service_namespace,
        "deployment.environment": obj_config.deployment_environment,
    }
    
    # Agregar atributos adicionales si están configurados
    if obj_config.resource_attributes:
        try:
            dic_additional_attrs = {
                attr.split("=", 1)[0]: attr.split("=", 1)[1]
                for attr in obj_config.resource_attributes.split(",")
                if "=" in attr
            }
            dic_attributes.update(dic_additional_attrs)
        except Exception as e:
            logging.warning(f"Error parsing resource attributes: {e}")
    
    return Resource.create(dic_attributes)


def _parse_otlp_headers(str_headers: Optional[str]) -> Dict[str, str]:
    """
    Parse headers OTLP desde un string.

    Args:
        str_headers (str, opcional): Cadena de headers en formato clave=valor.

    Returns:
        Dict[str, str]: Diccionario con los headers parseados.
    """
    dic_headers = {}
    if str_headers:
        try:
            dic_headers = {
                str_header.split("=", 1)[0]: str_header.split("=", 1)[1]
                for str_header in str_headers.split(",")
                if "=" in str_header
            }
        except Exception as e:
            logging.warning(f"Error parsing OTLP headers: {e}")
    return dic_headers


def _add_console_exporter(obj_provider: TracerProvider):
    """
    Añade un exportador de consola al proveedor de trazas.

    Args:
        obj_provider (TracerProvider): Proveedor de trazas.
    """
    obj_console_exporter = ConsoleSpanExporter()
    obj_provider.add_span_processor(BatchSpanProcessor(
        obj_console_exporter,
        max_queue_size=2048,
        max_export_batch_size=512,
        export_timeout_millis=5000,
        schedule_delay_millis=5000
    ))


def _add_otlp_exporter(obj_provider: TracerProvider, obj_config: OTelConfig):
    """
    Añade un exportador OTLP al proveedor de trazas.

    Args:
        obj_provider (TracerProvider): Proveedor de trazas.
        obj_config (OTelConfig): Configuración de OpenTelemetry.
    """
    dic_headers = _parse_otlp_headers(obj_config.otlp_headers)
    
    # Determinar endpoint
    str_endpoint = _determine_otlp_endpoint(obj_config)
    
    _log_otlp_configuration(str_endpoint, obj_config)
    
    # Determinar protocolo
    str_protocol = obj_config.otlp_protocol.lower()
    
    # Intentar configurar exportador según protocolo
    obj_otlp_exporter = _create_otlp_trace_exporter(str_endpoint, str_protocol, dic_headers)
    
    if obj_otlp_exporter is None:
        return
    
    #  Usar BatchSpanProcessor para exportar spans a Jaeger/OTLP
    # export_timeout_millis reducido a 5s para que retries gRPC no bloqueen threads del pool
    obj_provider.add_span_processor(BatchSpanProcessor(
        obj_otlp_exporter,
        max_queue_size=2048,
        max_export_batch_size=512,
        export_timeout_millis=5000,
        schedule_delay_millis=5000
    ))


def _determine_otlp_endpoint(obj_config: OTelConfig) -> str:
    """Determina el endpoint OTLP a utilizar."""
    str_endpoint = obj_config.otlp_traces_endpoint or obj_config.otlp_endpoint
    
    if not str_endpoint:
        logging.warning(f"No se configuró endpoint OTLP, usando {HTTP_PROTOCOL}localhost:4318")
        str_endpoint = f"{HTTP_PROTOCOL}localhost:4318"
    
    return str_endpoint


def _log_otlp_configuration(str_endpoint: str, obj_config: OTelConfig) -> None:
    """Registra información de configuración OTLP."""


def _remove_protocol_scheme(str_endpoint: str) -> str:
    """Remueve el esquema http:// o https:// del endpoint."""
    if str_endpoint.startswith(HTTP_PROTOCOL):
        return str_endpoint.replace(HTTP_PROTOCOL, "")
    elif str_endpoint.startswith(HTTPS_PROTOCOL):
        return str_endpoint.replace(HTTPS_PROTOCOL, "")
    else:
        return str_endpoint


def _create_otlp_trace_exporter(str_endpoint: str, str_protocol: str, dic_headers: dict) -> Optional[Any]:
    """
    Crea un exportador OTLP de trazas según el protocolo especificado.
    
    Returns:
        Exportador OTLP o None si falla la configuración
    """
    if str_protocol == "grpc" and OTLP_GRPC_AVAILABLE:
        return _create_grpc_trace_exporter(str_endpoint, dic_headers)
    
    if str_protocol != "grpc" and OTLP_HTTP_AVAILABLE:
        return _create_http_trace_exporter(str_endpoint, dic_headers)
    
    # Si llegamos aquí, no hay exportador disponible
    if str_protocol == "grpc":
        logging.error("No hay exportador OTLP gRPC disponible")
    else:
        logging.error("No hay exportador OTLP HTTP disponible")
    
    return None


def _create_grpc_trace_exporter(str_endpoint: str, dic_headers: dict) -> Optional[Any]:
    """Crea un exportador OTLP gRPC para trazas."""
    str_endpoint_grpc = _remove_protocol_scheme(str_endpoint)
    

    try:
        obj_otlp_exporter = OTLPSpanExporterGRPC(
            endpoint=str_endpoint_grpc,
            headers=tuple(dic_headers.items()) if dic_headers else None,
            insecure=True,  # HTTP sin TLS
            timeout=3  # Reducir timeout a 3 segundos para fallar rápido si no está disponible
        )
        return obj_otlp_exporter
    except Exception as e:
        logging.error(f" Error configurando exportador OTLP gRPC: {e}")
        logging.error(f" Verifica que el servidor gRPC esté corriendo en {str_endpoint_grpc}")
        return None


def _create_http_trace_exporter(str_endpoint: str, dic_headers: dict) -> Optional[Any]:
    """Crea un exportador OTLP HTTP para trazas."""
    if not str_endpoint.endswith("/v1/traces"):
        str_endpoint = f"{str_endpoint.rstrip('/')}/v1/traces"
    
    
    try:
        obj_otlp_exporter = OTLPSpanExporterHTTP(
            endpoint=str_endpoint,
            headers=dic_headers
        )
        return obj_otlp_exporter
    except Exception as e:
        logging.error(f" Error configurando exportador OTLP HTTP: {e}")
        return None


def add_configure_tracing(obj_config: OTelConfig, obj_resource: Resource) -> None:
    """
    Configura el proveedor de trazas con los exporters especificados.

    Args:
        obj_config (OTelConfig): Configuración de OpenTelemetry.
        obj_resource (Resource): Recurso asociado al servicio.
    """
    if not obj_config.traces_enabled:
        return
    
    
    # Crear proveedor de trazas
    obj_provider = TracerProvider(resource=obj_resource)
    
    # Configurar exporters
    lst_exporters = obj_config.traces_exporter.split(",")
    
    for str_exporter_name in lst_exporters:
        str_exporter_name = str_exporter_name.strip()
        
        if str_exporter_name == "console":
            _add_console_exporter(obj_provider)
        elif str_exporter_name == "otlp" and (OTLP_GRPC_AVAILABLE or OTLP_HTTP_AVAILABLE):
            _add_otlp_exporter(obj_provider, obj_config)
        else:
            logging.warning(f"Unknown or unavailable trace exporter: {str_exporter_name}")
    
    # Establecer el proveedor global
    trace.set_tracer_provider(obj_provider)


def _create_prometheus_reader() -> Optional[Any]:
    """
    Crea un lector de métricas Prometheus si está disponible.

    Returns:
        Optional[Any]: Lector de métricas Prometheus o None si no está disponible.
    """
    if PROMETHEUS_AVAILABLE:
        reader = PrometheusMetricReader()
        return reader
    logging.info("Prometheus metrics exporter no disponible (opcional)")
    return None


def add_start_prometheus_server(int_port: int = 9090, str_bind_address: str = "0.0.0.0") -> None:
    """
    Inicia el servidor HTTP de Prometheus para exponer métricas.

    Args:
        int_port (int): Puerto donde se expondrán las métricas.
        str_bind_address (str): Dirección IP para bind del servidor (default: 0.0.0.0).
    """
    if not PROMETHEUS_AVAILABLE:
        logging.info("Prometheus no disponible, no se iniciará el servidor HTTP")
        return
    
    try:
        start_http_server(port=int_port, addr=str_bind_address)
        logging.info(f"Servidor de métricas Prometheus iniciado en {str_bind_address}:{int_port}")
        logging.info(f"  Métricas disponibles en: http://{str_bind_address}:{int_port}/metrics")
    except OSError as e:
        if "Address already in use" in str(e):
            logging.warning(f"Puerto {int_port} ya está en uso, servidor Prometheus ya iniciado")
        else:
            logging.error(f"Error iniciando servidor Prometheus: {e}")
    except Exception as e:
        logging.error(f"Error inesperado iniciando Prometheus: {e}")


def _create_otlp_metrics_exporter(obj_config: OTelConfig) -> Optional[Any]:
    """
    Crea un exportador OTLP para métricas.

    Args:
        obj_config (OTelConfig): Configuración de OpenTelemetry.

    Returns:
        Optional[Any]: Exportador OTLP o None si no está disponible.
    """
    str_endpoint = (
        obj_config.otlp_metrics_endpoint or 
        obj_config.otlp_endpoint
    )
    
    if not str_endpoint:
        logging.warning("No se configuró endpoint OTLP para métricas")
        return None
    
    dic_headers = _parse_otlp_headers(obj_config.otlp_headers)
    str_protocol = obj_config.otlp_protocol.lower()
    
    
    if str_protocol == "grpc" and OTLP_GRPC_AVAILABLE:
        return _create_grpc_metrics_exporter(str_endpoint, dic_headers)
    
    if str_protocol != "grpc" and OTLP_HTTP_AVAILABLE:
        return _create_http_metrics_exporter(str_endpoint, dic_headers)
    
    logging.warning("No hay exportador OTLP disponible para métricas")
    return None


def _create_grpc_metrics_exporter(str_endpoint: str, dic_headers: dict) -> Optional[Any]:
    """Crea un exportador OTLP gRPC para métricas con configuración asíncrona."""
    str_endpoint_grpc = _remove_protocol_scheme(str_endpoint)
    
    try:
        # Timeout de 10 segundos (desde .env OTEL_EXPORTER_OTLP_TIMEOUT)
        timeout = int(os.environ.get('OTEL_EXPORTER_OTLP_TIMEOUT', '10'))
        
        exporter = OTLPMetricExporterGRPC(
            endpoint=str_endpoint_grpc,
            headers=tuple(dic_headers.items()) if dic_headers else None,
            insecure=True,
            timeout=timeout
        )
        return exporter
    except Exception as e:
        logging.error(f" Error configurando OTLP gRPC metrics: {e}")
        logging.error(f" Verifica que el servidor gRPC esté corriendo en {str_endpoint_grpc}")
        return None


def _create_http_metrics_exporter(str_endpoint: str, dic_headers: dict) -> Optional[Any]:
    """Crea un exportador OTLP HTTP para métricas."""
    if not str_endpoint.endswith("/v1/metrics"):
        str_endpoint = f"{str_endpoint.rstrip('/')}/v1/metrics"
    
    try:
        exporter = OTLPMetricExporterHTTP(
            endpoint=str_endpoint,
            headers=dic_headers
        )
        return exporter
    except Exception as e:
        logging.error(f" Error configurando OTLP HTTP metrics: {e}")
        return None


def _create_metric_readers(obj_config: OTelConfig) -> tuple[list, bool]:
    """
    Crea una lista de lectores de métricas según la configuración.

    Args:
        obj_config (OTelConfig): Configuración de OpenTelemetry.

    Returns:
        tuple[list, bool]: Tupla con (lista de lectores, flag de Prometheus habilitado).
    """
    lst_readers = []
    bln_prometheus_enabled = False
    
    if "prometheus" in obj_config.metrics_exporter:
        prometheus_reader = _create_prometheus_reader()
        if prometheus_reader:
            lst_readers.append(prometheus_reader)
            bln_prometheus_enabled = True
    
    if "otlp" in obj_config.metrics_exporter:
        otlp_exporter = _create_otlp_metrics_exporter(obj_config)
        if otlp_exporter:
            # Export interval de 60 segundos (configurado desde .env o default)
            export_interval_ms = obj_config.metrics_export_interval * 1000
            
            otlp_reader = PeriodicExportingMetricReader(
                otlp_exporter,
                export_interval_millis=export_interval_ms,
                export_timeout_millis=10000  # Timeout de 10s para export (no bloquea)
            )
            lst_readers.append(otlp_reader)
    
    return lst_readers, bln_prometheus_enabled


def add_configure_metrics(obj_config: OTelConfig, obj_resource: Resource) -> None:
    """
    Configura el proveedor de métricas con los exporters especificados.

    Args:
        obj_config (OTelConfig): Configuración de OpenTelemetry.
        obj_resource (Resource): Recurso asociado al servicio.
    """
    if not obj_config.metrics_enabled:
        return


    try:
        lst_readers, bln_prometheus_enabled = _create_metric_readers(obj_config)

        if not lst_readers:
            logging.warning("No se configuraron readers válidos para métricas")
            return

        # Crear y configurar el MeterProvider
        obj_metrics_provider = MeterProvider(
            resource=obj_resource,
            metric_readers=lst_readers
        )

        # Establecer el proveedor global
        metrics.set_meter_provider(obj_metrics_provider)
        
        # Nota: Las métricas se exponen exclusivamente via FastAPI GET /metrics
        if bln_prometheus_enabled:
            logging.info(
                "Prometheus MetricReader configurado - "
                "Métricas disponibles en FastAPI GET /metrics"
            )

    except Exception as e:
        logging.error(f"Error configurando métricas: {e}")
        raise


def configure_telemetry(obj_config: Optional[OTelConfig] = None) -> None:
    """
    Configura la telemetría del sistema, incluyendo trazas y métricas.

    Args:
        obj_config (OTelConfig, opcional): Configuración de OpenTelemetry.
            Si no se proporciona, se crea una configuración por defecto.
    """
    # Crear configuración por defecto si no se proporciona
    if obj_config is None:
        obj_config = OTelConfig()
    
    #  FIX: Configurar propagator ANTES de configurar trazas
    # Esto permite que FastAPI extraiga headers traceparent/tracestate de peticiones entrantes
    _configure_context_propagation()
    
    resource = add_create_resource(obj_config)

    # Configurar trazas
    add_configure_tracing(obj_config, resource)

    # Configurar métricas
    add_configure_metrics(obj_config, resource)



def _configure_context_propagation() -> None:
    """
    Configura la propagación de contexto W3C Trace Context para trazabilidad distribuida.
    
    Establece TraceContextTextMapPropagator como propagator global para extraer/inyectar
    headers `traceparent` y `tracestate` en peticiones HTTP entre servicios.
    
    HEADERS PROPAGADOS:
    - traceparent: 00-<trace-id>-<span-id>-<trace-flags>
    - tracestate: vendor1=value1,vendor2=value2
    
    CASOS DE USO:
    - API Gateway  wsValidadorDocumentosIA: Extrae traceparent del header HTTP
    - wsValidadorDocumentosIA  Otros servicios: Inyecta traceparent en headers salientes
    """
    # W3C Trace Context es el estándar recomendado por OpenTelemetry
    propagator = TraceContextTextMapPropagator()
    
    # Establecer propagator global para toda la aplicación
    propagate.set_global_textmap(propagator)
    


def shutdown_telemetry() -> None:
    """
    Apaga y libera los recursos de telemetría configurados.
    """
    # Apagar el proveedor de trazas global
    trace_provider = trace.get_tracer_provider()
    if isinstance(trace_provider, TracerProvider):
        trace_provider.shutdown()

    # Apagar el proveedor de métricas global
    meter_provider = metrics.get_meter_provider()
    if isinstance(meter_provider, MeterProvider):
        meter_provider.shutdown()


def get_meter(name: str = __name__, version: str = "1.0.0") -> metrics.Meter:
    """
    Retorna un meter para crear métricas con el nombre y versión especificados.

    Args:
        name (str): Nombre del meter (típicamente el nombre del módulo).
        version (str): Versión del meter.

    Returns:
        metrics.Meter: Meter configurado para crear métricas.
    """
    meter_provider = metrics.get_meter_provider()
    return meter_provider.get_meter(name, version)
