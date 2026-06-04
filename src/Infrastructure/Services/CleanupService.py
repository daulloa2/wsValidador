
"""
Servicio de limpieza automatica de archivos temporales y logs.

Este modulo proporciona un servicio para limpiar archivos temporales y logs antiguos de manera automatica y periodica.
"""

import asyncio
import contextlib
import logging
import time
from pathlib import Path
from typing import Optional
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


class CleanupService:
    """
    Servicio de limpieza automatica en background.

    Limpia archivos temporales y logs antiguos sin afectar el rendimiento. Se ejecuta en intervalos configurables usando asyncio tasks.
    """

    def __init__(
        self,
        temp_dir: str = "/app/temp",
        logs_dir: str = "/app/Logs",
        temp_max_age_hours: int = 24,
        logs_max_age_days: int = 15,  # Cambiar a 15 días (quincenal)
        cleanup_interval_hours: int = 360,  # Cambiar a 360 horas = 15 días (quincenal)
        enabled: bool = True
    ):
        """
        Inicializa el servicio de limpieza.

        Args:
            temp_dir (str): Directorio de archivos temporales.
            logs_dir (str): Directorio de logs.
            temp_max_age_hours (int): Edad maxima de archivos temporales en horas.
            logs_max_age_days (int): Edad maxima de logs en dias (defecto: 15 dias - quincenal).
            cleanup_interval_hours (int): Intervalo entre ejecuciones de limpieza (defecto: 360 horas = 15 dias).
            enabled (bool): Si el servicio esta habilitado.
        """
        self.temp_dir = Path(temp_dir)
        self.logs_dir = Path(logs_dir)
        self.temp_max_age_seconds = temp_max_age_hours * 3600
        self.logs_max_age_seconds = logs_max_age_days * 86400
        self.cleanup_interval_seconds = max(cleanup_interval_hours * 3600, 60)
        self.enabled = enabled
        
        self._cleanup_task: Optional[asyncio.Task] = None
        self._is_running = False
        
        # Métricas
        self.metrics = {
            "temp_files_deleted": 0,
            "temp_bytes_freed": 0,
            "log_files_deleted": 0,
            "log_bytes_freed": 0,
            "last_cleanup_time": None,
            "errors": 0
        }

    async def start(self) -> None:
        """
        Inicia el servicio de limpieza en background.
        """
        if not self.enabled:
            return

        if self._is_running:
            logger.warning("CleanupService ya está ejecutándose")
            return

        self._is_running = True
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())
        await asyncio.sleep(0)  # Yield control to event loop

    async def stop(self) -> None:
        """
        Detiene el servicio de limpieza.
        """
        if not self._is_running:
            return

        self._is_running = False
        
        if self._cleanup_task and not self._cleanup_task.done():
            self._cleanup_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._cleanup_task
        

    async def _cleanup_loop(self) -> None:
        """
        Loop principal de limpieza ejecutado en background.
        """
        try:
            # Esperar 5 minutos antes de la primera limpieza (dar tiempo a que la app inicie)
            await asyncio.sleep(300)
            
            while self._is_running:
                try:
                    await self._perform_cleanup()
                except Exception as e:
                    logger.error(f"Error en cleanup loop: {e}", exc_info=True)
                    self.metrics["errors"] += 1
                
                # Esperar hasta la siguiente ejecución
                await asyncio.sleep(self.cleanup_interval_seconds)
        except asyncio.CancelledError:
            logger.info("Cleanup task cancelada")
            raise

    async def _perform_cleanup(self) -> None:
        """
        Ejecuta la limpieza de archivos.
        """
        # Ejecutar en thread pool para no bloquear el event loop
        loop = asyncio.get_event_loop()
        
        temp_deleted, temp_bytes = await loop.run_in_executor(
            None, self._cleanup_directory, self.temp_dir, self.temp_max_age_seconds
        )
        
        log_deleted, log_bytes = await loop.run_in_executor(
            None, self._cleanup_directory, self.logs_dir, self.logs_max_age_seconds
        )
        
        # Actualizar métricas
        self.metrics["temp_files_deleted"] += temp_deleted
        self.metrics["temp_bytes_freed"] += temp_bytes
        self.metrics["log_files_deleted"] += log_deleted
        self.metrics["log_bytes_freed"] += log_bytes
        self.metrics["last_cleanup_time"] = datetime.now().isoformat()

    def _cleanup_directory(self, directory: Path, max_age_seconds: int) -> tuple[int, int]:
        """
        Limpia archivos antiguos de un directorio.

        Args:
            directory (Path): Directorio a limpiar.
            max_age_seconds (int): Edad maxima de archivos en segundos.

        Returns:
            tuple: (archivos eliminados, bytes liberados).
        """
        if not directory.exists():
            logger.warning(f"Directorio no existe: {directory}")
            return 0, 0

        deleted_count = 0
        bytes_freed = 0
        current_time = time.time()
        
        try:
            for file_path in directory.rglob("*"):
                if not file_path.is_file():
                    continue
                
                try:
                    # Verificar edad del archivo
                    file_age = current_time - file_path.stat().st_mtime
                    
                    if file_age > max_age_seconds:
                        file_size = file_path.stat().st_size
                        file_path.unlink()
                        deleted_count += 1
                        bytes_freed += file_size
                
                except Exception as e:
                    logger.warning(f"Error eliminando {file_path}: {e}")
                    continue
        
        except Exception as e:
            logger.error(f"Error limpiando directorio {directory}: {e}")
        
        return deleted_count, bytes_freed

    async def cleanup_now(self) -> dict:
        """
        Ejecuta limpieza inmediata (util para testing o triggers manuales).

        Returns:
            dict: Resultados de la limpieza.
        """
        
        loop = asyncio.get_event_loop()
        
        temp_deleted, temp_bytes = await loop.run_in_executor(
            None, self._cleanup_directory, self.temp_dir, self.temp_max_age_seconds
        )
        
        log_deleted, log_bytes = await loop.run_in_executor(
            None, self._cleanup_directory, self.logs_dir, self.logs_max_age_seconds
        )
        
        return {
            "temp_files_deleted": temp_deleted,
            "temp_bytes_freed": temp_bytes,
            "log_files_deleted": log_deleted,
            "log_bytes_freed": log_bytes,
            "timestamp": datetime.now().isoformat()
        }

    def get_metrics(self) -> dict:
        """
        Obtiene metricas del servicio de limpieza.

        Returns:
            dict: Metricas acumuladas.
        """
        return {
            **self.metrics,
            "is_running": self._is_running,
            "enabled": self.enabled,
            "temp_dir": str(self.temp_dir),
            "logs_dir": str(self.logs_dir),
            "temp_max_age_hours": self.temp_max_age_seconds / 3600,
            "logs_max_age_days": self.logs_max_age_seconds / 86400,
            "cleanup_interval_hours": self.cleanup_interval_seconds / 3600
        }
