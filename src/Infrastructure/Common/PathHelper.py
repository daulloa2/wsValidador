
"""
Utilidad multiplataforma para gestion de rutas de archivos y directorios.

Este modulo centraliza la logica de rutas para garantizar compatibilidad entre Windows y Linux/Unix.

Caracteristicas:
    - Deteccion automatica de sistema operativo
    - Rutas de logs adaptativas (Windows: C:/Logs, Linux: /var/log)
    - Rutas temporales multiplataforma
    - Normalizacion de rutas con pathlib
    - Creacion segura de directorios

Ejemplo:
    from src.Infrastructure.Common.PathHelper import PathHelper
    log_dir = PathHelper.get_logs_base()
    PathHelper.ensure_dir_exists(log_dir)
    tmp_file = PathHelper.get_temp_dir() / 'myfile.txt'
"""
import platform
import tempfile
from pathlib import Path
from typing import Optional
import logging

logger = logging.getLogger(__name__)

# Import Config for dynamic log path from environment variables
try:
    from src.Infrastructure.Config import ConfiguracionCleanup
    _config_available = True
except ImportError:
    _config_available = False

class PathHelper:
    """
    Helper estatico para gestion multiplataforma de rutas.

    Centraliza la logica de rutas para evitar codigo hardcoded y garantizar compatibilidad entre Windows y Linux.

    Atributos:
        IS_WINDOWS (bool): True si se ejecuta en Windows.
        IS_LINUX (bool): True si se ejecuta en Linux.
        SYSTEM_NAME (str): Nombre del sistema operativo.
    """
    
    IS_WINDOWS: bool = platform.system() == "Windows"
    IS_LINUX: bool = platform.system() == "Linux"
    SYSTEM_NAME: str = platform.system()
    
    @staticmethod
    def get_logs_base(service_name: str = "wsValidadorDocumentosIA") -> Path:
        """
        Obtiene el directorio base para logs.

        Prioriza LOGS_DIR desde Config (variable de entorno). Si no está disponible,
        usa rutas por defecto según el sistema operativo.

        Args:
            service_name (str): Nombre del servicio. Por defecto 'wsValidadorDocumentosIA'.

        Returns:
            Path: Directorio base para logs.
        """
        # Intentar obtener desde Config primero (usa LOGS_DIR de .env)
        if _config_available:
            try:
                cleanup_config = ConfiguracionCleanup()
                if cleanup_config.str_logs_dir:
                    return Path(cleanup_config.str_logs_dir)
            except Exception as e:
                logger.debug(f"No se pudo obtener logs_dir desde Config: {e}")
        
        # Fallback a rutas por defecto según OS
        if PathHelper.IS_WINDOWS:
            return Path(f"C:/Logs/{service_name}")
        else:
            return Path(f"/var/log/{service_name}")
    
    @staticmethod
    def get_temp_dir() -> Path:
        """
        Obtiene el directorio temporal del sistema operativo.

        Returns:
            Path: Directorio temporal del sistema.
        """
        return Path(tempfile.gettempdir())
    
    @staticmethod
    def normalize_path(path_str: str) -> Path:
        """
        Normaliza una ruta de string a Path multiplataforma.

        Args:
            path_str (str): Ruta como string (puede tener \\ o /).

        Returns:
            Path: Ruta normalizada y resuelta.
        """
        return Path(path_str).resolve()
    
    @staticmethod
    def ensure_dir_exists(directory: Path, mode: int = 0o755) -> None:
        """
        Crea el directorio si no existe (incluyendo padres).

        Args:
            directory (Path): Directorio a crear.
            mode (int): Permisos Unix. Por defecto 0o755.

        Raises:
            OSError: Si no se puede crear el directorio por permisos.
        """
        try:
            directory.mkdir(parents=True, exist_ok=True, mode=mode)
            logger.debug(f"Directorio creado/verificado: {directory}")
        except PermissionError as e:
            logger.error(f"Error de permisos al crear directorio {directory}: {e}")
            raise
        except Exception as e:
            logger.error(f"Error al crear directorio {directory}: {e}")
            raise
    
    @staticmethod
    def strip_path_separators(path_str: str) -> str:
        """
        Elimina separadores de ruta al inicio de un string.

        Args:
            path_str (str): String de ruta.

        Returns:
            str: String sin separadores al inicio.
        """
        return path_str.lstrip("/\\")
    
    @staticmethod
    def join_paths(base: Path, *parts: str) -> Path:
        """
        Une rutas de forma segura y multiplataforma.

        Args:
            base (Path): Ruta base.
            *parts (str): Partes adicionales de la ruta.

        Returns:
            Path: Ruta unida y normalizada.
        """
        result = base
        for part in parts:
            result = result / PathHelper.strip_path_separators(part)
        return result.resolve()
    
    @staticmethod
    def get_file_path_for_today(
        base_dir: Path,
        filename_pattern: str = "{date}.txt",
        date_format: str = "%Y%m%d"
    ) -> Path:
        """
        Genera ruta de archivo con la fecha actual.

        Args:
            base_dir (Path): Directorio base.
            filename_pattern (str): Patron con {date} como placeholder. Por defecto '{date}.txt'.
            date_format (str): Formato de fecha (strftime). Por defecto '%Y%m%d'.

        Returns:
            Path: Ruta completa del archivo.
        """
        from datetime import datetime
        date_str = datetime.now().strftime(date_format)
        filename = filename_pattern.format(date=date_str)
        return base_dir / filename
    
    @staticmethod
    def is_path_safe(path_str: str) -> bool:
        """
        Verifica si una ruta es segura (sin path traversal).

        Args:
            path_str (str): Ruta a verificar.

        Returns:
            bool: True si la ruta es segura.
        """
        # Convertir a Path y resolver
        try:
            normalized = Path(path_str).resolve()
            # Verificar que no contiene ..
            return ".." not in str(normalized.parts)
        except Exception:
            return False
    
    @staticmethod
    def get_relative_path(path: Path, base: Path) -> Optional[Path]:
        """
        Obtiene la ruta relativa entre dos paths.

        Args:
            path (Path): Ruta completa.
            base (Path): Ruta base.

        Returns:
            Optional[Path]: Ruta relativa, o None si no estan relacionadas.
        """
        try:
            return path.relative_to(base)
        except ValueError:
            return None


def get_default_log_path(service_name: str = "wsValidadorDocumentosIA") -> Path:
    """
    Funcion de conveniencia para obtener la ruta de logs por defecto.

    Args:
        service_name (str): Nombre del servicio.

    Returns:
        Path: Directorio de logs.
    """
    return PathHelper.get_logs_base(service_name)


def create_log_directory(service_name: str = "wsValidadorDocumentosIA") -> Path:
    """
    Funcion de conveniencia que crea y retorna el directorio de logs.

    Args:
        service_name (str): Nombre del servicio.

    Returns:
        Path: Directorio de logs creado.
    """
    log_dir = PathHelper.get_logs_base(service_name)
    PathHelper.ensure_dir_exists(log_dir)
    return log_dir


__all__ = [
    "PathHelper",
    "get_default_log_path",
    "create_log_directory"
]
