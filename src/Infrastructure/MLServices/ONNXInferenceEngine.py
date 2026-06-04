"""
Motor de inferencia ONNX para modelos YOLO usando ONNX Runtime directamente.
"""

from __future__ import annotations
from typing import List, Dict, Any, Tuple, Optional
from pathlib import Path
import logging
import time

import numpy as np
import cv2
import onnxruntime as ort
from PIL import Image

logger = logging.getLogger(__name__)


class ONNXInferenceEngine:
    """
    Motor de inferencia ONNX usando onnxruntime directamente (sin PyTorch).

    Responsabilidades:
    - Carga y gestion de modelos YOLO ONNX via onnxruntime
    - Preprocesamiento de imagenes (letterbox resize)
    - Ejecucion de inferencia
    - Postprocesamiento con NMS (Non-Maximum Suppression)
    - Conversion de resultados a formato compatible con DetectorFirmasML
    """

    def __init__(
        self, 
        model_path: str, 
        providers: Optional[List[str]] = None,
        int_intra_op_threads: int = 4,
        int_inter_op_threads: int = 4
    ):
        """
        Inicializa el motor de inferencia ONNX.

        Args:
            model_path (str): Ruta al archivo del modelo ONNX.
            providers (List[str], opcional): Lista de execution providers.
            int_intra_op_threads (int): Hilos intra-op para ONNX Runtime (default: 4).
            int_inter_op_threads (int): Hilos inter-op para ONNX Runtime (default: 4).

        Raises:
            FileNotFoundError: Si el archivo del modelo no existe.
            RuntimeError: Si hay error al cargar el modelo ONNX.
        """
        self.model_path = Path(model_path)

        if not self.model_path.exists():
            raise FileNotFoundError(f"Modelo ONNX no encontrado: {model_path}")

        # Configurar providers (CPU por defecto)
        self._providers = providers or ['CPUExecutionProvider']
        self._int_intra_op_threads = int_intra_op_threads
        self._int_inter_op_threads = int_inter_op_threads
        
        # Session y metadata
        self._session: Optional[ort.InferenceSession] = None
        self._input_name: str = ""
        self._input_shape: Tuple[int, ...] = (1, 3, 640, 640)  # Default YOLO
        self._model_metadata: Dict[str, Any] = {}

        # Cargar modelo
        self._load_model()

    def _load_model(self) -> None:
        """
        Carga el modelo ONNX usando onnxruntime.

        Raises:
            RuntimeError: Si hay error al cargar el modelo.
        """
        try:
            start_time = time.time()

            # Configurar opciones de sesion
            sess_options = ort.SessionOptions()
            sess_options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            sess_options.intra_op_num_threads = self._int_intra_op_threads
            sess_options.inter_op_num_threads = self._int_inter_op_threads

            logger.info(f"Cargando modelo YOLO ONNX: {self.model_path}")
            
            self._session = ort.InferenceSession(
                str(self.model_path),
                sess_options=sess_options,
                providers=self._providers
            )

            # Obtener metadata del modelo
            input_info = self._session.get_inputs()[0]
            self._input_name = input_info.name
            self._input_shape = tuple(input_info.shape)
            
            # Obtener tamanio de entrada (asumiendo formato NCHW)
            if len(self._input_shape) == 4:
                self._img_size = self._input_shape[2]  # Height = Width para YOLO
            else:
                self._img_size = 640
            
            # Metadata del modelo
            self._model_metadata = {
                'task': 'detect',
                'num_classes': 1,
                'class_names': {0: 'signature'},
                'input_name': self._input_name,
                'input_shape': self._input_shape,
                'img_size': self._img_size,
                'providers': self._session.get_providers()
            }

            load_time = time.time() - start_time
            logger.info(
                f"Modelo YOLO ONNX cargado en {load_time:.2f}s | "
                f"Input: {self._input_name} {self._input_shape} | "
                f"Providers: {self._session.get_providers()}"
            )

        except Exception as e:
            logger.error(f"Error cargando modelo ONNX: {str(e)}")
            raise RuntimeError(f"No se pudo cargar modelo ONNX: {str(e)}") from e

    def get_model_info(self) -> Dict[str, Any]:
        """
        Obtiene informacion del modelo cargado.

        Returns:
            Dict[str, Any]: Metadata del modelo ONNX.
        """
        return self._model_metadata.copy()

    def is_loaded(self) -> bool:
        """
        Verifica si el modelo esta cargado.

        Returns:
            bool: True si el modelo esta cargado.
        """
        return self._session is not None

    # ============================================================================
    # PREPROCESAMIENTO
    # ============================================================================

    def _preprocess_image(
        self, 
        image: np.ndarray, 
        target_size: int = 640
    ) -> Tuple[np.ndarray, float, Tuple[int, int]]:
        """
        Preprocesa imagen para inferencia YOLO (letterbox + normalizacion).

        Args:
            image: Imagen BGR numpy array
            target_size: Tamanio objetivo (default 640)

        Returns:
            Tuple[np.ndarray, float, Tuple[int, int]]: 
                - Tensor preprocesado (1, 3, H, W)
                - Factor de escala
                - Padding (top, left)
        """
        # Letterbox resize manteniendo aspect ratio
        h, w = image.shape[:2]
        scale = min(target_size / h, target_size / w)
        new_h, new_w = int(h * scale), int(w * scale)
        
        resized = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
        
        # Crear canvas con padding
        canvas = np.full((target_size, target_size, 3), 114, dtype=np.uint8)
        top = (target_size - new_h) // 2
        left = (target_size - new_w) // 2
        canvas[top:top + new_h, left:left + new_w] = resized
        
        # Convertir BGR -> RGB, normalizar 0-1, transponer a CHW
        blob = canvas[:, :, ::-1].astype(np.float32) / 255.0
        blob = blob.transpose(2, 0, 1)  # HWC -> CHW
        blob = np.expand_dims(blob, axis=0)  # Agregar batch dimension
        
        return blob, scale, (top, left)

    def _preprocess_pil(
        self, 
        pil_image: Image.Image, 
        target_size: int = 640
    ) -> Tuple[np.ndarray, float, Tuple[int, int], Tuple[int, int]]:
        """
        Preprocesa imagen PIL para inferencia YOLO.

        Args:
            pil_image: Imagen PIL
            target_size: Tamanio objetivo

        Returns:
            Tuple: (tensor, scale, padding, original_size)
        """
        # Convertir PIL a numpy BGR
        if pil_image.mode != 'RGB':
            pil_image = pil_image.convert('RGB')
        
        img_np = np.array(pil_image)
        img_bgr = cv2.cvtColor(img_np, cv2.COLOR_RGB2BGR)
        
        original_size = (pil_image.size[1], pil_image.size[0])  # (height, width)
        
        blob, scale, padding = self._preprocess_image(img_bgr, target_size)
        
        return blob, scale, padding, original_size

    # ============================================================================
    # POSTPROCESAMIENTO Y NMS
    # ============================================================================

    def _postprocess(
        self,
        outputs: np.ndarray,
        conf_threshold: float,
        iou_threshold: float,
        scale: float,
        padding: Tuple[int, int],
        original_size: Tuple[int, int],
        max_detections: int = 300
    ) -> List[Dict[str, Any]]:
        """Postprocesa salida del modelo YOLO con NMS."""
        predictions = outputs[0]
        logger.debug(f"Output raw shape: {predictions.shape}")
        
        # Normalizar formato: (detections, features)
        predictions = self._normalizar_formato_predicciones(predictions)
        
        # Extraer confianzas
        confidences = self._extraer_confianzas(predictions)
        
        logger.debug(f"Confidences range: min={confidences.min():.6f}, max={confidences.max():.6f}")
        
        # Early exit si confianza máxima muy baja
        if confidences.max() < 0.05:
            logger.debug(f" Early exit: max_confidence={confidences.max():.6f} < 0.05")
            return []
        
        # Filtrar por umbral de confianza
        mask = confidences >= conf_threshold
        filtered_preds = predictions[mask]
        filtered_confs = confidences[mask]
        
        if len(filtered_preds) == 0:
            return []
        
        # Convertir coordenadas y aplicar NMS
        boxes_xyxy, x1, y1, x2, y2 = self._convertir_coordenadas(
            filtered_preds[:, :4], scale, padding, original_size
        )
        
        indices = self._nms(boxes_xyxy, filtered_confs, iou_threshold)
        indices = indices[:max_detections]
        
        return [
            {
                'bbox': [float(x1[idx]), float(y1[idx]), float(x2[idx]), float(y2[idx])],
                'confidence': float(filtered_confs[idx]),
                'class_id': 0,
                'class_name': 'signature'
            }
            for idx in indices
        ]
    
    def _normalizar_formato_predicciones(self, predictions: np.ndarray) -> np.ndarray:
        """Normaliza el formato de predicciones YOLO a (detections, features)."""
        dim0, dim1 = predictions.shape[0], predictions.shape[1]
        
        # Caso 1: dim0 es features (pequeño), dim1 es detecciones (grande)
        if 4 <= dim0 <= 85 and dim1 > dim0:
            logger.debug(f"Transposed (features={dim0}, detections={dim1})")
            return predictions.T
        
        # Caso 2: ya está en formato correcto
        if 4 <= dim1 <= 85 and dim0 > dim1:
            logger.debug(f"Already (detections={dim0}, features={dim1})")
            return predictions
        
        # Caso 3: ambas dimensiones pequeñas (tests)
        if dim0 <= 85 and dim1 <= 85:
            return self._resolver_caso_dims_pequenas(predictions, dim0, dim1)
        
        # Caso 4: fallback — la dimensión menor es features
        if dim0 < dim1:
            logger.debug(f"Fallback transpose: {predictions.shape}")
            return predictions.T
        return predictions
    
    def _resolver_caso_dims_pequenas(self, predictions: np.ndarray, dim0: int, dim1: int) -> np.ndarray:
        """Resuelve formato cuando ambas dimensiones son pequeñas."""
        _YOLO_FEATURE_COUNTS = {5, 6, 85}
        if dim0 in _YOLO_FEATURE_COUNTS and dim1 not in _YOLO_FEATURE_COUNTS:
            return predictions.T
        if dim1 in _YOLO_FEATURE_COUNTS and dim0 not in _YOLO_FEATURE_COUNTS:
            return predictions
        if dim0 < dim1:
            return predictions.T
        return predictions
    
    @staticmethod
    def _extraer_confianzas(predictions: np.ndarray) -> np.ndarray:
        """Extrae vector de confianzas según formato de columnas."""
        num_cols = predictions.shape[1]
        if num_cols == 5:
            return predictions[:, 4]
        if num_cols > 5:
            return predictions[:, 4:].max(axis=1)
        logger.warning(f"Formato inesperado: {predictions.shape}, usando última columna")
        return predictions[:, -1]
    
    def _convertir_coordenadas(self, boxes_cxcywh: np.ndarray, scale: float,
                                padding: Tuple[int, int], original_size: Tuple[int, int]):
        """Convierte center-format a corner-format, ajustando escala y padding."""
        cx, cy, w, h = boxes_cxcywh[:, 0], boxes_cxcywh[:, 1], boxes_cxcywh[:, 2], boxes_cxcywh[:, 3]
        pad_top, pad_left = padding
        orig_h, orig_w = original_size
        
        x1 = np.clip((cx - w / 2 - pad_left) / scale, 0, orig_w)
        y1 = np.clip((cy - h / 2 - pad_top) / scale, 0, orig_h)
        x2 = np.clip((cx + w / 2 - pad_left) / scale, 0, orig_w)
        y2 = np.clip((cy + h / 2 - pad_top) / scale, 0, orig_h)
        
        boxes_xyxy = np.stack([x1, y1, x2, y2], axis=1)
        return boxes_xyxy, x1, y1, x2, y2

    def _nms(
        self, 
        boxes: np.ndarray, 
        scores: np.ndarray, 
        iou_threshold: float
    ) -> List[int]:
        """
        Non-Maximum Suppression implementado en numpy.

        Args:
            boxes: Array de boxes (N, 4) en formato xyxy
            scores: Array de scores (N,)
            iou_threshold: Umbral IoU

        Returns:
            List[int]: Indices de boxes seleccionados
        """
        if len(boxes) == 0:
            return []
        
        x1 = boxes[:, 0]
        y1 = boxes[:, 1]
        x2 = boxes[:, 2]
        y2 = boxes[:, 3]
        
        areas = (x2 - x1) * (y2 - y1)
        order = scores.argsort()[::-1]
        
        keep = []
        while len(order) > 0:
            i = order[0]
            keep.append(i)
            
            if len(order) == 1:
                break
            
            # Calcular IoU con el resto
            xx1 = np.maximum(x1[i], x1[order[1:]])
            yy1 = np.maximum(y1[i], y1[order[1:]])
            xx2 = np.minimum(x2[i], x2[order[1:]])
            yy2 = np.minimum(y2[i], y2[order[1:]])
            
            w = np.maximum(0, xx2 - xx1)
            h = np.maximum(0, yy2 - yy1)
            intersection = w * h
            
            iou = intersection / (areas[i] + areas[order[1:]] - intersection + 1e-6)
            
            # Mantener boxes con IoU menor al umbral
            mask = iou <= iou_threshold
            order = order[1:][mask]
        
        return keep

    # ============================================================================
    # METODOS DE INFERENCIA
    # ============================================================================

    def predict_from_pil(
        self,
        pil_image: Image.Image,
        conf_threshold: float = 0.25,
        iou_threshold: float = 0.45,
        max_detections: int = 300,
        target_size: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """
        Realiza inferencia sobre imagen PIL.

        Args:
            pil_image: Imagen PIL
            conf_threshold: Umbral minimo de confianza
            iou_threshold: Umbral de IoU para NMS
            max_detections: Numero maximo de detecciones
            target_size: Tamanio objetivo (default: 640)

        Returns:
            List[Dict[str, Any]]: Lista de detecciones
        """
        total_start = time.time()
        
        img_size = target_size or self._img_size or 640
        
        logger.debug(
            f"Inferencia ONNX Runtime: {pil_image.size} (W x H), "
            f"conf={conf_threshold}, iou={iou_threshold}, size={img_size}"
        )
        
        # Preprocesar
        blob, scale, padding, original_size = self._preprocess_pil(pil_image, img_size)
        
        # Ejecutar inferencia
        outputs = self._session.run(None, {self._input_name: blob})
        
        # Postprocesar con NMS
        detections = self._postprocess(
            outputs[0],
            conf_threshold,
            iou_threshold,
            scale,
            padding,
            original_size,
            max_detections
        )
        
        total_time = (time.time() - total_start) * 1000
        
        logger.debug(
            f"ONNX Runtime: {len(detections)} detecciones en {total_time:.1f}ms"
        )
        
        for i, det in enumerate(detections):
            bbox = det['bbox']
            logger.debug(
                f"  Deteccion {i+1}: conf={det['confidence']:.3f}, "
                f"bbox=[{bbox[0]:.1f}, {bbox[1]:.1f}, {bbox[2]:.1f}, {bbox[3]:.1f}]"
            )
        
        return detections

    def predict(
        self,
        image_path: str,
        conf_threshold: float = 0.25,
        iou_threshold: float = 0.45,
        max_detections: int = 300,
        target_size: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """
        Realiza inferencia sobre archivo de imagen.

        Args:
            image_path: Ruta al archivo de imagen
            conf_threshold: Umbral minimo de confianza
            iou_threshold: Umbral de IoU para NMS
            max_detections: Numero maximo de detecciones
            target_size: Tamanio objetivo (default: 640)

        Returns:
            List[Dict[str, Any]]: Lista de detecciones
        """
        # Cargar imagen con PIL (cerrar después de uso)
        with Image.open(image_path) as pil_image:
            logger.debug(f"Procesando archivo: {Path(image_path).name}")
            
            return self.predict_from_pil(
                pil_image,
                conf_threshold,
                iou_threshold,
                max_detections,
                target_size
            )

    def unload(self) -> None:
        """Libera recursos del modelo."""
        if self._session is not None:
            del self._session
            self._session = None
            logger.info("Modelo ONNX liberado")

    def __del__(self):
        """Destructor para asegurar liberacion de recursos."""
        self.unload()

    # ============================================================================
    # METODO LEGACY - Para compatibilidad
    # ============================================================================
    
    @staticmethod
    def letterbox_resize(
        image: np.ndarray,
        target_size: int,
        color: Tuple[int, int, int] = (114, 114, 114),
    ) -> Tuple[np.ndarray, float, Tuple[int, int]]:
        """Redimensiona imagen manteniendo aspect ratio con letterbox."""
        h, w = image.shape[:2]
        scale = min(target_size / h, target_size / w)
        new_h, new_w = int(h * scale), int(w * scale)
        resized = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
        canvas = np.full((target_size, target_size, 3), color, dtype=np.uint8)
        top = (target_size - new_h) // 2
        left = (target_size - new_w) // 2
        canvas[top:top + new_h, left:left + new_w] = resized
        return canvas, scale, (top, left)
