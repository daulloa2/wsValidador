"""
Procesador OCR usando Tesseract OCR 5.x para extracción rápida de texto.

Requisitos:
- Tesseract OCR 5.x instalado en el sistema
- pytesseract (wrapper Python)
- Idioma español (spa) instalado

Variables de entorno:
- TESSERACT_CMD: ruta al ejecutable tesseract.exe (opcional)
- OCR_LANGUAGE: idioma OCR (default: spa para español)
"""

import os
import re
import gc
import cv2
import fitz
import time
import string
import logging
import asyncio
import warnings
import threading
import numpy as np
from pathlib import Path
from typing import Optional, Tuple, List, Dict, Any
from PIL import Image
from concurrent.futures import ThreadPoolExecutor  #  Para OCR paralelo

from src.Domain.Ports.ProcesadorOCRPort import IProcesadorOCR

# Pool dedicado para operaciones OCR CPU-bound (run_in_executor).
_OCR_THREAD_POOL = ThreadPoolExecutor(
    max_workers=4, thread_name_prefix="ocr-worker"
)
from src.Infrastructure.Config import ConfiguracionOCR
from src.Infrastructure.Common.TempFileManager import TempFileManager

warnings.filterwarnings("ignore", message=r".*No ccache found.*", category=UserWarning)

try:
    import pytesseract
except ImportError as e:
    logging.error("pytesseract no instalado: pip install pytesseract")
    raise ImportError("pytesseract requerido") from e

PDF_NATIVE_TEXT_THRESHOLD = int(os.getenv("PDF_NATIVE_TEXT_THRESHOLD", "50"))

# Idiomas Tesseract permitidos (whitelist contra inyección de comandos)
_LANGS_PERMITIDOS = frozenset({
    "spa", "eng", "por", "fra", "deu", "ita",
    "spa+eng", "eng+spa",
})

# Patrones de firma electrónica que contaminan el texto nativo de PDFs escaneados.
# Si el texto nativo de una página coincide mayoritariamente con estos patrones,
# también se ejecuta OCR para leer el contenido real del documento.
_PATRONES_FIRMA_ELECTRONICA = [
    "firmado electr",
    "firmado digitalmente",
    "firmaec",
    "firma electr",
    "firma digital",
    "validar únicamente con",
    "validar unicamente con",
    "certificado digital",
    "signed by",
    "digitally signed",
    "security printing",
]


class OCREngine:
    """Singleton para Tesseract OCR (thread-safe con caché de configuración)"""
    _instance = None
    _tesseract_cmd = None
    _config = None
    _lock = None  # Se inicializa en __init__ según OCR_NUM_THREADS
    _logger = logging.getLogger(__name__)
    _cached_config_str = None  # Cache de string de configuración (primario: PSM 6)
    _cached_config_str_psm3 = None  # Config PSM 3 (fallback para layouts complejos)
    
    def __new__(cls, config: Optional[ConfiguracionOCR] = None):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self, config: Optional[ConfiguracionOCR] = None):
        if self._tesseract_cmd is None and config is not None:
            self._config = config
            self._inicializar_tesseract()
            # Pre-construir strings de configuración una sola vez.
            # Benchmark revela que PSM 6 captura igual o más texto que PSM 3 en
            # documentos ecuatorianos típicos (formularios, autorizaciones).
            # Parámetros:
            # --oem 1: LSTM only (más preciso que legacy)
            # preserve_interword_spaces=1: Preserva espacios naturales del documento,
            #   evita que números separados se fusionen (ej: cédulas, RUC)
            # classify_enable_learning=0: Desactiva aprendizaje adaptativo (velocidad)
            #
            # PRIMARIO — PSM 6: "Assume a single uniform block of text"
            # Mejor para documentos escaneados de una sola columna (formularios,
            # autorizaciones). No intenta segmentar por bloques/columnas, lo que
            # evita que Tesseract omita secciones de texto.
            self._cached_config_str = (
                '--psm 6 --oem 1 '
                '-c classify_enable_learning=0 '
                '-c preserve_interword_spaces=1'
            )
            # FALLBACK — PSM 3: Segmentación automática completa
            # Para documentos con layouts complejos (multi-columna, tablas).
            # Se usa como segunda pasada cuando PSM 6 no captura más texto.
            self._cached_config_str_psm3 = (
                '--psm 3 --oem 1 '
                '-c classify_enable_learning=0 '
                '-c preserve_interword_spaces=1'
            )
            # Inicializar control de concurrencia según OCR_NUM_THREADS
            int_concurrency = getattr(config, 'int_ocr_num_threads', 1)
            if int_concurrency > 1:
                self._lock = threading.Semaphore(int_concurrency)
                self._logger.warning(
                    f" [TESSERACT] Concurrencia OCR: Semaphore({int_concurrency}) — "
                    f"permite {int_concurrency} procesos Tesseract simultáneos"
                )
            else:
                self._lock = threading.Lock()
                self._logger.info(" [TESSERACT] Concurrencia OCR: Lock (serializado)")
    
    def _inicializar_tesseract(self):
        """Inicializa y configura Tesseract OCR (multiplataforma Windows/Linux)"""
        try:
            self._logger.info("Inicializando Tesseract OCR...")
            
            # Configurar TESSDATA_PREFIX: env var → auto-detect proyecto
            tessdata_prefix = os.getenv("TESSDATA_PREFIX")
            if tessdata_prefix and os.path.exists(tessdata_prefix):
                os.environ["TESSDATA_PREFIX"] = tessdata_prefix
                self._logger.info(f" [TESSERACT] TESSDATA_PREFIX={tessdata_prefix}")
            else:
                # Fallback: resolver models/tessdata relativo al proyecto
                # Esto permite ejecutar en Windows local sin modificar .env (que apunta a /app/models/tessdata Docker)
                _project_root = Path(__file__).resolve().parent.parent.parent.parent
                _tessdata_auto = _project_root / "models" / "tessdata"
                if _tessdata_auto.is_dir():
                    os.environ["TESSDATA_PREFIX"] = str(_tessdata_auto)
                    self._logger.warning(
                        f" [TESSERACT] TESSDATA_PREFIX auto-detectado (local): {_tessdata_auto}"
                    )
                else:
                    self._logger.error(
                        f" [TESSERACT] TESSDATA_PREFIX no válido: '{tessdata_prefix}' "
                        f"y no se encontró fallback en {_tessdata_auto}"
                    )
            
            # Rutas multiplataforma (Windows/Linux)
            import platform
            is_windows = platform.system() == "Windows"
            
            if is_windows:
                rutas_posibles = [
                    os.getenv("TESSERACT_CMD"),
                    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                    r"C:\Tesseract-OCR\tesseract.exe",
                    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
                    r"C:\Program Files\PDF24\tesseract\tesseract.exe",
                ]
            else:
                # Linux/Docker: ubicaciones estándar
                rutas_posibles = [
                    os.getenv("TESSERACT_CMD"),
                    "/usr/bin/tesseract",
                    "/usr/local/bin/tesseract",
                    "/opt/tesseract/bin/tesseract",
                ]
            
            for ruta in rutas_posibles:
                if ruta and os.path.exists(ruta):
                    pytesseract.pytesseract.tesseract_cmd = ruta
                    self._tesseract_cmd = ruta
                    self._logger.info(f" [TESSERACT] Ejecutable encontrado: {ruta}")
                    break
            
            # Verificar instalación
            try:
                version = pytesseract.get_tesseract_version()
                self._logger.warning(f" [TESSERACT] Versión {version} - Listo para OCR en español")
            except Exception as e:
                self._logger.error(f" [TESSERACT] No se pudo verificar versión: {e}")
                self._logger.error("Windows: https://github.com/UB-Mannheim/tesseract/wiki")
                self._logger.error("Linux: apt-get install tesseract-ocr tesseract-ocr-spa")
                raise
                
        except Exception as exc:
            self._logger.error(f"Error inicializando Tesseract: {exc}", exc_info=True)
            raise
    
    @property
    def lock(self):
        return self._lock
    
    def ocr_image(self, arr_imagen: np.ndarray, lang: str = 'spa') -> str:
        """Ejecuta OCR con Tesseract sobre una imagen numpy"""
        if lang not in _LANGS_PERMITIDOS:
            self._logger.warning(f"Idioma OCR no permitido: {lang!r}, usando 'spa'")
            lang = 'spa'
        try:
            # Preprocesar: convertir a escala de grises para mayor velocidad
            if len(arr_imagen.shape) == 3:
                arr_imagen = cv2.cvtColor(arr_imagen, cv2.COLOR_RGB2GRAY)
            
            if arr_imagen.dtype != np.uint8:
                arr_imagen = arr_imagen.astype(np.uint8)
            
            img_pil = Image.fromarray(arr_imagen)
            
            # Usar configuración cacheada (evita recrear string en cada llamada)
            texto = pytesseract.image_to_string(img_pil, lang=lang, config=self._cached_config_str)
            return texto.strip()
            
        except Exception as e:
            self._logger.error(f"Error en OCR Tesseract: {e}")
            return ""
    
    @staticmethod
    def _cerrar_linea_actual(
        lst_palabras: list, lst_lineas: list, bln_separador_parrafo: bool
    ) -> list:
        """Cierra la línea actual y opcionalmente agrega separador de párrafo."""
        if lst_palabras:
            lst_lineas.append(' '.join(lst_palabras))
        if bln_separador_parrafo:
            lst_lineas.append('')  # Línea vacía = separador visual de párrafo
        return []  # Retorna lista vacía para reemplazar lst_palabras
    
    @staticmethod
    def _reconstruir_texto_con_lineas(data: dict) -> Tuple[str, List[Dict]]:
        """Reconstruye texto con saltos de línea y extrae detecciones desde image_to_data.
        
        Usa block_num/par_num/line_num para insertar \\n entre líneas y \\n\\n 
        entre párrafos/bloques. Preserva la geometría del documento para que
        el corte por región superior (top 35% líneas) funcione correctamente.
        
        Filtro: conf < 0 descarta marcadores estructurales (-1), mantiene conf=0.
        """
        texts = data['text']
        confs = data['conf']
        lefts, tops = data['left'], data['top']
        widths, heights = data['width'], data['height']
        block_nums, par_nums, line_nums = data['block_num'], data['par_num'], data['line_num']
        
        detecciones = []
        lst_palabras = []
        lst_lineas = []
        prev = (-1, -1, -1)  # (block, par, line)
        
        for i in range(len(texts)):
            texto = texts[i].strip()
            conf = int(confs[i])
            
            # Saltar marcadores estructurales (-1) y entradas vacías
            if not texto or conf < 0:
                continue
            
            cur = (block_nums[i], par_nums[i], line_nums[i])
            
            # Cerrar línea anterior si cambió la posición en el documento
            if prev[2] >= 0 and cur != prev:
                bln_parrafo = (cur[0] != prev[0] or cur[1] != prev[1])
                lst_palabras = OCREngine._cerrar_linea_actual(lst_palabras, lst_lineas, bln_parrafo)
            
            lst_palabras.append(texto)
            prev = cur
            
            x, y, w, h = lefts[i], tops[i], widths[i], heights[i]
            detecciones.append({
                "str_texto": texto,
                "flt_confianza": conf / 100.0,
                "lst_bbox": [[x, y], [x+w, y], [x+w, y+h], [x, y+h]]
            })
        
        # Cerrar última línea pendiente
        if lst_palabras:
            lst_lineas.append(' '.join(lst_palabras))
        
        return '\n'.join(lst_lineas), detecciones
    
    def ocr_image_with_data(self, arr_imagen: np.ndarray, lang: str = 'spa',
                             config_override: Optional[str] = None) -> Tuple[str, List[Dict]]:
        """Ejecuta OCR con Tesseract retornando texto con estructura de líneas y datos de detecciones.
        """
        if lang not in _LANGS_PERMITIDOS:
            self._logger.warning(f"Idioma OCR no permitido: {lang!r}, usando 'spa'")
            lang = 'spa'
        try:
            # Preprocesar: escala de grises para velocidad
            if len(arr_imagen.shape) == 3:
                arr_imagen = cv2.cvtColor(arr_imagen, cv2.COLOR_RGB2GRAY)
            
            if arr_imagen.dtype != np.uint8:
                arr_imagen = arr_imagen.astype(np.uint8)
            
            img_pil = Image.fromarray(arr_imagen)
            
            config_str = config_override if config_override is not None else self._cached_config_str
            data = pytesseract.image_to_data(
                img_pil, lang=lang, config=config_str, 
                output_type=pytesseract.Output.DICT
            )
            
            return self._reconstruir_texto_con_lineas(data)
            
        except Exception as e:
            self._logger.error(f"Error en OCR Tesseract with data: {e}")
            return "", []


