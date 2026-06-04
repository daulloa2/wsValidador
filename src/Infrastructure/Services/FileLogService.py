"""
Servicio de logging en archivos con rotacion y manejo de logs.

Este modulo proporciona un servicio para registrar logs en archivos con rotacion diaria y metodos para diferentes niveles de log.
"""

import os
import logging
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Optional
from datetime import datetime
import time

# OpenTelemetry para obtener Trace ID
from opentelemetry import trace

# PathHelper para rutas correctas de logs
from src.Infrastructure.Common.PathHelper import get_default_log_path

# Config para obtener TRAMAS_PATH/LOGS_DIR
try:
    from src.Infrastructure.Config import ConfiguracionCleanup
    _config_available = True
except ImportError:
    _config_available = False


class DailyRotatingFileHandler(logging.Handler):
    """
    Handler que crea archivos de log con fecha en el nombre ({APP_NAME}{YYYYMMDD}.txt).
    """
    
    def __init__(self, base_path: str, file_extension: str = ".txt", retained_days: int = 168, app_name: str = "Application"):
        super().__init__()
        self.base_path = base_path
        self.file_extension = file_extension
        self.retained_days = retained_days
        self.app_name = app_name
        self.current_file = None
        self.current_date = None
        
        # Crear el directorio base si no existe
        Path(self.base_path).mkdir(parents=True, exist_ok=True)
        
    def _get_log_filename(self) -> str:
        """
        Genera el nombre del archivo con la fecha actual.
        """
        fecha = datetime.now().strftime("%Y%m%d")
        return os.path.join(self.base_path, f"{self.app_name}{fecha}{self.file_extension}")
    
    def _cleanup_old_files(self):
        """
        Elimina archivos antiguos segun retained_days.
        """
        try:
            import glob
            pattern = os.path.join(self.base_path, f"{self.app_name}*{self.file_extension}")
            files = glob.glob(pattern)
            
            # Ordenar por fecha de modificación
            files.sort(key=os.path.getmtime, reverse=True)
            
            # Eliminar archivos antiguos (mantener solo retained_days)
            for old_file in files[self.retained_days:]:
                try:
                    os.remove(old_file)
                except Exception:
                    pass
        except Exception:
            pass
    
    def emit(self, record):
        """
        Escribe el registro en el archivo correspondiente al dia actual.
        """
        try:
            # Obtener fecha actual
            fecha_actual = datetime.now().strftime("%Y%m%d")
            
            # Si cambió el día, cerrar archivo anterior y abrir nuevo
            if fecha_actual != self.current_date:
                if self.current_file:
                    self.current_file.close()
                
                filename = self._get_log_filename()
                self.current_file = open(filename, 'a', encoding='utf-8')
                self.current_date = fecha_actual
                
                # Limpiar archivos antiguos
                self._cleanup_old_files()
            
            # Escribir al archivo
            msg = self.format(record)
            self.current_file.write(msg + '\n')
            self.current_file.flush()
            
        except Exception:
            self.handleError(record)
    
    def close(self):
        """
        Cierra el archivo actual.
        """
        if self.current_file:
            self.current_file.close()
        super().close()


class TraceIdFormatter(logging.Formatter):
    """
    Formatter personalizado que agrega Trace ID de OpenTelemetry.
    """

    def format(self, record):
        """
        Agrega el Trace ID al registro antes de formatear.

        Args:
            record (logging.LogRecord): Registro de log a formatear.

        Returns:
            str: Registro formateado con Trace ID.
        """
        # Obtener Trace ID actual
        trace_id = self._get_trace_id()
        record.trace_id = trace_id
        return super().format(record)
    
    def _get_trace_id(self) -> str:
        """
        Obtiene el Trace ID actual de OpenTelemetry.

        Returns:
            str: Trace ID actual o "no-trace------" si no esta disponible.
        """
        try:
            current_span = trace.get_current_span()
            if current_span and current_span.get_span_context().is_valid:
                trace_id_int = current_span.get_span_context().trace_id
                # Primeros 16 caracteres del trace_id hex
                return format(trace_id_int, '032x')[:16]
            else:
                return "no-trace------"
        except Exception:
            return "no-trace------"


