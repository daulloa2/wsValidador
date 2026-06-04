"""
Detector de firmas manuscritas usando ONNX Runtime.

Implementa deteccion ML con gestion de recursos optimizada para CPU.
"""

from __future__ import annotations
from typing import List, Dict, Any, Optional
from pathlib import Path
import hashlib
import logging
import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
import os
import psutil

# ML Inference Engine
from .ONNXInferenceEngine import ONNXInferenceEngine

# Domain imports
from src.Domain.Entities.DocumentoIA import DocumentoIA
from src.Domain.Entities.DeteccionFirma import DeteccionFirma
from src.Domain.Ports.DetectorFirmasPort import IDetectorFirmas
from src.Domain.Exceptions import (
    ErrorConfiguracionModelo,
    ErrorProcesamiento,
    ErrorValidacion,
)
from src.Infrastructure.Config import ConfiguracionSistema
from src.Infrastructure.Resilience.CircuitBreaker import CircuitBreaker

# Metricas Prometheus
from src.Infrastructure.Telemetry.PrometheusMetrics import (
    record_inference_success,
    record_inference_error,
    record_inference_timeout,
    record_detections_by_confidence,
    set_model_info
)


class DetectorFirmasYOLO(IDetectorFirmas):
    """
    Detector de firmas manuscritas usando ONNX Runtime.

    Responsabilidades:
    - Inferencia ML con YOLO ONNX para deteccion de firmas
    - Gestion optimizada de recursos CPU
    - Metricas y telemetria de inferencias
    """

    def __init__(
        self,
        configuracion: Optional[ConfiguracionSistema] = None,
        int_max_workers: Optional[int] = None,
        keep_warm_service = None,
    ):
        """Inicializa detector con configuracion y gestion de recursos.

        Args:
            configuracion: Configuracion del sistema y modelo YOLO
            int_max_workers: Workers para procesamiento paralelo (default: auto)
            keep_warm_service: Servicio opcional para notificar inferencias reales
        """
        # Calcular workers óptimos si no se especifica
        if int_max_workers is None:
            int_max_workers = self.get_calcular_workers_optimos()

        if int_max_workers <= 0:
            raise ErrorValidacion("El número de workers debe ser mayor a 0")

        self.configuracion = configuracion
        self._modelo: Optional[ONNXInferenceEngine] = None
        self._bln_esta_inicializado = False
        self.dic_informacion_modelo: Dict[str, Any] = {}
        self._executor = ThreadPoolExecutor(max_workers=int_max_workers)
        self._int_max_workers = int_max_workers
        self._logger = logging.getLogger(__name__)
        self._keep_warm_service = keep_warm_service

        # Estado local
        self._last_inference_time = 0.0
        
        # Circuit Breaker para proteger contra fallos repetidos
        from src.Infrastructure.Resilience.CircuitBreaker import CircuitBreakerConfig
        self._circuit_breaker = CircuitBreaker(
            name="yolo_detector",
            config=CircuitBreakerConfig(
                failure_threshold=5,  # 5 fallos consecutivos abren el circuito
                recovery_timeout=30.0,  # 30s antes de intentar recovery
                expected_exception=ErrorProcesamiento
            )
        )

    @staticmethod
    def get_calcular_workers_optimos() -> int:
        """
        Calcula el numero optimo de workers basado en recursos del sistema.

        Returns:
            int: Numero optimo de workers para ThreadPoolExecutor.
        """
        try:
            # Intentar obtener CPUs efectivas respetando cgroup limits (Docker --cpus)
            int_cpu_cores = DetectorFirmasYOLO._get_effective_cpu_count()

            # Obtener memoria disponible en GB
            obj_memory = psutil.virtual_memory()
            flt_memory_gb = obj_memory.available / (1024**3)

            # ONNX Runtime usa CPU, calcular workers basado en cores efectivas
            # Con 4 CPUs: max(2, 4//2) = 2 workers (correcto)
            int_base_workers = max(2, int_cpu_cores // 2)

            # Ajustar por memoria disponible (ONNX necesita ~1GB por worker)
            int_memory_limited_workers = max(2, int(flt_memory_gb / 1.0))

            # Tomar el mínimo para evitar sobrecarga (cap en 4 para contenedores)
            int_optimal_workers = min(int_base_workers, int_memory_limited_workers, 4)

            return int_optimal_workers

        except Exception:
            # Fallback seguro si hay error en cálculo
            return 2
    
    @staticmethod
    def _get_effective_cpu_count() -> int:
        """
        Obtiene el número real de CPUs disponibles, respetando cgroup limits.
        
        En Docker con --cpus=4.0, os.cpu_count() retorna 16 (host),
        pero el contenedor solo puede usar 4 CPUs efectivas.
        
        Returns:
            int: CPUs efectivas (mínimo 1)
        """
        try:
            # cgroup v2 (Docker moderno / Ubuntu 22+)
            cgroup_v2 = "/sys/fs/cgroup/cpu.max"
            if os.path.exists(cgroup_v2):
                with open(cgroup_v2) as f:
                    content = f.read().strip()
                    parts = content.split()
                    if parts[0] != "max":
                        quota = int(parts[0])
                        period = int(parts[1])
                        return max(1, quota // period)
            
            # cgroup v1 (Docker más antiguo)
            quota_path = "/sys/fs/cgroup/cpu/cpu.cfs_quota_us"
            period_path = "/sys/fs/cgroup/cpu/cpu.cfs_period_us"
            if os.path.exists(quota_path) and os.path.exists(period_path):
                with open(quota_path) as f:
                    quota = int(f.read().strip())
                with open(period_path) as f:
                    period = int(f.read().strip())
                if quota > 0:
                    return max(1, quota // period)
        except Exception:
            pass
        
        # Fallback: os.cpu_count() con cap razonable para contenedores
        return min(os.cpu_count() or 4, 4)

    async def add_inicializar_modelo(
        self, str_ruta_modelo: str, dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> None:
        """
        Inicializa el modelo ONNX para deteccion de firmas.

        Args:
            str_ruta_modelo (str): Ruta al archivo del modelo ONNX (.onnx).
            dic_configuracion (Dict[str, Any], opcional): Configuracion adicional del modelo.

        Raises:
            ErrorValidacion: Si la ruta del modelo es invalida.
            ErrorConfiguracionModelo: Si ocurre un error al cargar el modelo.
        """
        if not str_ruta_modelo or not str_ruta_modelo.strip():
            raise ErrorValidacion("La ruta del modelo no puede estar vacía")

        try:
            ruta_modelo = Path(str_ruta_modelo.strip())

            # Validar existencia del archivo
            if not ruta_modelo.exists():
                raise FileNotFoundError(
                    f"Archivo de modelo no encontrado: {str_ruta_modelo}"
                )

            # Validar formato del modelo (solo ONNX)
            if ruta_modelo.suffix.lower() != ".onnx":
                raise ErrorConfiguracionModelo(
                    f"Formato de modelo no soportado: {ruta_modelo.suffix}. "
                    f"Solo se soporta formato ONNX (.onnx)"
                )

            # Cargar modelo ONNX directamente
            self._logger.info(f"Cargando modelo ONNX desde: {str_ruta_modelo}")

            # Obtener configuración de hilos ONNX desde config
            int_intra_threads = 4
            int_inter_threads = 4
            if self.configuracion and hasattr(self.configuracion, 'obj_ia'):
                int_intra_threads = getattr(self.configuracion.obj_ia, 'int_onnx_intra_op_threads', 4)
                int_inter_threads = getattr(self.configuracion.obj_ia, 'int_onnx_inter_op_threads', 4)

            # Ejecutar carga en thread pool para no bloquear event loop
            loop = asyncio.get_event_loop()
            self._modelo = await loop.run_in_executor(
                self._executor, 
                lambda: ONNXInferenceEngine(
                    str_ruta_modelo,
                    int_intra_op_threads=int_intra_threads,
                    int_inter_op_threads=int_inter_threads
                )
            )

            # Configurar información del modelo desde metadata ONNX
            model_info = self._modelo.get_model_info()

            # Obtener version formal desde configuracion (.env YOLO_MODEL_VERSION)
            str_model_version = "v1.0"
            if self.configuracion and hasattr(self.configuracion, 'obj_ia'):
                str_model_version = getattr(self.configuracion.obj_ia, 'str_modelo_version', 'v1.0')

            # Computar SHA-256 checksum del archivo ONNX para trazabilidad ML
            str_model_checksum = self._compute_model_checksum(str_ruta_modelo)

            self.dic_informacion_modelo = {
                "str_nombre": ruta_modelo.name,
                "str_version": str_model_version,
                "str_checksum_sha256": str_model_checksum,
                "str_dispositivo": "cpu",
                "int_num_clases": 1,
                "lst_clases": ["firma"],
                "str_ruta_archivo": str_ruta_modelo,
                "input_name": model_info.get("input_name"),
                "input_shape": model_info.get("input_shape"),
                "output_names": model_info.get("output_names"),
                "providers": model_info.get("providers"),
                "file_size_mb": model_info.get("file_size_bytes", 0) / (1024 * 1024),
            }

            self._bln_esta_inicializado = True

            # Registrar métricas iniciales
            self._logger.debug(
                f"Modelo ONNX cargado exitosamente: {self.dic_informacion_modelo['str_nombre']}, "
                f"Version: {self.dic_informacion_modelo['str_version']}, "
                f"Checksum: {self.dic_informacion_modelo['str_checksum_sha256'][:16]}..., "
                f"Tamaño: {self.dic_informacion_modelo['file_size_mb']:.2f} MB, "
                f"Providers: {self.dic_informacion_modelo['providers']}"
            )
            
            # Registrar metricas Prometheus del modelo
            try:
                set_model_info(
                    model_path=str_ruta_modelo,
                    input_shape=model_info.get('input_shape', ()),
                    providers=model_info.get('providers', []),
                    file_size_mb=self.dic_informacion_modelo['file_size_mb'],
                    model_version=self.dic_informacion_modelo['str_version'],
                    model_checksum=self.dic_informacion_modelo['str_checksum_sha256']
                )
            except Exception as e:
                self._logger.warning(f"No se pudieron registrar metricas Prometheus: {e}")

        except Exception as exc:
            self._logger.error(f"Error inicializando modelo ONNX: {str(exc)}")
            self._bln_esta_inicializado = False
            raise ErrorConfiguracionModelo(
                f"Error al cargar modelo ONNX: {str(exc)}"
            ) from exc

    @staticmethod
    def _compute_model_checksum(str_model_path: str) -> str:
        """
        Computa SHA-256 checksum del archivo del modelo ONNX.

        Permite verificar integridad y trazabilidad del modelo en produccion.
        Lee el archivo en bloques de 64KB para eficiencia con archivos grandes.

        Args:
            str_model_path: Ruta al archivo del modelo.

        Returns:
            str: Hash SHA-256 hexadecimal del archivo, o "error" si falla.
        """
        try:
            obj_sha256 = hashlib.sha256()
            with open(str_model_path, 'rb') as f:
                while True:
                    chunk = f.read(65536)  # 64KB chunks
                    if not chunk:
                        break
                    obj_sha256.update(chunk)
            return obj_sha256.hexdigest()
        except Exception as exc:
            logging.getLogger(__name__).warning(
                f"No se pudo calcular checksum del modelo: {exc}"
            )
            return "error"

    def _validar_parametros_deteccion(
        self, ruta_imagen: Path, flt_umbral_confianza: Optional[float]
    ) -> float:
        """Valida parametros de deteccion y retorna umbral correcto."""
        if not self._bln_esta_inicializado:
            raise ErrorConfiguracionModelo(
                "El modelo debe estar inicializado antes de realizar detecciones"
            )

        if not ruta_imagen.exists():
            raise FileNotFoundError(f"Imagen no encontrada: {ruta_imagen}")

        # Si no se proporciona umbral, usar el de la configuración
        if flt_umbral_confianza is None:
            flt_umbral_confianza = (
                self.configuracion.obj_ia.flt_deteccion_confidence_threshold
                if self.configuracion is not None
                else 0.25
            )

        if not (0.0 <= flt_umbral_confianza <= 1.0):
            raise ValueError("El umbral de confianza debe estar entre 0.0 y 1.0")

        return flt_umbral_confianza

    async def add_detectar_firmas_pil(
        self,
        pil_imagen,  # PIL.Image.Image
        flt_umbral_confianza: float = None,
        dic_configuracion: Optional[Dict[str, Any]] = None,
        bln_is_warmup: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Detecta firmas en una PIL Image usando ONNX Runtime (SIN archivo temporal).
        Protegido con Circuit Breaker contra fallos repetidos.
        
        Args:
            pil_imagen: PIL Image en memoria.
            flt_umbral_confianza (float, opcional): Umbral mínimo de confianza.
            dic_configuracion (Dict[str, Any], opcional): Configuración adicional.
            bln_is_warmup (bool): Si True, omite métricas Prometheus (inferencia dummy).

        Returns:
            List[Dict[str, Any]]: Lista de detecciones.
        """
        # Ejecutar inferencia protegida por circuit breaker
        async with self._circuit_breaker.protect():
            return await self._detectar_firmas_pil_interno(
                pil_imagen,
                flt_umbral_confianza,
                dic_configuracion,
                bln_is_warmup
            )
    
    async def _detectar_firmas_pil_interno(
        self,
        pil_imagen,
        flt_umbral_confianza: float = None,
        dic_configuracion: Optional[Dict[str, Any]] = None,
        bln_is_warmup: bool = False,
    ) -> List[Dict[str, Any]]:
        """Lógica interna de detección de firmas (protegida por circuit breaker)."""
        flt_umbral_confianza = self._resolver_umbral_confianza(flt_umbral_confianza)

        if not (0.0 <= flt_umbral_confianza <= 1.0):
            raise ValueError("El umbral de confianza debe estar entre 0.0 y 1.0")

        try:
            inference_start_time = time.time()
            iou_threshold, max_detections, target_size, timeout_seconds = (
                self._resolver_config_inferencia(dic_configuracion)
            )

            # Ejecutar inferencia desde PIL (sin archivo temporal)
            detecciones = await self._ejecutar_inferencia_con_timeout(
                pil_imagen, flt_umbral_confianza, iou_threshold,
                max_detections, target_size, timeout_seconds
            )

            # Registrar métricas (omitir para inferencias de warmup/keep-warm)
            inference_duration = time.time() - inference_start_time
            if not bln_is_warmup:
                self._registrar_metricas_inferencia(inference_duration, detecciones)
            
            self._logger.debug(
                f"Inferencia PIL (sin I/O): {inference_duration:.3f}s, "
                f"{len(detecciones)} detecciones"
            )

            self._last_inference_time = time.time()
            return detecciones

        except asyncio.TimeoutError:
            raise
        except Exception as e:
            record_inference_error('inference')
            self._logger.error(f"Error en detección PIL: {str(e)}")
            raise RuntimeError(f"Error en inferencia PIL: {str(e)}") from e

    def _resolver_umbral_confianza(self, flt_umbral: float = None) -> float:
        """Resuelve el umbral de confianza desde el parámetro o la configuración."""
        if flt_umbral is not None:
            return flt_umbral
        if self.configuracion:
            return self.configuracion.obj_ia.flt_deteccion_confidence_threshold
        return 0.25

    def _resolver_config_inferencia(
        self, dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> tuple:
        """Extrae parámetros de inferencia desde la configuración y overrides."""
        config = dic_configuracion or {}
        cfg_ia = self.configuracion.obj_ia if self.configuracion else None

        iou_threshold = config.get(
            "umbral_iou",
            cfg_ia.flt_iou_threshold if cfg_ia else 0.7
        )
        max_detections = config.get(
            "max_detecciones",
            cfg_ia.int_max_detections if cfg_ia else 300
        )
        target_size = config.get(
            "image_size",
            cfg_ia.int_image_size if cfg_ia else 640
        )
        timeout_seconds = (
            cfg_ia.int_request_timeout_seconds
            if cfg_ia and hasattr(cfg_ia, 'int_request_timeout_seconds')
            else 90
        )
        return iou_threshold, max_detections, target_size, timeout_seconds

    async def _ejecutar_inferencia_con_timeout(
        self, pil_imagen, flt_umbral: float, iou_threshold: float,
        max_detections: int, target_size: int, timeout_seconds: int
    ) -> List[Dict[str, Any]]:
        """Ejecuta inferencia ONNX con timeout."""
        loop = asyncio.get_event_loop()
        try:
            return await asyncio.wait_for(
                loop.run_in_executor(
                    self._executor,
                    self._modelo.predict_from_pil,
                    pil_imagen,
                    flt_umbral,
                    iou_threshold,
                    max_detections,
                    target_size,
                ),
                timeout=timeout_seconds
            )
        except asyncio.TimeoutError:
            record_inference_timeout()
            raise ErrorProcesamiento(
                f"Timeout de inferencia ({timeout_seconds}s) excedido"
            ) from None

    def _registrar_metricas_inferencia(
        self, inference_duration: float, detecciones: List[Dict[str, Any]]
    ) -> None:
        """Registra métricas Prometheus para una inferencia exitosa."""
        record_inference_success(inference_duration, len(detecciones))
        
        if detecciones:
            detections_with_conf = [(d, d.get('confidence', 0.0)) for d in detecciones]
            record_detections_by_confidence(detections_with_conf)
        
        if self._keep_warm_service:
            self._keep_warm_service.notify_real_inference()

    async def add_detectar_firmas_imagen(
        self,
        ruta_imagen: Path,
        flt_umbral_confianza: float = None,
        dic_configuracion: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Detecta firmas en una imagen usando ONNX Runtime.

        Args:
            ruta_imagen (Path): Ruta a la imagen a analizar.
            flt_umbral_confianza (float, opcional): Umbral minimo de confianza.
            dic_configuracion (Dict[str, Any], opcional): Configuracion adicional.

        Returns:
            List[Dict[str, Any]]: Lista de detecciones.
        """
        # Validar parámetros
        flt_umbral_confianza = self._validar_parametros_deteccion(
            ruta_imagen, flt_umbral_confianza
        )

        try:
            # Ejecutar inferencia con ONNX Runtime
            inference_start_time = time.time()

            # Preparar configuración de inferencia
            config = dic_configuracion or {}
            default_iou = self.configuracion.obj_ia.flt_iou_threshold if self.configuracion else 0.7
            iou_threshold = config.get("umbral_iou", default_iou)
            default_max_det = self.configuracion.obj_ia.int_max_detections if self.configuracion else 300
            max_detections = config.get("max_detecciones", default_max_det)
            
            target_size = config.get(
                "image_size",
                (
                    self.configuracion.obj_ia.int_image_size
                    if self.configuracion
                    else 640  # Default 640 para mejor performance (768 genera 44% mas predicciones)
                ),
            )
            
            # Obtener timeout desde configuracion
            timeout_seconds = (
                self.configuracion.obj_ia.int_request_timeout_seconds
                if self.configuracion and hasattr(self.configuracion.obj_ia, 'int_request_timeout_seconds')
                else 90
            )

            # Ejecutar inferencia en thread pool CON TIMEOUT
            loop = asyncio.get_event_loop()
            try:
                detecciones = await asyncio.wait_for(
                    loop.run_in_executor(
                        self._executor,
                        self._modelo.predict,
                        str(ruta_imagen),
                        flt_umbral_confianza,
                        iou_threshold,
                        max_detections,
                        target_size,
                    ),
                    timeout=timeout_seconds
                )
            except asyncio.TimeoutError:
                # Registrar timeout en metricas
                record_inference_timeout()
                raise ErrorProcesamiento(
                    f"Timeout de inferencia ({timeout_seconds}s) excedido para imagen: {ruta_imagen.name}"
                ) from None

            # Registrar métricas de inferencia exitosa
            inference_duration = time.time() - inference_start_time
            record_inference_success(inference_duration, len(detecciones))
            
            # Registrar detecciones por confianza
            if detecciones:
                detections_with_conf = [(d, d.get('confidence', 0.0)) for d in detecciones]
                record_detections_by_confidence(detections_with_conf)
            
            self._logger.debug(
                f"Inferencia ONNX completada en {inference_duration:.3f}s, "
                f"{len(detecciones)} detecciones encontradas"
            )

            # Actualizar estado local
            self._last_inference_time = time.time()

            return detecciones

        except asyncio.TimeoutError:
            # Ya manejado arriba, re-raise
            raise
        except Exception as e:
            # Registrar error en metricas
            record_inference_error('inference')
            self._logger.error(f"Error en detección de firmas ONNX: {str(e)}")
            raise RuntimeError(f"Error en inferencia ONNX: {str(e)}") from e

    async def add_detectar_firmas_documento(
        self,
        obj_documento: DocumentoIA,
        dic_configuracion: Optional[Dict[str, Any]] = None,
    ) -> List[DeteccionFirma]:
        """
        Detecta firmas en un documento.

        Args:
            obj_documento (DocumentoIA): Documento a analizar.
            dic_configuracion (Dict[str, Any], opcional): Configuracion adicional.

        Returns:
            List[DeteccionFirma]: Lista de detecciones en el documento.
        """
        if not obj_documento or not obj_documento.str_ruta_archivo:
            raise ErrorValidacion("El documento debe tener una ruta de archivo válida")

        ruta_imagen = Path(obj_documento.str_ruta_archivo)

        # Ejecutar detección en la imagen
        lst_detecciones_raw = await self.add_detectar_firmas_imagen(
            ruta_imagen, dic_configuracion=dic_configuracion
        )

        # Convertir a objetos DeteccionFirma
        lst_detecciones = []
        for idx, det in enumerate(lst_detecciones_raw):
            deteccion = DeteccionFirma(
                int_id=idx + 1,
                str_clase="firma",
                flt_confianza=det["confidence"],
                int_x=int(det["x1"]),
                int_y=int(det["y1"]),
                int_ancho=int(det["x2"] - det["x1"]),
                int_alto=int(det["y2"] - det["y1"]),
            )
            lst_detecciones.append(deteccion)

        return lst_detecciones

    def get_informacion_modelo(self) -> Dict[str, Any]:
        """Retorna informacion del modelo cargado."""
        return self.dic_informacion_modelo.copy()

    def get_esta_inicializado(self) -> bool:
        """Verifica si el modelo esta inicializado."""
        return self._bln_esta_inicializado

    async def add_liberar_recursos(self) -> None:
        """Libera recursos del modelo y ThreadPoolExecutor."""
        if self._modelo:
            self._modelo.unload()
            self._modelo = None
        if hasattr(self, '_executor') and self._executor:
            self._executor.shutdown(wait=False)
            self._executor = None
        self._bln_esta_inicializado = False
        self._logger.info("Recursos del modelo liberados")

    # Métodos abstractos adicionales de IDetectorFirmas

    async def add_procesar_lote_imagenes_pil(
        self,
        lst_imagenes_pil: List,  # List[PIL.Image.Image]
        flt_umbral_confianza: float = None,
        dic_configuracion: Optional[Dict[str, Any]] = None,
    ) -> List[List[Dict[str, Any]]]:
        """
        Procesa un lote de PIL Images en paralelo (SIN archivos temporales).
        
        OPTIMIZACIÓN: Elimina I/O de disco completamente.

        Args:
            lst_imagenes_pil: Lista de PIL Images en memoria
            flt_umbral_confianza: Umbral de confianza
            dic_configuracion: Configuración adicional

        Returns:
            Lista de listas de detecciones (una por imagen)
        """
        tasks = [
            self.add_detectar_firmas_pil(
                pil_imagen, flt_umbral_confianza, dic_configuracion
            )
            for pil_imagen in lst_imagenes_pil
        ]
        return await asyncio.gather(*tasks)

    async def add_procesar_lote_imagenes(
        self,
        lst_rutas_imagenes: List[Path],
        flt_umbral_confianza: float = None,
        dic_configuracion: Optional[Dict[str, Any]] = None,
    ) -> List[List[Dict[str, Any]]]:
        """
        Procesa un lote de imagenes en paralelo (LEGACY - usa archivos).

        Args:
            lst_rutas_imagenes: Lista de rutas de imagenes
            flt_umbral_confianza: Umbral de confianza
            dic_configuracion: Configuracion adicional

        Returns:
            Lista de listas de detecciones (una por imagen)
        """
        tasks = [
            self.add_detectar_firmas_imagen(
                ruta, flt_umbral_confianza, dic_configuracion
            )
            for ruta in lst_rutas_imagenes
        ]
        return await asyncio.gather(*tasks)

    async def add_validar_imagen(self, ruta_imagen: Path) -> bool:
        """
        Valida que una imagen sea procesable.

        Args:
            ruta_imagen: Ruta de la imagen

        Returns:
            True si la imagen es valida
        """
        try:
            if not ruta_imagen.exists():
                return False

            # Verificar que sea un archivo de imagen válido
            from PIL import Image

            with Image.open(ruta_imagen) as img:
                img.verify()
            return True
        except Exception:
            return False

    def get_clases_soportadas(self) -> List[str]:
        """
        Retorna las clases que el modelo puede detectar.

        Returns:
            Lista de nombres de clases
        """
        return self.dic_informacion_modelo.get("lst_clases", ["firma"])

    def get_metricas_rendimiento(self) -> Dict[str, Any]:
        """
        Retorna metricas de rendimiento del detector.

        Returns:
            Diccionario con metricas
        """
        return {
            "modelo_inicializado": self._bln_esta_inicializado,
            "ultima_inferencia": self._last_inference_time,
            "workers": self._int_max_workers,
            "dispositivo": self.dic_informacion_modelo.get("str_dispositivo", "cpu"),
            "providers": self.dic_informacion_modelo.get("providers", []),
        }