class TextProcessor:
    """Procesamiento y limpieza de texto OCR."""
    
    @staticmethod
    def clean_text(str_texto: str) -> str:
        """Limpia texto OCR preservando estructura de líneas."""
        if not str_texto:
            return ""
        # Colapsar espacios horizontales (tabs, espacios múltiples) sin tocar \n
        str_texto = re.sub(r'[^\S\n]+', ' ', str_texto)
        # Colapsar 3+ saltos de línea consecutivos a máximo 2 (separador de párrafo)
        str_texto = re.sub(r'\n{3,}', '\n\n', str_texto)
        # Limpiar espacios al inicio/final de cada línea
        str_texto = '\n'.join(line.strip() for line in str_texto.split('\n'))
        return str_texto.strip()


# Keywords esperadas en documentos ecuatorianos (para heurística de calidad de texto nativo)
# Cubren: financiero, legal, identidad, formularios, cooperativas, notariales
_NATIVE_TEXT_KEYWORDS = [
    # Identidad / datos personales
    "cedul", "ruc", "identific", "nro", "numero", "nombre",
    # Financiero / cooperativas
    "cooperativa", "credito", "ahorro", "socio", "cuenta", "monto",
    "transferencia", "deposito", "retiro", "saldo", "pagar",
    # Legal / formularios
    "autoriz", "firma", "datos", "yo ", "declaro", "solicitud",
    "certifico", "constancia", "notari", "escritura",
    # Institucional
    "superintendencia", "registro", "resolucion", "articulo",
    "fecha", "lugar", "ciudad", "provincia",
]

# Rango Unicode Latin extendido (cubre español, portugués, francés, etc.)
_LATIN_RANGES = set(range(0x0000, 0x024F + 1)) | set(range(0x1E00, 0x1EFF + 1))


def _calcular_entropia_texto(str_texto: str) -> float:
    """Calcula entropía de Shannon del texto (bits por carácter).
    
    Texto normal en español: ~4.0-4.5 bits/char.
    Texto corrupto/gibberish: <2.0 o >5.5 bits/char.
    """
    import math
    if not str_texto or len(str_texto) < 10:
        return 0.0
    freq = {}
    for c in str_texto:
        freq[c] = freq.get(c, 0) + 1
    length = len(str_texto)
    return -sum((count / length) * math.log2(count / length) for count in freq.values())