class FileLogService:
    """
    Servicio de logging en archivos con rotacion temporal.
    """

    _logger: Optional[logging.Logger] = None
    _configured: bool = False

    @classmethod
    def configure(
        cls,
        enabled: bool = True,
        log_path: Optional[str] = None,
        file_extension: str = ".txt",
        minimum_level: str = "INFO",
        rolling_interval: str = "day",
        file_size_limit_bytes: int = 4 * 1024 * 1024 * 1024,
        retained_file_count: int = 168
    ) -> None:
        """
        Configura el servicio de logging en archivos.

        Args:
            enabled (bool): Habilita o deshabilita el guardado de logs.
            log_path (str, optional): Directorio donde guardar los logs. Si es None, usa ruta por defecto.
            file_extension (str): Extension del archivo (.txt, .log, .json).
            minimum_level (str): Nivel minimo de log (DEBUG, INFO, etc.).
            rolling_interval (str): Intervalo de rotacion (hour, day, midnight).
            file_size_limit_bytes (int): Tamano maximo del archivo en bytes.
            retained_file_count (int): Cantidad de archivos a retener.
        """
        if cls._configured:
            return  # Ya configurado
        
        cls._logger = logging.getLogger("FileLogService")
        cls._logger.setLevel(getattr(logging, minimum_level.upper(), logging.INFO))
        cls._logger.handlers.clear()
        cls._logger.propagate = False  # No propagar a loggers padre
        
        if enabled:
            # Si no se especifica log_path, usar ruta desde Config o PathHelper
            app_name = "Application"  # Default
            if log_path is None:
                # Intentar obtener desde Config primero
                if _config_available:
                    try:
                        cleanup_config = ConfiguracionCleanup()
                        log_path = cleanup_config.str_logs_dir
                        # Obtener APP_NAME desde variables de entorno
                        app_name = os.getenv('APP_NAME', 'Application')
                    except Exception:
                        # Si Config falla, usar PathHelper (que ahora también intenta leer Config)
                        log_path = None
            
            # Fallback a PathHelper si Config no está disponible o no tiene la ruta
            if not log_path:
                log_path_obj = get_default_log_path()
                log_path = str(log_path_obj)
            
            # Crear directorio si no existe
            Path(log_path).mkdir(parents=True, exist_ok=True)
            
            # Usar handler personalizado que crea archivos con fecha en el nombre
            # Formato: {APP_NAME}{YYYYMMDD}.txt (ej: wsValidadorDocumentosIA20251125.txt)
            file_handler = DailyRotatingFileHandler(
                base_path=log_path,
                file_extension=file_extension,
                retained_days=retained_file_count,
                app_name=app_name
            )
            
            # Formato con Trace ID para correlación con Jaeger/wsLogs/Tramas
            # "2024-10-17 14:30:45 [a1b2c3d4e5f6] [INFO    ] Message here"
            formatter = TraceIdFormatter(
                fmt='{asctime} [{trace_id}] [{levelname:^8s}] {message}',
                datefmt='%Y-%m-%d %H:%M:%S',
                style='{'
            )
            file_handler.setFormatter(formatter)
            cls._logger.addHandler(file_handler)
        
        # Handler de consola (opcional, para desarrollo)
        console_handler = logging.StreamHandler()
        console_formatter = logging.Formatter(
            fmt='%(asctime)s [%(levelname)s] %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        console_handler.setFormatter(console_formatter)
        cls._logger.addHandler(console_handler)
        
        cls._configured = True
    
    @classmethod
    def get_logger(cls) -> logging.Logger:
        """
        Obtiene el logger configurado.

        Returns:
            logging.Logger: Logger configurado.
        """
        if not cls._configured:
            cls.configure()
        return cls._logger
    
    # ========================================================================
    # Métodos de logging (API similar a Serilog)
    # ========================================================================
    
    @classmethod
    def verbose(cls, message: str, **context) -> None:
        """
        Registra un mensaje con nivel VERBOSE (DEBUG en Python).

        Args:
            message (str): Mensaje a registrar.
            **context: Contexto adicional para el log.
        """
        if not cls._configured:
            cls.configure()
        if cls._logger:
            cls._logger.debug(message, extra=context)
    
    @classmethod
    def debug(cls, message: str, **context) -> None:
        """
        Registra un mensaje con nivel DEBUG.

        Args:
            message (str): Mensaje a registrar.
            **context: Contexto adicional para el log.
        """
        if not cls._configured:
            cls.configure()
        if cls._logger:
            cls._logger.debug(message, extra=context)
    
    @classmethod
    def information(cls, message: str, **context) -> None:
        """
        Registra un mensaje con nivel INFO.

        Args:
            message (str): Mensaje a registrar.
            **context: Contexto adicional para el log.
        """
        if not cls._configured:
            cls.configure()
        if cls._logger:
            cls._logger.info(message, extra=context)
    
    @classmethod
    def warning(cls, message: str, **context) -> None:
        """
        Registra un mensaje con nivel WARNING.

        Args:
            message (str): Mensaje a registrar.
            **context: Contexto adicional para el log.
        """
        if not cls._configured:
            cls.configure()
        if cls._logger:
            cls._logger.warning(message, extra=context)
    
    @classmethod
    def error(cls, message: str, exc: Optional[Exception] = None, **context) -> None:
        """
        Registra un mensaje con nivel ERROR.

        Args:
            message (str): Mensaje de error.
            exc (Exception, opcional): Excepcion capturada.
            **context: Contexto adicional para el log.
        """
        if not cls._configured:
            cls.configure()
        if cls._logger:
            if exc:
                cls._logger.error(f"{message}: {str(exc)}", exc_info=exc, extra=context)
            else:
                cls._logger.error(message, extra=context)
    
    @classmethod
    def critical(cls, message: str, exc: Optional[Exception] = None, **context) -> None:
        """
        Registra un mensaje con nivel CRITICAL.

        Args:
            message (str): Mensaje critico.
            exc (Exception, opcional): Excepcion capturada.
            **context: Contexto adicional para el log.
        """
        if not cls._configured:
            cls.configure()
        if cls._logger:
            if exc:
                cls._logger.critical(f"{message}: {str(exc)}", exc_info=exc, extra=context)
            else:
                cls._logger.critical(message, extra=context)


# ==============================================================================
# Singleton Global (conveniente para imports)
# ==============================================================================

def get_file_log_service() -> logging.Logger:
    """
    Obtiene la instancia global del logger de archivos.

    Returns:
        logging.Logger: Logger configurado.
    """
    return FileLogService.get_logger()
