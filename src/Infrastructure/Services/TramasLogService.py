"""
Servicio para registro de tramas en archivos TXT con rotacion diaria y file locking.

Este modulo permite registrar tramas en archivos de texto con formato legible, soporte para rotacion diaria, serializacion JSON y escritura segura en entornos multihilo.
"""

import os
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from filelock import FileLock, Timeout

from opentelemetry import trace
from dotenv import load_dotenv

from src.Infrastructure.Common.PathHelper import PathHelper, get_default_log_path

# Cargar variables de entorno desde .env
load_dotenv()


class TramasLogService:
    """
    Servicio para registro de tramas en archivos TXT.

    Permite registrar tramas en archivos de texto con formato legible, soporte para rotacion diaria, serializacion JSON y escritura segura en entornos multihilo. Multiplataforma, thread-safe y con integracion OpenTelemetry.
    """

    _lock = threading.Lock()
    _configured = False
    _base_path: Optional[Path] = None
    _enabled: bool = True

    @classmethod
    def configure(
        cls,
        enabled: bool = None,
        base_path: str = None
    ) -> None:
        """
        Configura el servicio de registro de tramas.

        Args:
            enabled (bool, opcional): Indica si el servicio esta habilitado. Si es None, se toma de .env.
            base_path (str, opcional): Directorio base donde guardar las tramas. Si es None, se toma de .env.
        """
        if cls._configured:
            return

        # Obtener valores de .env si no se proporcionan
        if enabled is None:
            enabled = os.getenv("TRAMAS_LOG_ENABLED", "true").lower() == "true"
        
        if base_path is None:
            # Intentar obtener de .env primero
            env_path = os.getenv("TRAMAS_LOG_BASE_PATH")
            if env_path:
                cls._base_path = Path(env_path)
            else:
                # Usar PathHelper para ruta multiplataforma
                cls._base_path = get_default_log_path()
        else:
            cls._base_path = Path(base_path)

        cls._enabled = enabled
        cls._configured = True

        if enabled:
            # Usar PathHelper para crear directorio de forma segura
            PathHelper.ensure_dir_exists(cls._base_path)

    @classmethod
    def registrar_tramas(
        cls,
        str_tipo: str,
        obj: Any,
        ruta_relativa: Optional[str] = None
    ) -> None:
        """
        Registra una trama en un archivo TXT con formato legible.

        Args:
            str_tipo (str): Tipo de trama (REQUEST, RESPONSE, ERROR, etc.).
            obj (Any): Objeto a serializar.
            ruta_relativa (Optional[str]): Ruta relativa opcional.
        """
        if not cls._configured:
            cls.configure()

        if not cls._enabled:
            return

        try:
            # Determinar directorio de archivo usando PathHelper
            if ruta_relativa:
                # Unir ruta relativa de forma segura
                ruta_archivo = PathHelper.join_paths(
                    Path(os.getcwd()),
                    ruta_relativa
                )
            else:
                ruta_archivo = cls._base_path

            # Crear directorio de forma segura y multiplataforma
            PathHelper.ensure_dir_exists(ruta_archivo)

            # Generar ruta de archivo con fecha actual
            file_path = PathHelper.get_file_path_for_today(
                ruta_archivo,
                filename_pattern="{date}.txt"
            )

            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            trace_id = cls._get_trace_id()

            try:
                if hasattr(obj, '__dict__') and not isinstance(obj, dict):
                    obj_dict = cls._serialize_object(obj)
                else:
                    obj_dict = obj

                json_data = json.dumps(obj_dict, ensure_ascii=False)
            except Exception as ex:
                json_data = f'{{"error": "Serialization failed: {str(ex)}"}}'

            nivel = "ERROR" if str_tipo == "ERROR" else "INFO "
            linea = f"{timestamp} [{trace_id}] [{nivel}] [{str_tipo}] {json_data}\n"

            with cls._lock:
                lock_file = f"{str(file_path)}.lock"  # Convertir Path a string
                lock = FileLock(lock_file, timeout=5)

                try:
                    with lock:
                        with open(file_path, 'a', encoding='utf-8') as f:
                            f.write(linea)
                except Timeout:
                    # Fallback sin lock si hay timeout
                    with open(file_path, 'a', encoding='utf-8') as f:
                        f.write(linea)

        except Exception as ex:
            print(f"Error en TramasLogService: {str(ex)}")

    @classmethod
    def _serialize_object(cls, obj: Any) -> Any:
        """
        Serializa un objeto Python de forma recursiva.

        Args:
            obj (Any): Objeto a serializar.

        Returns:
            Any: Objeto serializado.
        """
        if isinstance(obj, dict):
            return {k: cls._serialize_object(v) for k, v in obj.items()}
        elif isinstance(obj, (list, tuple)):
            return [cls._serialize_object(item) for item in obj]
        elif hasattr(obj, '__dict__'):
            return cls._serialize_object(obj.__dict__)
        elif isinstance(obj, (str, int, float, bool, type(None))):
            return obj
        else:
            return str(obj)

    @classmethod
    def _get_trace_id(cls) -> str:
        """
        Obtiene el Trace ID actual de OpenTelemetry.

        Returns:
            str: Trace ID en formato hexadecimal o un fallback.
        """
        try:
            current_span = trace.get_current_span()

            if current_span and current_span.get_span_context().is_valid:
                trace_id_int = current_span.get_span_context().trace_id
                trace_id_hex = format(trace_id_int, '032x')[:16]
                return trace_id_hex
            else:
                return datetime.now().strftime("%Y%m%d%H%M%S%f")[:16]
        except Exception:
            return datetime.now().strftime("%Y%m%d%H%M%S%f")[:16]

    @classmethod
    def registrar_request(cls, obj_header: Any, obj_body: Any, ruta: Optional[str] = None) -> None:
        """
        Registra una trama de tipo REQUEST.

        Args:
            obj_header (Any): Header del request.
            obj_body (Any): Body del request.
            ruta (Optional[str]): Ruta opcional.
        """
        obj_request = {
            "Header": cls._serialize_object(obj_header) if obj_header else None,
            "Body": cls._serialize_object(obj_body) if obj_body else None
        }
        cls.registrar_tramas("REQUEST", obj_request, ruta)

    @classmethod
    def registrar_response(cls, obj_res_comun: Any, obj_body: Any, ruta: Optional[str] = None) -> None:
        """
        Registra una trama de tipo RESPONSE.

        Args:
            obj_res_comun (Any): ResComun del response.
            obj_body (Any): Body del response.
            ruta (Optional[str]): Ruta opcional.
        """
        obj_response = {
            "ResComun": cls._serialize_object(obj_res_comun) if obj_res_comun else None,
            "Body": cls._serialize_object(obj_body) if obj_body else None
        }
        cls.registrar_tramas("RESPONSE", obj_response, ruta)

    @classmethod
    def registrar_error(cls, str_error: str, obj_context: Optional[Any] = None, ruta: Optional[str] = None) -> None:
        """
        Registra una trama de tipo ERROR.

        Args:
            str_error (str): Mensaje de error.
            obj_context (Optional[Any]): Contexto adicional.
            ruta (Optional[str]): Ruta opcional.
        """
        obj_error = {
            "Error": str_error,
            "Context": cls._serialize_object(obj_context) if obj_context else None,
            "Timestamp": datetime.now().isoformat()
        }
        cls.registrar_tramas("ERROR", obj_error, ruta)


# ==============================================================================
# Factory Function
# ==============================================================================

def get_tramas_log_service() -> type[TramasLogService]:
    """
    Obtiene la clase TramasLogService.

    Returns:
        type[TramasLogService]: Clase TramasLogService.
    """
    return TramasLogService