class PDFProcessor:
    """Manejo de operaciones con PDFs"""
    
    @staticmethod
    def native_text_is_usable(
        text: str,
        min_len: int,
        lst_keywords: Optional[List[str]] = None,
        bln_require_keywords: bool = True
    ) -> Tuple[bool, Dict[str, Any]]:
        """Heurística reforzada para evaluar calidad de texto nativo de PDF.
        
        Determina si el texto extraido por PyMuPDF es usable directamente
        o si se debe forzar OCR con Tesseract. Detecta:
        - Texto basura por ToUnicode/encoding/fuentes embebidas corruptas
        - Caracteres de reemplazo Unicode (□, \ufffd)
        - Bloques de caracteres no-Latin (CJK, árabe, etc. inyectados por corrupción)
        - Patrones repetitivos (texto corrupto a menudo repite secuencias)
        - Entropía anómala (muy baja=repeticiones, muy alta=gibberish)
        - Promedio de longitud de palabra fuera de rango español
        
        Args:
            text: Texto nativo extraido de la página PDF.
            min_len: Longitud mínima requerida (PDF_NATIVE_TEXT_THRESHOLD).
            lst_keywords: Keywords a buscar (None usa lista por defecto).
            bln_require_keywords: Si True, 0 keyword hits marca NO usable.
            
        Returns:
            Tupla (bln_usable, dic_metrics) con la decisión y métricas de diagnóstico.
        """
        if lst_keywords is None:
            lst_keywords = _NATIVE_TEXT_KEYWORDS
        
        # Limpiar SOLO espacios múltiples (NO destructivo)
        text_stripped = re.sub(r'\s+', ' ', text).strip()
        int_length = len(text_stripped)
        
        # Contadores de caracteres en una sola pasada O(n)
        dic_chars = PDFProcessor._contar_caracteres_texto(text_stripped)
        
        int_chars_no_space = dic_chars["int_chars_no_space"]
        flt_ratio_alpha = dic_chars["int_alpha"] / int_chars_no_space if int_chars_no_space > 0 else 0.0
        flt_ratio_printable = dic_chars["int_printable"] / int_length if int_length > 0 else 0.0
        flt_ratio_non_latin = dic_chars["int_non_latin_high"] / int_chars_no_space if int_chars_no_space > 0 else 0.0
        
        # word_count: palabras alfabéticas (al menos 2 letras, incluyendo acentos)
        lst_words = re.findall(r'[a-zA-ZáéíóúñÁÉÍÓÚÑüÜàèìòùÀÈÌÒÙ]{2,}', text_stripped)
        int_word_count = len(lst_words)
        
        # avg_word_len (español normal: 4-8 chars promedio)
        flt_avg_word_len = (
            sum(len(w) for w in lst_words) / int_word_count 
            if int_word_count > 0 else 0.0
        )
        
        # keyword_hits
        text_lower = text_stripped.lower()
        int_keyword_hits = sum(1 for kw in lst_keywords if kw in text_lower)
        
        # Entropía de Shannon (texto normal español: ~3.8-4.5 bits/char)
        flt_entropy = _calcular_entropia_texto(text_stripped)
        
        # Detección de patrones repetitivos
        bln_repetitive = PDFProcessor._detectar_patrones_repetitivos(text_stripped, int_length)
        
        dic_metrics = {
            "int_length": int_length,
            "flt_ratio_alpha": round(flt_ratio_alpha, 3),
            "flt_ratio_printable": round(flt_ratio_printable, 3),
            "int_bad_chars": dic_chars["int_bad_chars"],
            "int_non_latin_high": dic_chars["int_non_latin_high"],
            "flt_ratio_non_latin": round(flt_ratio_non_latin, 3),
            "int_word_count": int_word_count,
            "flt_avg_word_len": round(flt_avg_word_len, 2),
            "int_keyword_hits": int_keyword_hits,
            "flt_entropy": round(flt_entropy, 2),
            "bln_repetitive": bln_repetitive,
        }
        
        # Evaluar reglas de calidad
        bln_usable, str_reason = PDFProcessor._evaluar_reglas_calidad(
            dic_metrics, min_len, bln_require_keywords
        )
        dic_metrics["str_reason"] = str_reason
        return bln_usable, dic_metrics
    
    @staticmethod
    def _contar_caracteres_texto(text_stripped: str) -> Dict[str, int]:
        """Conteo de caracteres en una sola pasada O(n).
        
        Clasifica cada carácter y retorna contadores para diagnóstico de calidad.
        """
        int_alpha = 0
        int_chars_no_space = 0
        int_bad_chars = 0
        int_non_latin_high = 0
        int_printable = 0
        
        for c in text_stripped:
            code = ord(c)
            if c.isspace():
                int_printable += 1
                continue
            int_chars_no_space += 1
            # Clasificar carácter con expresiones booleanas (evita nesting de ifs)
            bln_alpha = c.isalpha()
            bln_non_latin = bln_alpha and code > 127 and code not in _LATIN_RANGES
            bln_printable = c in string.printable or code > 127
            bln_bad = c in ('\ufffd', '□', '\xa0') or (code < 32 and c not in ('\n', '\t', '\r'))
            
            if bln_alpha:
                int_alpha += 1
            if bln_non_latin:
                int_non_latin_high += 1
            if bln_printable:
                int_printable += 1
            if bln_bad:
                int_bad_chars += 1
        
        return {
            "int_alpha": int_alpha,
            "int_chars_no_space": int_chars_no_space,
            "int_bad_chars": int_bad_chars,
            "int_non_latin_high": int_non_latin_high,
            "int_printable": int_printable,
        }
    
    @staticmethod
    def _detectar_patrones_repetitivos(text_stripped: str, int_length: int) -> bool:
        """Detecta patrones repetitivos típicos de PDFs con encoding corrupto.
        
        Verifica si hay secuencias de 4+ chars que se repiten >5 veces
        en los primeros 500 caracteres.
        """
        if int_length < 100:
            return False
        str_sample = text_stripped[:500]
        for i in range(0, min(len(str_sample) - 4, 100), 2):
            str_pattern = str_sample[i:i+4]
            if not str_pattern.isspace() and str_sample.count(str_pattern) > 5:
                return True
        return False
    
    @staticmethod
    def _evaluar_reglas_calidad(
        dic_metrics: Dict[str, Any],
        min_len: int,
        bln_require_keywords: bool
    ) -> Tuple[bool, str]:
        """Evalúa reglas de calidad sobre las métricas de texto nativo.
        
        Reglas ordenadas de más barata a más costosa en evaluación.
        
        Returns:
            Tupla (bln_usable, str_reason) con decisión y motivo.
        """
        int_length = dic_metrics["int_length"]
        int_bad_chars = dic_metrics["int_bad_chars"]
        flt_ratio_alpha = dic_metrics["flt_ratio_alpha"]
        flt_ratio_non_latin = dic_metrics["flt_ratio_non_latin"]
        int_word_count = dic_metrics["int_word_count"]
        flt_entropy = dic_metrics["flt_entropy"]
        bln_repetitive = dic_metrics["bln_repetitive"]
        flt_avg_word_len = dic_metrics["flt_avg_word_len"]
        int_keyword_hits = dic_metrics["int_keyword_hits"]
        
        if int_length < min_len:
            return False, f"length({int_length})<min({min_len})"
        
        if int_bad_chars > 0:
            return False, f"bad_chars({int_bad_chars})>0"
        
        if flt_ratio_alpha < 0.50:
            return False, f"ratio_alpha({flt_ratio_alpha:.3f})<0.50"
        
        if flt_ratio_non_latin > 0.05:
            return False, f"non_latin_ratio({flt_ratio_non_latin:.3f})>0.05"
        
        if int_word_count < 5:
            return False, f"word_count({int_word_count})<5"
        
        if int_length >= 50 and (flt_entropy < 2.0 or flt_entropy > 5.8):
            return False, f"entropy_anomaly({flt_entropy:.2f}) outside [2.0, 5.8]"
        
        if bln_repetitive:
            return False, "repetitive_pattern_detected"
        
        if int_word_count >= 5 and (flt_avg_word_len < 2.5 or flt_avg_word_len > 15.0):
            return False, f"avg_word_len({flt_avg_word_len:.1f}) outside [2.5, 15.0]"
        
        if bln_require_keywords and int_keyword_hits == 0:
            return False, "keyword_hits=0"
        
        return True, "OK"
    
    @staticmethod
    def es_texto_solo_firma_electronica(str_texto: str) -> bool:
        """Detecta si el texto nativo de una página es solo overlay de firma electrónica.
        
        Los PDFs firmados electrónicamente agregan una capa de anotación con texto
        como 'Firmado electrónicamente por: ...' que PyMuPDF extrae como texto nativo.
        Si el documento subyacente es escaneado, ese overlay es el ÚNICO texto nativo,
        lo que engaña al sistema para saltar OCR. Esta función detecta ese caso.
        
        Umbral ampliado a 800 chars (algunas firmas con certificado incluyen más datos).
        
        Returns:
            True si el texto parece ser solo firma electrónica (se debe forzar OCR).
        """
        if not str_texto or len(str_texto) > 800:
            return False
        str_lower = str_texto.lower()
        return any(patron in str_lower for patron in _PATRONES_FIRMA_ELECTRONICA)
    
    @staticmethod
    def page_to_image(obj_pagina: fitz.Page, int_dpi: int, int_max_dim: int = 0) -> np.ndarray:
        """Rasteriza página PDF a imagen en escala de grises para OCR.
        
        Rasteriza directamente como grayscale (1 canal) para:
        - 3x menos memoria vs RGB (1 canal vs 3)
        - Evitar conversiones RGB→GRAY posteriores (Tesseract trabaja en gris)
        - Rasterización más rápida en PyMuPDF
        
        Si int_max_dim > 0, reduce el DPI automáticamente para que la imagen
        rasterizada no exceda max_dim en ninguna dimensión. Esto evita el
        desperdicio de rasterizar a alta resolución y luego hacer resize.
        """
        obj_pixmap = None
        try:
            # --- Smart DPI: no rasterizar más de lo necesario ---
            if int_max_dim > 0:
                obj_rect = obj_pagina.rect
                flt_max_page_dim = max(obj_rect.width, obj_rect.height)  # puntos (1pt = 1/72")
                if flt_max_page_dim > 0:
                    int_dpi_para_max_dim = int(int_max_dim / flt_max_page_dim * 72)
                    int_dpi = min(int_dpi, int_dpi_para_max_dim)
            
            flt_zoom = int_dpi / 72.0
            obj_matriz = fitz.Matrix(flt_zoom, flt_zoom)
            # Rasterizar directamente en escala de grises — Tesseract trabaja en 1 canal
            # annots=False excluye anotaciones PDF (firma electrónica overlay)
            # para que Tesseract NO lea texto de firma como contenido del documento.
            obj_pixmap = obj_pagina.get_pixmap(
                matrix=obj_matriz, alpha=False, colorspace=fitz.csGRAY, annots=False
            )
            
            arr_imagen = np.frombuffer(obj_pixmap.samples, dtype=np.uint8).reshape(
                obj_pixmap.height, obj_pixmap.width
            )
            
            return np.ascontiguousarray(arr_imagen)
        except Exception as exc:
            logging.error(f"Error convirtiendo página: {exc}")
            raise
        finally:
            if obj_pixmap:
                obj_pixmap = None


class ImageProcessor:
    """Procesamiento y mejora de imágenes para OCR"""
    
    @staticmethod
    def preprocess_adaptive(arr_imagen: np.ndarray, force_preprocessing: bool = False) -> np.ndarray:
        """Preprocesamiento adaptativo optimizado para documentos con texto mixto (impreso + manuscrito).
        
        Tesseract 5.x maneja bien texto impreso limpio, pero texto manuscrito
        (nombres, cédulas escritas a mano en formularios) se beneficia de:
        - CLAHE: Mejora contraste local de tinta manuscrita vs fondo
        - Sharpening sutil: Refuerza bordes de trazos manuscritos delgados
        - Binarización adaptativa: Solo para contraste críticamente bajo
        
        Se aplica siempre que OCR_PREPROCESS_IMAGES=true (config), con evaluación
        de calidad para decidir la intensidad del procesamiento.
        """
        int_altura, int_ancho = arr_imagen.shape[:2]
        # Límite de píxeles: el preprocesamiento (CLAHE+sharpening) está diseñado para
        # recortes o imágenes pequeñas. En páginas completas A4@300DPI (8.7MP), CLAHE
        # degrada documentos con brillo alto (lavados) causando peor OCR.
        # El retry PSM 6 en extract_text_from_image maneja los problemas de segmentación
        # en páginas completas sin necesidad de preprocesar.
        if int_altura * int_ancho > 3_000_000:
            if not force_preprocessing:
                return arr_imagen
            logging.warning(f"[PREPROC] Imagen grande ({int_ancho}x{int_altura}), preprocesamiento forzado")
        
        if len(arr_imagen.shape) == 3:
            arr_gris = cv2.cvtColor(arr_imagen, cv2.COLOR_RGB2GRAY)
        else:
            arr_gris = arr_imagen
        
        # DIAGNÓSTICO RÁPIDO: Contraste y Brillo (baratos)
        flt_contraste = arr_gris.std()
        flt_brillo = arr_gris.mean()
        
        # Evaluar si necesita preprocesamiento:
        # - Umbral de contraste relajado (50 en vez de 35) para capturar manuscrito con tinta clara
        # - Documentos escaneados con formularios mixtos suelen tener contraste 40-60
        necesita_preprocesamiento = force_preprocessing
        if not necesita_preprocesamiento:
            if flt_contraste < 50 or flt_brillo < 60 or flt_brillo > 195:
                necesita_preprocesamiento = True
            else:
                logging.debug(
                    f"[PREPROC] Imagen OK (contraste={flt_contraste:.1f}, brillo={flt_brillo:.1f})"
                )
                return arr_imagen
        
        logging.info(
            f"[PREPROC] Aplicando mejoras para texto mixto impreso+manuscrito "
            f"(contraste={flt_contraste:.1f}, brillo={flt_brillo:.1f})"
        )
        
        try:
            # 1. CLAHE: Ecualización adaptativa — mejora contraste local de tinta manuscrita
            clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
            arr_equalizado = clahe.apply(arr_gris)
            
            # 2. Sharpening sutil para reforzar bordes de trazos manuscritos delgados
            #    Kernel conservador: no amplifica ruido de escaneo
            arr_blur = cv2.GaussianBlur(arr_equalizado, (0, 0), sigmaX=1.0)
            arr_resultado = cv2.addWeighted(arr_equalizado, 1.3, arr_blur, -0.3, 0)
            
            # 3. Si contraste es críticamente bajo, binarización adaptativa como último recurso
            if flt_contraste < 20:
                logging.warning("[PREPROC] Aplicando binarización adaptativa (contraste crítico)")
                arr_resultado = cv2.adaptiveThreshold(
                    arr_resultado, 255,
                    cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                    cv2.THRESH_BINARY, 15, 4
                )
            
            if len(arr_imagen.shape) == 3:
                arr_resultado = cv2.cvtColor(arr_resultado, cv2.COLOR_GRAY2RGB)
            
            logging.info("[PREPROC] Preprocesamiento completado exitosamente")
            return arr_resultado
        except Exception as exc:
            logging.warning(f"[PREPROC] Error: {exc}")
            return arr_imagen
    
    @staticmethod
    def resize_for_ocr(arr_imagen: np.ndarray, int_max_dim: int = 1024, int_min_dim: int = 64) -> np.ndarray:
        """Redimensiona imagen para OCR óptimo - Tesseract funciona mejor con ~1200-2000px"""
        int_alto, int_ancho = arr_imagen.shape[:2]
        
        # Tesseract 5.x es muy eficiente hasta ~2000px
        # Por encima de eso, reducir para velocidad
        if max(int_alto, int_ancho) <= int_max_dim and min(int_alto, int_ancho) >= int_min_dim:
            return arr_imagen
        
        flt_escala = 1.0
        if max(int_alto, int_ancho) > int_max_dim:
            flt_escala = int_max_dim / max(int_alto, int_ancho)
        elif min(int_alto, int_ancho) < int_min_dim:
            flt_escala = int_min_dim / min(int_alto, int_ancho)
        
        int_nuevo_ancho = max(1, int(int_ancho * flt_escala))
        int_nuevo_alto = max(1, int(int_alto * flt_escala))
        
        # INTER_AREA es mejor para reducción, más rápido que INTER_LINEAR
        interpolation = cv2.INTER_AREA if flt_escala < 1.0 else cv2.INTER_LINEAR
        return cv2.resize(arr_imagen, (int_nuevo_ancho, int_nuevo_alto), interpolation=interpolation)
    
    @staticmethod
    def pil_to_numpy(obj_imagen: Image.Image) -> np.ndarray:
        """
        Convierte PIL Image a numpy array RGB uint8 contiguo (optimizado).
        Maneja transparencia (RGBA/LA/P con transparency) componiendo sobre blanco.
        """
        modo_original = obj_imagen.mode
        
        # Fast path: RGB o L directo sin transformaciones
        if modo_original in ('RGB', 'L'):
            return np.ascontiguousarray(np.array(obj_imagen, dtype=np.uint8))
        
        # Manejar transparencia y modos especiales
        obj_imagen = ProcesadorOCRML._convertir_a_rgb(obj_imagen, modo_original)
        
        arr_imagen = np.ascontiguousarray(np.array(obj_imagen, dtype=np.uint8))
        
        if len(arr_imagen.shape) == 3 and arr_imagen.shape[2] != 3:
            raise ValueError(f"Conversión PIL-NumPy falló: esperado (H,W,3), obtenido {arr_imagen.shape}")
        
        logging.debug(f"[PIL-NP]  {modo_original}-RGB: {arr_imagen.shape}")
        return arr_imagen
    
    @staticmethod
    def _convertir_a_rgb(obj_imagen: Image.Image, modo: str) -> Image.Image:
        """Convierte imagen de cualquier modo a RGB, manejando transparencia."""
        _MODOS_TRANSPARENCIA = ('RGBA', 'LA', 'PA', 'RGBa', 'La')
        
        if modo in _MODOS_TRANSPARENCIA:
            logging.info(f"[PIL-NP] Componiendo {modo} sobre fondo blanco")
            if modo in ('PA', 'La'):
                obj_imagen = obj_imagen.convert('RGBA')
            return ProcesadorOCRML._componer_sobre_blanco(obj_imagen)
        
        if modo == 'P':
            if 'transparency' in obj_imagen.info:
                logging.info("[PIL-NP] Paleta con transparencia")
                return ProcesadorOCRML._componer_sobre_blanco(obj_imagen.convert('RGBA'))
            return obj_imagen.convert('RGB')
        
        logging.debug(f"[PIL-NP] Convirtiendo {modo} - RGB")
        return obj_imagen.convert('RGB')
    
    @staticmethod
    def _componer_sobre_blanco(obj_imagen: Image.Image) -> Image.Image:
        """Compone imagen con transparencia sobre fondo blanco."""
        fondo = Image.new('RGB', obj_imagen.size, (255, 255, 255))
        try:
            if obj_imagen.mode == 'RGBA':
                fondo.paste(obj_imagen, (0, 0), obj_imagen)
            else:
                fondo.paste(obj_imagen)
        except Exception as e:
            logging.warning(f"[PIL-NP] Fallback alpha composite: {e}")
            obj_imagen = obj_imagen.convert('RGBA')
            fondo.paste(obj_imagen, (0, 0), obj_imagen)
        return fondo
    
    @staticmethod
    def numpy_to_pil(arr_imagen: np.ndarray) -> Image.Image:
        return Image.fromarray(arr_imagen)


def _normalize_image_for_ocr(arr_imagen: np.ndarray) -> np.ndarray:
    """Normaliza imagen a formato óptimo para Tesseract: uint8, escala de grises, contigua.
    
    Tesseract internamente trabaja en escala de grises (1 canal).
    Convertir aquí evita conversiones redundantes en el pipeline:
    - Elimina la cadena gray→RGB→gray que existía anteriormente
    - Reduce memoria 3x al trabajar con 1 canal en vez de 3
    """
    if arr_imagen.dtype != np.uint8:
        arr_imagen = arr_imagen.astype(np.uint8)
    
    # Convertir a escala de grises — Tesseract lo requiere internamente
    if len(arr_imagen.shape) == 3:
        if arr_imagen.shape[2] == 4:
            arr_imagen = cv2.cvtColor(arr_imagen, cv2.COLOR_RGBA2GRAY)
        elif arr_imagen.shape[2] == 3:
            arr_imagen = cv2.cvtColor(arr_imagen, cv2.COLOR_RGB2GRAY)
    # Si ya es 2D (grayscale), no se requiere conversión
    
    if not arr_imagen.flags['C_CONTIGUOUS']:
        arr_imagen = np.ascontiguousarray(arr_imagen)
    
    return arr_imagen


class OCRProcessor:
    """Procesamiento OCR con Tesseract (optimizado con caché de config)"""
    
    def __init__(self, config: ConfiguracionOCR):
        self._config = config
        self._engine = OCREngine(config)
        self._logger = logging.getLogger(__name__)
        
        # Cachear valores de configuración frecuentemente usados
        if not hasattr(config, 'int_ocr_pdf_dpi') or config.int_ocr_pdf_dpi is None:
            raise ValueError("OCR_PDF_DPI no configurado en .env")
        
        if config.int_ocr_pdf_dpi < 72 or config.int_ocr_pdf_dpi > 600:
            raise ValueError(f"OCR_PDF_DPI={config.int_ocr_pdf_dpi} fuera de rango (72-600)")
        
        # Pre-cachear configuraciones para evitar lookups repetitivos
        self._cached_dpi = config.int_ocr_pdf_dpi
        self._cached_max_dim = config.int_ocr_max_image_dimension
        self._cached_threshold = config.flt_ocr_confidence_threshold
        
        self._logger.debug(f"[OCR] Config cacheada: DPI={self._cached_dpi}, MaxDim={self._cached_max_dim}, Threshold={self._cached_threshold}")
    
    def ocr_with_lock(self, arr_imagen: np.ndarray,
                      config_override: Optional[str] = None
                      ) -> Optional[Tuple[str, List[Dict[str, Any]]]]:
        """Ejecuta OCR con control de concurrencia (Lock o Semaphore según OCR_NUM_THREADS)."""
        if arr_imagen is None or arr_imagen.size == 0:
            self._logger.error("[OCR] Imagen vacía")
            return None
        
        arr_imagen = _normalize_image_for_ocr(arr_imagen)
        
        int_altura, int_ancho = arr_imagen.shape[:2]
        
        if int_ancho < 10 or int_altura < 10:
            self._logger.error(f"[OCR] Imagen demasiado pequeña: {int_ancho}×{int_altura}")
            return None
        
        if int_ancho > 10000 or int_altura > 10000:
            self._logger.error(f"[OCR] Imagen demasiado grande: {int_ancho}×{int_altura}")
            return None
        
        megapixels = (int_ancho * int_altura) / 1_000_000
        int_canales = 1 if len(arr_imagen.shape) == 2 else arr_imagen.shape[2]
        
        self._logger.debug(
            f" [OCR INPUT] {int_ancho}×{int_altura}px ({megapixels:.2f}MP) [{int_canales}ch]"
        )
        
        with self._engine.lock:
            try:
                t_inicio = time.perf_counter()
                texto, detecciones = self._engine.ocr_image_with_data(
                    arr_imagen, lang='spa', config_override=config_override
                )
                t_total = time.perf_counter() - t_inicio
                self._logger.info(f" [OCR TESSERACT] Completado en {t_total:.2f}s")
                return (texto, detecciones)
            except Exception as exc:
                self._logger.error(f" [OCR] Error: {exc}", exc_info=True)
                return None

    @staticmethod
    def _score_numeric_identity_signal(str_texto: str) -> int:
        """Puntúa señal numérica en líneas de identidad (cédula/Nro/identificación)."""
        if not str_texto:
            return 0

        int_mejor_score = 0
        for linea in str_texto.split('\n'):
            str_linea_lower = linea.lower()
            if not any(k in str_linea_lower for k in ("identific", "nro", "cedula", "numero")):
                continue

            int_digitos = sum(1 for c in linea if c.isdigit())
            int_bonus = 2 if ("nro" in str_linea_lower or "cedula" in str_linea_lower) else 0
            int_mejor_score = max(int_mejor_score, int_digitos + int_bonus)

        return int_mejor_score
    
    # Imágenes de página completa (>=3MP) ejecutan doble pasada PSM 6 + PSM 3.
    # Se usa PSM 6 como primario (mejor cobertura en formularios de columna única)
    # y PSM 3 como fallback (layouts complejos multi-columna). Se elige el resultado
    # con más texto extraído.
    _FLT_MIN_MEGAPIXELS_DUAL_PSM = 3.0
    
    def _select_best_psm_result(
        self,
        texto: str,
        detecciones: List[Dict[str, Any]],
        arr_imagen: np.ndarray
    ) -> Tuple[str, List[Dict[str, Any]]]:
        """Compara PSM 6 vs PSM 3 y retorna el mejor resultado para páginas completas."""
        config_psm3 = self._engine._cached_config_str_psm3
        result_psm3 = self.ocr_with_lock(arr_imagen, config_override=config_psm3)
        if not result_psm3:
            return texto, detecciones

        texto_psm3, detecciones_psm3 = result_psm3
        int_signal_psm6 = self._score_numeric_identity_signal(texto)
        int_signal_psm3 = self._score_numeric_identity_signal(texto_psm3)

        if int_signal_psm3 >= int_signal_psm6 + 2 and int_signal_psm3 >= 6:
            self._logger.warning(
                f"[OCR DUAL-PSM] PSM 3 seleccionado por señal numérica de identidad: "
                f"{int_signal_psm3} vs {int_signal_psm6} (PSM 6)"
            )
            return texto_psm3, detecciones_psm3

        if len(texto_psm3) > len(texto):
            self._logger.warning(
                f"[OCR DUAL-PSM] PSM 3 capturó más texto: "
                f"{len(texto_psm3)} vs {len(texto)} chars (PSM 6) — usando PSM 3"
            )
            return texto_psm3, detecciones_psm3

        self._logger.info(
            f"[OCR DUAL-PSM] PSM 6 fue igual o mejor: "
            f"{len(texto)} vs {len(texto_psm3)} chars (PSM 3) — manteniendo PSM 6"
        )
        return texto, detecciones

    def _try_fallback_reduced_image(
        self, arr_imagen: np.ndarray, int_ancho: int, int_altura: int
    ) -> Tuple[str, List[Dict[str, Any]]]:
        """Intenta OCR con imagen reducida al 50% como fallback."""
        self._logger.warning("[OCR] Falló, reintentando con imagen reducida 50%...")
        arr_imagen_reducida = cv2.resize(
            arr_imagen,
            (int_ancho // 2, int_altura // 2),
            interpolation=cv2.INTER_AREA
        )
        self._logger.debug(f"[OCR] Fallback: {int_ancho//2}×{int_altura//2}px")
        result = self.ocr_with_lock(arr_imagen_reducida)
        if result:
            self._logger.warning("[OCR FALLBACK] Exitoso con imagen reducida")
            return result
        return "", []

    def extract_text_from_image(self, arr_imagen: np.ndarray) -> Tuple[str, List[Dict[str, Any]]]:
        int_altura, int_ancho = arr_imagen.shape[:2]
        flt_megapixels = (int_ancho * int_altura) / 1_000_000
        
        self._logger.debug(f"[OCR] Procesando {int_ancho}×{int_altura}px ({flt_megapixels:.1f}MP)")
        
        result = self.ocr_with_lock(arr_imagen)
        
        if result:
            texto, detecciones = result
            if flt_megapixels >= self._FLT_MIN_MEGAPIXELS_DUAL_PSM:
                return self._select_best_psm_result(texto, detecciones, arr_imagen)
            return texto, detecciones
        
        try:
            return self._try_fallback_reduced_image(arr_imagen, int_ancho, int_altura)
        except Exception as exc:
            self._logger.error(f"[OCR] Fallback falló: {exc}")
        
        self._logger.error(f"[OCR] No se pudo extraer texto de imagen {arr_imagen.shape}")
        return "", []


class ProcesadorOCRML(IProcesadorOCR):
    """Implementación del procesador OCR usando Tesseract OCR 5.x"""
    
    def __init__(self, config: ConfiguracionOCR):
        self._config = config
        self._logger = logging.getLogger(__name__)
        self._ocr_processor = OCRProcessor(config)
        self._text_processor = TextProcessor()
        self._image_processor = ImageProcessor()
        self._pdf_processor = PDFProcessor()
        self._bln_esta_precargado = False
        self._keep_warm_service = None
        
        self._logger.info("ProcesadorOCRML inicializado (Tesseract OCR)")
    
    def set_keep_warm_service(self, keep_warm_service) -> None:
        """Inyecta el servicio de keep-warm para notificar inferencias reales."""
        self._keep_warm_service = keep_warm_service
    
    def add_liberar_recursos(self) -> None:
        """Libera el ThreadPoolExecutor global de OCR y recursos asociados."""
        global _OCR_THREAD_POOL
        try:
            if _OCR_THREAD_POOL is not None:
                _OCR_THREAD_POOL.shutdown(wait=True, cancel_futures=True)
                _OCR_THREAD_POOL = None
                self._logger.info("[OCR] ThreadPool cerrado correctamente")
        except Exception as exc:
            self._logger.warning(f"[OCR] Error cerrando ThreadPool: {exc}")
    
    def _notify_real_inference(self) -> None:
        """Notifica al keep-warm service que se ejecutó una inferencia OCR real."""
        if self._keep_warm_service:
            self._keep_warm_service.notify_real_inference()
    
    async def add_precargar_modelo(self) -> None:
        if self._bln_esta_precargado:
            self._logger.info("Tesseract OCR ya inicializado")
            return
        
        try:
            self._logger.info("Precargando Tesseract OCR...")
            dtt_inicio = time.time()
            
            # Imagen dummy en escala de grises (consistente con pipeline optimizado)
            arr_dummy = np.ones((100, 100), dtype=np.uint8) * 255
            cv2.putText(arr_dummy, "TEST", (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, 0, 2)
            
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self._ocr_processor.ocr_with_lock, arr_dummy)
            
            flt_tiempo = time.time() - dtt_inicio
            self._bln_esta_precargado = True
            self._logger.info(f"Tesseract OCR precargado en {flt_tiempo:.2f}s")
            
        except Exception as exc:
            self._logger.error(f"Error precargando Tesseract: {exc}", exc_info=True)
            raise
    
    async def add_extraer_texto_documento(
        self, str_ruta_documento: str, str_tipo_documento: str, dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        dtt_inicio = time.time()
        
        try:
            str_tipo_documento = str_tipo_documento.upper()
            
            if str_tipo_documento == "PDF":
                # Ejecutar OCR de PDF en thread pool dedicado para NO bloquear el event loop.
                loop = asyncio.get_event_loop()
                resultado = await loop.run_in_executor(
                    _OCR_THREAD_POOL, self._procesar_pdf, str_ruta_documento, dic_configuracion
                )
            elif str_tipo_documento in ["JPEG", "JPG", "PNG"]:
                resultado = await self._procesar_imagen_archivo(str_ruta_documento, dic_configuracion)
            else:
                raise ValueError(f"Tipo de documento no soportado: {str_tipo_documento}")
            
            self._notify_real_inference()
            return resultado
        
        except Exception as exc:
            self._logger.error(f"Error extrayendo texto: {exc}", exc_info=True)
            return {
                "bln_exito": False,
                "str_error": str(exc),
                "str_texto_completo": "",
                "lst_texto_por_pagina": [],
                "lst_detecciones": [],
                "dic_metadatos": {
                    "flt_tiempo_procesamiento": time.time() - dtt_inicio,
                    "bln_error": True
                }
            }
    
    def _procesar_pdf(self, str_ruta_pdf: str, dic_configuracion: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Procesa PDF: texto nativo o OCR según contenido de cada página.
        
        OPTIMIZACIÓN: Usa UNA sola apertura de fitz para validación, extracción
        de texto nativo y procesamiento OCR (antes abría el PDF 3 veces).
        
        ROBUSTEZ: Maneja páginas corruptas individualmente (try/except por página).
        Si get_text() falla en una página, se marca como OCR forzado.
        """
        dtt_inicio = time.time()
        
        try:
            with TempFileManager.managed_fitz_document(str_ruta_pdf) as doc:
                # Validación inline (elimina apertura separada de validate_pdf)
                if doc.page_count == 0:
                    self._logger.error("[PDF] Validación falló: PDF sin páginas")
                    return {
                        "bln_exito": False, "str_error": "PDF inválido: PDF sin páginas",
                        "str_texto_completo": "", "lst_texto_por_pagina": [], "lst_detecciones": [],
                        "dic_metadatos": {"flt_tiempo_procesamiento": time.time() - dtt_inicio}
                    }
                
                int_total_paginas = doc.page_count
                self._logger.info(f"[PDF] Procesando {int_total_paginas} página(s)")
                
                # Extraer texto nativo con manejo robusto de páginas corruptas
                lst_texto_nativo = []
                lst_paginas_corruptas = []
                for int_idx, obj_pagina in enumerate(doc):
                    try:
                        str_texto = obj_pagina.get_text("text")
                        lst_texto_nativo.append(str_texto if str_texto else "")
                    except Exception as exc_page:
                        self._logger.warning(
                            f"[PDF] Página {int_idx + 1}: Error extrayendo texto nativo "
                            f"(posible corrupción): {exc_page} - Se forzará OCR"
                        )
                        lst_texto_nativo.append("")
                        lst_paginas_corruptas.append(int_idx + 1)
                
                if lst_paginas_corruptas:
                    self._logger.warning(
                        f"[PDF] {len(lst_paginas_corruptas)} página(s) con texto nativo corrupto: "
                        f"{lst_paginas_corruptas} - Se procesarán con OCR forzado"
                    )
                
                int_dpi = dic_configuracion.get("int_dpi", self._config.int_ocr_pdf_dpi) if dic_configuracion else self._config.int_ocr_pdf_dpi
                
                # Elegir estrategia de procesamiento
                if int_total_paginas > 3:
                    resultado = self._procesar_pdf_paralelo(doc, lst_texto_nativo, int_total_paginas, int_dpi)
                else:
                    resultado = self._procesar_pdf_secuencial(doc, lst_texto_nativo, int_total_paginas, int_dpi)
                
                return self._construir_resultado_pdf(resultado, int_total_paginas, int_dpi, dtt_inicio)
        
        except Exception as exc:
            self._logger.error(f"[PDF] Error procesando PDF: {exc}")
            return {
                "bln_exito": False, "str_error": f"PDF inválido: {exc}",
                "str_texto_completo": "", "lst_texto_por_pagina": [], "lst_detecciones": [],
                "dic_metadatos": {"flt_tiempo_procesamiento": time.time() - dtt_inicio}
            }
    
    def _decidir_modo_pagina(self, str_texto: str, int_idx: int) -> Tuple[str, Dict[str, Any]]:
        """Decide si usar texto nativo o forzar OCR para una página.
        
        Decisiones posibles:
        - OCR_NO_NATIVE: Sin texto nativo - OCR obligatorio
        - OCR_SIGNATURE_OVERLAY: Texto era solo firma electrónica - OCR forzado
        - OCR_FORCED: Texto nativo corrupto/baja calidad - OCR forzado
        - NATIVE_OK: Texto nativo aceptado (calidad suficiente)
        
        Returns:
            Tupla (str_decision, dic_quality_metrics).
        """
        if not str_texto or len(str_texto) < PDF_NATIVE_TEXT_THRESHOLD:
            return "OCR_NO_NATIVE", {}
        
        if self._pdf_processor.es_texto_solo_firma_electronica(str_texto):
            self._logger.info(
                f"[PDF] Página {int_idx + 1}: Texto nativo es solo firma electrónica "
                f"({len(str_texto)} chars) - Forzando OCR"
            )
            return "OCR_SIGNATURE_OVERLAY", {}
        
        bln_usable, dic_quality_metrics = self._pdf_processor.native_text_is_usable(
            str_texto, PDF_NATIVE_TEXT_THRESHOLD
        )
        if bln_usable:
            return "NATIVE_OK", dic_quality_metrics
        return "OCR_FORCED", dic_quality_metrics
    
    def _clasificar_paginas(
        self, lst_texto_nativo: list, int_total_paginas: int, contadores: dict
    ) -> Tuple[dict, list]:
        """Clasifica páginas como nativo (NATIVE_OK) u OCR.
        
        Returns:
            Tupla (dic_paginas_nativo, lst_paginas_ocr)
        """
        dic_paginas_nativo = {}
        lst_paginas_ocr = []
        for int_idx in range(int_total_paginas):
            str_texto = lst_texto_nativo[int_idx].strip() if int_idx < len(lst_texto_nativo) else ""
            str_decision, dic_quality_metrics = self._decidir_modo_pagina(str_texto, int_idx)
            self._log_decision_pagina(
                int_idx + 1, str_decision, len(str_texto), dic_quality_metrics, str_texto
            )
            if str_decision == "NATIVE_OK":
                contadores["nativo"] += 1
                dic_paginas_nativo[int_idx] = str_texto
            else:
                lst_paginas_ocr.append(int_idx)
        return dic_paginas_nativo, lst_paginas_ocr
    
    def _ejecutar_ocr_paralelo(
        self, doc, lst_paginas_ocr: list, int_dpi: int, int_parallel_pages: int
    ) -> dict:
        """Ejecuta OCR en paralelo para las páginas que lo requieren.
        
        Returns:
            Diccionario {int_idx: {"str_texto", "lst_detecciones", "bln_exito"}}
        """
        if not lst_paginas_ocr:
            return {}
        
        self._logger.info(f"[PDF]  Procesando {len(lst_paginas_ocr)} páginas OCR en paralelo...")
        t_start = time.time()
        
        dic_resultados_ocr = {}
        int_workers_internos = min(int_parallel_pages, 2)
        with ThreadPoolExecutor(max_workers=int_workers_internos) as executor:
            dic_futures = {
                executor.submit(self._rasterizar_y_ocr_pagina, doc, idx, int_dpi): idx
                for idx in lst_paginas_ocr
            }
            for future in dic_futures:
                idx = dic_futures[future]
                try:
                    str_texto_ocr, lst_det = future.result()
                    dic_resultados_ocr[idx] = {
                        "str_texto": str_texto_ocr, "lst_detecciones": lst_det, "bln_exito": True
                    }
                except Exception as exc:
                    self._logger.error(f"[PDF PARALELO] ERROR página {idx + 1}: {exc}")
                    dic_resultados_ocr[idx] = {
                        "str_texto": f"[ERROR: Página {idx + 1} no pudo procesarse]",
                        "lst_detecciones": [], "bln_exito": False
                    }
        
        self._logger.info(f"[PDF]  Procesamiento paralelo completado en {time.time() - t_start:.2f}s")
        return dic_resultados_ocr
    
    def _consolidar_resultados_paginas(
        self, int_total_paginas: int, dic_paginas_nativo: dict,
        dic_resultados_ocr: dict, contadores: dict
    ) -> Tuple[list, list]:
        """Consolida resultados nativo + OCR en orden de página.
        
        Returns:
            Tupla (lst_texto_por_pagina, lst_todas_detecciones)
        """
        lst_texto_por_pagina = []
        lst_todas_detecciones = []
        for int_idx in range(int_total_paginas):
            if int_idx in dic_paginas_nativo:
                str_texto = dic_paginas_nativo[int_idx]
                lst_texto_por_pagina.append(str_texto)
                contadores["chars"] += len(str_texto)
            elif int_idx in dic_resultados_ocr:
                self._acumular_resultado_ocr(
                    dic_resultados_ocr[int_idx], lst_texto_por_pagina,
                    lst_todas_detecciones, contadores
                )
            else:
                lst_texto_por_pagina.append("")
                contadores["fallidas"] += 1
        return lst_texto_por_pagina, lst_todas_detecciones
    
    def _acumular_resultado_ocr(
        self, res: dict, lst_texto_por_pagina: list,
        lst_todas_detecciones: list, contadores: dict
    ) -> None:
        """Acumula un resultado OCR individual en las listas de consolidación."""
        lst_texto_por_pagina.append(res["str_texto"])
        contadores["chars"] += len(res["str_texto"])
        for dic_det in res["lst_detecciones"]:
            lst_todas_detecciones.append(dic_det)
            contadores["conf"] += dic_det.get("flt_confianza", 0.0)
            contadores["det"] += 1
        if res["bln_exito"]:
            contadores["ocr"] += 1
        else:
            contadores["fallidas"] += 1
    
    def _procesar_pdf_paralelo(self, doc, lst_texto_nativo, int_total_paginas, int_dpi) -> dict:
        """Procesamiento paralelo de PDF con >3 páginas.
        
        Estrategia por página:
        - NATIVE_OK: usar texto nativo (excluye anotaciones de firma electrónica)
        - Otros: encolar para OCR en paralelo (rasteriza SIN anotaciones)
        """
        int_parallel_pages = getattr(self._config, 'int_ocr_parallel_pages', 4)
        self._logger.info(f"[PDF]  Procesamiento PARALELO habilitado: {int_parallel_pages} págs simultáneas")
        
        contadores = {"chars": 0, "conf": 0.0, "det": 0, "nativo": 0, "ocr": 0, "fallidas": 0}
        
        dic_paginas_nativo, lst_paginas_ocr = self._clasificar_paginas(
            lst_texto_nativo, int_total_paginas, contadores
        )
        
        dic_resultados_ocr = self._ejecutar_ocr_paralelo(
            doc, lst_paginas_ocr, int_dpi, int_parallel_pages
        )
        
        lst_texto_por_pagina, lst_todas_detecciones = self._consolidar_resultados_paginas(
            int_total_paginas, dic_paginas_nativo, dic_resultados_ocr, contadores
        )
        
        return {"textos": lst_texto_por_pagina, "detecciones": lst_todas_detecciones, **contadores}
    
    def _rasterizar_y_ocr_pagina(
        self, doc, int_idx_pagina: int, int_dpi: int
    ) -> Tuple[str, List[dict]]:
        """Pipeline OCR unificado: rasterizar → resize → preprocess → extract.
        
        Método único usado tanto por el path secuencial como el paralelo.
        Thread-safe: no modifica estado compartido.
        Rasteriza SIN anotaciones (annots=False) para excluir firma electrónica.
        
        Args:
            doc: Documento fitz abierto.
            int_idx_pagina: Índice de página (0-based).
            int_dpi: DPI para rasterización.
            
        Returns:
            Tupla (str_texto, lst_detecciones) con texto OCR y detecciones.
        """
        arr_imagen = None
        try:
            obj_pagina = doc[int_idx_pagina]
            int_max_dim = self._config.int_ocr_max_image_dimension
            arr_imagen = self._pdf_processor.page_to_image(obj_pagina, int_dpi, int_max_dim)
            
            int_altura, int_ancho = arr_imagen.shape[:2]
            if int_altura > 8000 or int_ancho > 8000:
                raise ValueError(f"Imagen excede límite: {int_ancho}x{int_altura}")
            
            self._logger.info(
                f"[PDF OCR] Página {int_idx_pagina + 1}: Rasterizada a {int_ancho}x{int_altura}px "
                f"(DPI={int_dpi}, max_dim={int_max_dim})"
            )
            
            # resize_for_ocr solo actúa si la imagen aún excede max_dim
            arr_imagen_resized = self._image_processor.resize_for_ocr(arr_imagen, int_max_dim)
            if arr_imagen_resized is not arr_imagen:
                del arr_imagen
            arr_imagen = arr_imagen_resized
            
            # Preprocesamiento solo si la config lo habilita (OCR_PREPROCESS_IMAGES)
            if self._config.bln_ocr_preprocess_images:
                self._logger.debug(f"[PDF OCR] Página {int_idx_pagina + 1}: Preprocesamiento habilitado")
                arr_imagen_procesada = self._image_processor.preprocess_adaptive(arr_imagen)
                if arr_imagen_procesada is not arr_imagen:
                    del arr_imagen
                arr_imagen = arr_imagen_procesada
            
            str_texto, lst_detecciones = self._ocr_processor.extract_text_from_image(arr_imagen)
            
            if not str_texto:
                self._logger.warning(
                    f"[PDF OCR] Página {int_idx_pagina + 1}: OCR NO extrajo texto - "
                    f"Posibles causas: imagen muy borrosa, contraste bajo, rotación, o texto muy pequeño"
                )
            else:
                self._logger.info(
                    f"[PDF OCR] Página {int_idx_pagina + 1}: Extraídos {len(str_texto)} caracteres, "
                    f"{len(lst_detecciones)} detecciones"
                )
            
            # Asignar número de página a todas las detecciones
            for dic_det in lst_detecciones:
                dic_det["int_pagina"] = int_idx_pagina + 1
            
            return str_texto, lst_detecciones
        finally:
            if arr_imagen is not None:
                del arr_imagen
    
    def _procesar_pdf_secuencial(self, doc, lst_texto_nativo, int_total_paginas, int_dpi) -> dict:
        """Procesamiento secuencial de PDF con <=3 páginas."""
        self._logger.debug(f"[PDF] Procesamiento SECUENCIAL ({int_total_paginas} págs)")
        
        lst_texto_por_pagina = []
        lst_todas_detecciones = []
        contadores = {"chars": 0, "conf": 0.0, "det": 0, "nativo": 0, "ocr": 0, "fallidas": 0}
        
        for int_idx in range(int_total_paginas):
            bln_ok = self._procesar_pagina_secuencial(
                doc, lst_texto_nativo, int_idx, int_dpi, int_total_paginas,
                lst_texto_por_pagina, lst_todas_detecciones, contadores
            )
            if not bln_ok:
                break
            
            # GC inteligente cada 10 páginas o cada 5 con >50 páginas
            if (int_idx + 1) % 10 == 0 or (int_total_paginas > 50 and (int_idx + 1) % 5 == 0):
                gc.collect(generation=0)
        
        return {"textos": lst_texto_por_pagina, "detecciones": lst_todas_detecciones, **contadores}
    
    def _procesar_pagina_secuencial(self, doc, lst_texto_nativo, int_idx, int_dpi, int_total_paginas,
                                     lst_texto_por_pagina, lst_todas_detecciones, contadores) -> bool:
        """Procesa una página individual en modo secuencial. Returns False si debe abortar."""
        try:
            t_inicio = time.time()
            str_texto = lst_texto_nativo[int_idx].strip() if int_idx < len(lst_texto_nativo) else ""
            
            str_decision, dic_quality_metrics = self._decidir_modo_pagina(str_texto, int_idx)
            
            self._log_decision_pagina(
                int_idx + 1, str_decision, len(str_texto), dic_quality_metrics, str_texto
            )
            
            if str_decision == "NATIVE_OK":
                # Texto nativo usable: usar directamente (excluye anotaciones de firma)
                contadores["nativo"] += 1
                lst_texto_por_pagina.append(str_texto)
                contadores["chars"] += len(str_texto)
            else:
                # OCR necesario: rasterizar SIN anotaciones (annots=False en page_to_image)
                str_texto_ocr, lst_det = self._rasterizar_y_ocr_pagina(doc, int_idx, int_dpi)
                lst_texto_por_pagina.append(str_texto_ocr)
                contadores["chars"] += len(str_texto_ocr)
                for dic_det in lst_det:
                    lst_todas_detecciones.append(dic_det)
                    contadores["conf"] += dic_det.get("flt_confianza", 0.0)
                    contadores["det"] += 1
                contadores["ocr"] += 1
            
            t_pagina = time.time() - t_inicio
            if t_pagina > 60:
                self._logger.error(f"[PDF] Página {int_idx + 1} tardó {t_pagina:.1f}s")
            return True
            
        except Exception as exc:
            contadores["fallidas"] += 1
            self._logger.error(f"[PDF] ERROR en página {int_idx + 1}: {exc}", exc_info=True)
            lst_texto_por_pagina.append(f"[ERROR: Página {int_idx + 1} no pudo procesarse]")
            if contadores["fallidas"] > int_total_paginas * 0.5:
                self._logger.error("[PDF] ABORTANDO: demasiadas páginas fallaron")
                return False
            return True
    
    def _log_decision_pagina(
        self,
        int_pagina: int,
        str_decision: str,
        int_native_len: int,
        dic_metrics: Dict[str, Any],
        str_texto_nativo: str
    ) -> None:
        """Log de diagnóstico por página sobre decisión nativo vs OCR.
        
        Decisiones posibles:
        - NATIVE_OK: Texto nativo aceptado (calidad suficiente)
        - OCR_NO_NATIVE: Sin texto nativo → OCR obligatorio
        - OCR_SIGNATURE_OVERLAY: Texto era solo firma electrónica → OCR forzado
        - OCR_FORCED: Texto nativo corrupto/baja calidad → OCR forzado
        """
        flt_ratio_alpha = dic_metrics.get("flt_ratio_alpha", 0.0)
        int_word_count = dic_metrics.get("int_word_count", 0)
        int_keyword_hits = dic_metrics.get("int_keyword_hits", 0)
        int_bad_chars = dic_metrics.get("int_bad_chars", 0)
        int_non_latin = dic_metrics.get("int_non_latin_high", 0)
        flt_entropy = dic_metrics.get("flt_entropy", 0.0)
        bln_repetitive = dic_metrics.get("bln_repetitive", False)
        str_reason = dic_metrics.get("str_reason", "")
        
        # Etiqueta de modo para logging claro
        str_modo = " TEXTO_NATIVO" if str_decision == "NATIVE_OK" else "🔍 OCR_FORZADO"
        
        str_log = (
            f"[PDF DECISION] Pág {int_pagina}: {str_modo} ({str_decision}) | "
            f"native_len={int_native_len}, ratio_alpha={flt_ratio_alpha:.3f}, "
            f"words={int_word_count}, keywords={int_keyword_hits}, "
            f"bad_chars={int_bad_chars}, non_latin={int_non_latin}, "
            f"entropy={flt_entropy:.2f}, repetitive={bln_repetitive}"
        )
        
        if str_decision != "NATIVE_OK":
            str_log += f" | reason={str_reason}"
            # Mostrar primeros 80 chars del texto nativo cuando se fuerza OCR
            if str_texto_nativo:
                str_preview = re.sub(r'\s+', ' ', str_texto_nativo[:80]).strip()
                str_log += f" | preview='{str_preview}'"
        
        if str_decision == "NATIVE_OK":
            self._logger.debug(str_log)
        else:
            self._logger.info(str_log)
    
    def _construir_resultado_pdf(self, resultado: dict, int_total_paginas: int, int_dpi: int, dtt_inicio: float) -> dict:
        """Construye resultado final del procesamiento PDF con resumen de modos de extracción."""
        lst_textos = resultado["textos"]
        lst_det = resultado["detecciones"]
        flt_conf_prom = resultado["conf"] / resultado["det"] if resultado["det"] > 0 else 0.0
        flt_tiempo = time.time() - dtt_inicio
        
        int_nativo = resultado['nativo']
        int_ocr = resultado['ocr']
        int_fallidas = resultado.get('fallidas', 0)
        
        # Determinar modo de extracción según uso real
        if int_nativo > 0 and int_ocr > 0:
            str_modo_extraccion = "MIXTO"
        elif int_nativo > 0:
            str_modo_extraccion = "TEXTO_NATIVO"
        else:
            str_modo_extraccion = "OCR_TESSERACT"
        
        self._logger.debug(
            f"[PDF RESULTADO] COMPLETADO en {flt_tiempo:.2f}s | "
            f"Modo: {str_modo_extraccion} | "
            f"Páginas: {int_total_paginas} (nativo={int_nativo}, OCR={int_ocr}, fallidas={int_fallidas}) | "
            f"Chars: {resultado['chars']}, Detecciones: {len(lst_det)}, Conf: {flt_conf_prom:.2%}"
        )
        
        return {
            "bln_exito": True,
            "str_texto_completo": "\n\n".join(lst_textos),
            "lst_texto_por_pagina": lst_textos,
            "lst_detecciones": lst_det,
            "dic_metadatos": {
                "int_total_paginas": int_total_paginas,
                "int_paginas_texto_nativo": int_nativo,
                "int_paginas_ocr": int_ocr,
                "int_paginas_fallidas": int_fallidas,
                "str_modo_extraccion": str_modo_extraccion,
                "int_total_caracteres": resultado["chars"],
                "int_total_detecciones": len(lst_det),
                "flt_confianza_promedio": flt_conf_prom,
                "flt_tiempo_procesamiento": flt_tiempo,
                "int_dpi_usado": int_dpi,
                "str_idioma": self._config.str_ocr_language
            }
        }
    
    async def _procesar_imagen_archivo(self, str_ruta_imagen: str, dic_configuracion: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Procesa imagen archivo descargando el trabajo CPU-bound al thread pool dedicado."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            _OCR_THREAD_POOL, self._procesar_imagen_archivo_sync, str_ruta_imagen, dic_configuracion
        )
    
    def _procesar_imagen_archivo_sync(self, str_ruta_imagen: str, dic_configuracion: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Versión síncrona del procesamiento de imagen (ejecutada en thread pool)."""
        obj_imagen = None
        try:
            obj_imagen = Image.open(str_ruta_imagen)
            return self._extraer_texto_imagen_sync(obj_imagen, dic_configuracion)
        except Exception as exc:
            self._logger.error(f"Error procesando imagen: {exc}", exc_info=True)
            raise
        finally:
            if obj_imagen is not None:
                try:
                    obj_imagen.close()
                except Exception:
                    pass
    
    async def add_extraer_texto_imagen(self, obj_imagen: Image.Image, dic_configuracion: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Procesa imagen PIL con manejo de transparencia (async wrapper)."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            _OCR_THREAD_POOL, self._extraer_texto_imagen_sync, obj_imagen, dic_configuracion
        )
    
    def _extraer_texto_imagen_sync(self, obj_imagen: Image.Image, dic_configuracion: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Procesa imagen PIL (síncrono, ejecutado en thread pool para no bloquear event loop)."""
        t_total_inicio = time.perf_counter()
        dic_tiempos = {}
        
        try:
            self._logger.warning(f" [IMG-OCR INICIO] PIL: size={obj_imagen.size}, mode={obj_imagen.mode}")
            
            t_conv_inicio = time.perf_counter()
            arr_imagen = self._image_processor.pil_to_numpy(obj_imagen)
            dic_tiempos['pil_to_numpy'] = time.perf_counter() - t_conv_inicio
            
            t_resize_inicio = time.perf_counter()
            arr_imagen_resized = self._image_processor.resize_for_ocr(arr_imagen, self._config.int_ocr_max_image_dimension)
            dic_tiempos['resize'] = time.perf_counter() - t_resize_inicio
            
            if arr_imagen_resized is not arr_imagen:
                del arr_imagen
            arr_imagen = arr_imagen_resized
            
            if self._config.bln_ocr_preprocess_images:
                t_preproc_inicio = time.perf_counter()
                arr_imagen_preprocesada = self._image_processor.preprocess_adaptive(arr_imagen)
                dic_tiempos['preprocess'] = time.perf_counter() - t_preproc_inicio
                
                if arr_imagen_preprocesada is not arr_imagen:
                    del arr_imagen
                    arr_imagen = arr_imagen_preprocesada
            else:
                dic_tiempos['preprocess'] = 0.0
            
            t_ocr_inicio = time.perf_counter()
            str_texto, lst_detecciones = self._ocr_processor.extract_text_from_image(arr_imagen)
            dic_tiempos['ocr_inference'] = time.perf_counter() - t_ocr_inicio
            
            flt_confianza_promedio = 0.0
            if lst_detecciones:
                flt_confianza_promedio = sum(d.get("flt_confianza", 0.0) for d in lst_detecciones) / len(lst_detecciones)
            
            dic_tiempos['total'] = time.perf_counter() - t_total_inicio
            
            self._logger.debug(
                f"[PERFORMANCE] Total={dic_tiempos['total']*1000:.1f}ms, "
                f"OCR={dic_tiempos['ocr_inference']*1000:.1f}ms"
            )
            
            return {
                "bln_exito": True,
                "str_texto_completo": str_texto,
                "lst_texto_por_pagina": [str_texto],
                "lst_detecciones": lst_detecciones,
                "dic_metadatos": {
                    "int_total_paginas": 1,
                    "int_total_caracteres": len(str_texto),
                    "int_total_detecciones": len(lst_detecciones),
                    "flt_confianza_promedio": flt_confianza_promedio,
                    "flt_tiempo_procesamiento": dic_tiempos['total'],
                    "str_idioma": self._config.str_ocr_language
                }
            }
        
        except Exception as exc:
            self._logger.error(f"Error extrayendo texto de imagen: {exc}", exc_info=True)
            raise
    
    async def add_validar_calidad_ocr(self, dic_resultado_ocr: Dict[str, Any], flt_umbral_confianza_ocr: float = 0.4) -> Tuple[bool, str, float]:
        try:
            if not dic_resultado_ocr.get("bln_exito", False):
                return False, "El procesamiento OCR falló", 0.0
            
            dic_metadatos = dic_resultado_ocr.get("dic_metadatos", {})
            flt_confianza = dic_metadatos.get("flt_confianza_promedio", 0.0)
            
            if flt_confianza < flt_umbral_confianza_ocr:
                return False, f"Confianza por debajo del umbral ({flt_umbral_confianza_ocr})", flt_confianza
            
            str_texto = dic_resultado_ocr.get("str_texto_completo", "")
            if not str_texto or len(str_texto.strip()) < 10:
                return False, "Texto extraído insuficiente", flt_confianza
            
            return True, "Calidad OCR aceptable", flt_confianza
        except Exception as exc:
            self._logger.error(f"Error validando calidad OCR: {exc}")
            return False, f"Error: {str(exc)}", 0.0
    
    async def add_procesar_documento_completo(
        self, str_ruta_documento: str, str_tipo_documento: str, flt_umbral_confianza_ocr: float = 0.4, dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        dtt_inicio = time.time()
        
        try:
            dic_resultado = await self.add_extraer_texto_documento(str_ruta_documento, str_tipo_documento, dic_configuracion)
            
            bln_valido, str_mensaje, flt_confianza = await self.add_validar_calidad_ocr(dic_resultado, flt_umbral_confianza_ocr)
            
            dic_resultado["dic_validacion"] = {
                "bln_valido": bln_valido,
                "str_mensaje": str_mensaje,
                "flt_confianza_calculada": flt_confianza,
                "flt_umbral_usado": flt_umbral_confianza_ocr
            }
            
            dic_resultado["dic_metricas"] = {
                "flt_tiempo_total": time.time() - dtt_inicio,
                "int_caracteres_extraidos": len(dic_resultado.get("str_texto_completo", "")),
                "int_detecciones_totales": len(dic_resultado.get("lst_detecciones", []))
            }
            
            return dic_resultado
        except Exception as exc:
            self._logger.error(f"Error procesando documento completo: {exc}", exc_info=True)
            return {
                "bln_exito": False,
                "str_error": str(exc),
                "dic_validacion": {"bln_valido": False, "str_mensaje": f"Error: {str(exc)}"}
            }
    
    async def add_normalizar_texto(self, str_texto: str, bln_remover_espacios_extra: bool = True) -> str:
        try:
            if bln_remover_espacios_extra:
                str_texto = self._text_processor.clean_text(str_texto)
            return str_texto
        except Exception as exc:
            self._logger.error(f"Error normalizando texto: {exc}")
            return str_texto
