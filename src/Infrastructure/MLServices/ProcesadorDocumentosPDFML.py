"""
Procesador de documentos PDF e imagenes para preparacion ML.

Convierte documentos a imagenes optimizadas para inferencia con modelos YOLO.
"""

from __future__ import annotations
from typing import List, Dict, Any, Optional, Tuple, Union
from pathlib import Path
import logging
import asyncio
from concurrent.futures import ThreadPoolExecutor
import tempfile
import os
import io

from PIL import Image, ImageDraw, ImageFont
import fitz  # PyMuPDF
import cv2
import numpy as np

from src.Domain.Entities.DocumentoIA import TipoDocumento
from src.Domain.Ports.ProcesadorDocumentosPort import IProcesadorDocumentos
from src.Infrastructure.Config import ConfiguracionSistema
from src.Domain.Exceptions import ErrorProcesamiento, ErrorValidacion
from src.Infrastructure.Telemetry.Tracer import trace_async_function, trace_function
from src.Infrastructure.Common.TempFileManager import TempFileManager
from src.Infrastructure.Cache.FontCacheService import FontCacheService
from .MLConstants import CONFIG_KEY_TAMANIO_MAX, CONFIG_KEY_TAMANIO_FUENTE


class ProcesadorDocumentosPDF(IProcesadorDocumentos):
    """
    Procesador de documentos PDF/imagenes para preparacion ML.

    Responsabilidades:
    - Convertir PDFs a imagenes con DPI configurable
    - Optimizar imagenes para inferencia (resize, formato, calidad)
    - Extraer paginas individuales de documentos multipagina
    - Dibujar bounding boxes sobre detecciones
    - Validar formatos y dimensiones de imagenes
    """

    def __init__(self, obj_configuracion: ConfiguracionSistema, int_max_workers: int = 4):
        """Inicializa procesador de documentos.

        Args:
            obj_configuracion: Configuracion del sistema (DPI, formatos, etc)
            int_max_workers: Workers para procesamiento paralelo (aumentado a 4 para PDFs multipágina)
        """
        self.obj_configuracion = obj_configuracion
        self._executor = ThreadPoolExecutor(max_workers=int_max_workers)
        self._logger = logging.getLogger(__name__)
        self.dic_config_default = {
            'int_dpi': obj_configuracion.obj_ia.int_pdf_dpi,
            'str_formato_salida': obj_configuracion.obj_ia.str_pdf_format,
            'int_calidad_jpeg': 95,
            CONFIG_KEY_TAMANIO_MAX: (2048, 2048),
            'tuple_color_bbox': (255, 0, 0),
            'int_grosor_bbox': obj_configuracion.obj_ia.int_grosor_bbox,  # Desde .env DETECCION_GROSOR_BBOX
            CONFIG_KEY_TAMANIO_FUENTE: obj_configuracion.obj_ia.int_tamanio_fuente  # Desde .env DETECCION_TAMANIO_FUENTE
        }
    
    def _cargar_fuente_cross_platform(self, font_size: int) -> ImageFont.FreeTypeFont:
        """Carga una fuente TrueType de forma cross-platform.
        
        Args:
            font_size: Tamaño de la fuente
            
        Returns:
            ImageFont.FreeTypeFont: Fuente cargada o fuente por defecto
        """
        import platform
        
        # Lista de fuentes a intentar según el sistema operativo
        fuentes_windows = [
            "arial.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/calibri.ttf",
            "arialbd.ttf"
        ]
        
        fuentes_linux = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
            "/usr/share/fonts/dejavu/DejaVuSans.ttf"
        ]
        
        fuentes_macos = [
            "/System/Library/Fonts/Helvetica.ttc",
            "/Library/Fonts/Arial.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf"
        ]
        
        # Detectar sistema operativo
        sistema = platform.system()
        if sistema == "Windows":
            lista_fuentes = fuentes_windows
        elif sistema == "Linux":
            lista_fuentes = fuentes_linux
        elif sistema == "Darwin":  # macOS
            lista_fuentes = fuentes_macos
        else:
            # Sistema desconocido, intentar común
            lista_fuentes = ["arial.ttf"] + fuentes_linux + fuentes_windows
        
        # Intentar cargar cada fuente en orden
        for ruta_fuente in lista_fuentes:
            try:
                fuente = ImageFont.truetype(ruta_fuente, font_size)
                self._logger.info(f"Fuente cargada: {ruta_fuente} ({font_size}px) en {sistema}")
                return fuente
            except Exception:
                continue
        
        # Si ninguna funciona, usar fuente por defecto
        self._logger.warning(f"No se pudo cargar ninguna fuente TrueType en {sistema}, usando fuente por defecto")
        return ImageFont.load_default()

    @trace_async_function(str_span_name="procesador_documentos.convertir_a_imagenes")
    async def add_convertir_a_imagenes(
        self,
        ruta_documento: Path,
        tipo_documento: TipoDocumento,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> List[Image.Image]:
        """
        Convierte un documento a una lista de imagenes.

        Args:
            ruta_documento (Path): Ruta al documento.
            tipo_documento (TipoDocumento): Tipo del documento.
            dic_configuracion (Dict[str, Any], opcional): Configuracion adicional.

        Returns:
            List[Image.Image]: Lista de imagenes generadas.

        Raises:
            FileNotFoundError: Si el documento no existe.
            RuntimeError: Si ocurre un error durante la conversion.
        """
        if not ruta_documento.exists():
            raise FileNotFoundError(f"Documento no encontrado: {ruta_documento}")
        
        config = {**self.dic_config_default, **(dic_configuracion or {})}
        
        try:
            
            if tipo_documento == TipoDocumento.PDF:
                imagenes = await self._convertir_pdf_a_imagenes(ruta_documento, config)
            elif tipo_documento == TipoDocumento.IMAGEN:
                imagenes = self._procesar_imagen_individual(ruta_documento)
            else:
                raise ValueError(f"Tipo de documento no soportado: {tipo_documento}")
            
            #  OPTIMIZACIÓN: Optimizar imágenes EN PARALELO con asyncio.gather
            tareas_optimizacion = [
                self.add_optimizar_imagen_para_ia(imagen, config)
                for imagen in imagenes
            ]
            imagenes_optimizadas = await asyncio.gather(*tareas_optimizacion)
            
            return imagenes_optimizadas
        
        except Exception as e:
            self._logger.error(f"Error convirtiendo documento: {str(e)}")
            raise RuntimeError(f"Error en conversión: {str(e)}") from e
    
    async def add_extraer_pagina(
        self,
        ruta_documento: Path,
        int_numero_pagina: int,
        tipo_documento: TipoDocumento,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> Image.Image:
        """
        Extrae una pagina especifica como imagen.

        Args:
            ruta_documento (Path): Ruta al documento.
            int_numero_pagina (int): Numero de pagina (1-indexado).
            tipo_documento (TipoDocumento): Tipo del documento.
            dic_configuracion (Dict[str, Any], opcional): Configuracion adicional.

        Returns:
            Image.Image: Imagen de la pagina extraida.

        Raises:
            FileNotFoundError: Si el documento no existe.
            ValueError: Si la pagina no existe.
            RuntimeError: Si ocurre un error durante la extraccion.
        """
        if int_numero_pagina < 1:
            raise ValueError("El número de página debe ser mayor a 0")
        
        config = {**self.dic_config_default, **(dic_configuracion or {})}
        
        try:
            if tipo_documento == TipoDocumento.PDF:
                # Convertir solo la página específica
                imagenes = await asyncio.get_event_loop().run_in_executor(
                    self._executor,
                    self._convertir_pdf_pagina_sincrona,
                    str(ruta_documento),
                    int_numero_pagina,
                    config
                )
                
                if not imagenes:
                    raise ValueError(f"No se pudo extraer la página {int_numero_pagina}")
                
                return imagenes[0]
            
            elif tipo_documento == TipoDocumento.IMAGEN:
                if int_numero_pagina != 1:
                    raise ValueError("Las imágenes solo tienen una página")
                
                # Context manager para liberar recursos automáticamente
                with Image.open(ruta_documento) as imagen:
                    # Crear copia para que sobreviva al cierre del context manager
                    imagen_optimizada = await self.add_optimizar_imagen_para_ia(imagen.copy(), config)
                return imagen_optimizada
            
            else:
                raise ValueError(f"Tipo de documento no soportado: {tipo_documento}")
        
        except Exception as e:
            self._logger.error(f"Error extrayendo página: {str(e)}")
            raise RuntimeError(f"Error en extracción: {str(e)}") from e
    
    async def add_obtener_metadatos_documento(
        self,
        ruta_documento: Path,
        tipo_documento: TipoDocumento
    ) -> Dict[str, Any]:
        """
        Obtiene los metadatos de un documento.

        Args:
            ruta_documento (Path): Ruta al documento.
            tipo_documento (TipoDocumento): Tipo del documento.

        Returns:
            Dict[str, Any]: Metadatos del documento.

        Raises:
            FileNotFoundError: Si el documento no existe.
            RuntimeError: Si ocurre un error al leer los metadatos.
        """
        if not ruta_documento.exists():
            raise FileNotFoundError(f"Documento no encontrado: {ruta_documento}")
        
        try:
            metadatos = {
                'nombre_archivo': ruta_documento.name,
                'ruta_completa': str(ruta_documento.absolute()),
                'tamaño_bytes': ruta_documento.stat().st_size,
                'tipo_documento': tipo_documento.value,
                'extension': ruta_documento.suffix.lower()
            }
            
            if tipo_documento == TipoDocumento.PDF:
                # Obtener número de páginas del PDF
                metadatos.update(await self._obtener_metadatos_pdf(ruta_documento))
            
            elif tipo_documento == TipoDocumento.IMAGEN:
                # Obtener información de la imagen
                metadatos.update(await self._obtener_metadatos_imagen(ruta_documento))
            
            return metadatos
        
        except Exception as e:
            self._logger.error(f"Error obteniendo metadatos: {str(e)}")
            raise RuntimeError(f"Error leyendo metadatos: {str(e)}") from e
    
    async def add_validar_documento(
        self,
        ruta_documento: Path,
        tipo_documento: TipoDocumento
    ) -> Tuple[bool, str]:
        """
        Valida si un documento puede ser procesado.

        Args:
            ruta_documento (Path): Ruta al documento.
            tipo_documento (TipoDocumento): Tipo del documento.

        Returns:
            Tuple[bool, str]: (Es valido, Mensaje de error si aplica).
        """
        try:
            # Verificar que el archivo existe
            if not ruta_documento.exists():
                return False, f"Archivo no encontrado: {ruta_documento}"
            
            # Verificar tamaño del archivo
            tamanio_bytes = ruta_documento.stat().st_size
            if tamanio_bytes == 0:
                return False, "El archivo está vacío"
            
            if tamanio_bytes > self.get_tamaño_maximo_archivo():
                return False, f"Archivo demasiado grande: {tamanio_bytes} bytes"
            
            # Validaciones específicas por tipo
            if tipo_documento == TipoDocumento.PDF:
                return await self._validar_pdf(ruta_documento)
            
            elif tipo_documento == TipoDocumento.IMAGEN:
                return await self._validar_imagen(ruta_documento)
            
            else:
                return False, f"Tipo de documento no soportado: {tipo_documento}"
        
        except Exception as e:
            return False, f"Error validando documento: {str(e)}"
    
    async def add_optimizar_imagen_para_ia(
        self,
        imagen: Image.Image,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> Image.Image:
        """
        Optimiza una imagen para analisis con IA.

        Args:
            imagen (Image.Image): Imagen original.
            dic_configuracion (Dict[str, Any], opcional): Configuracion adicional.

        Returns:
            Image.Image: Imagen optimizada.
        """
        config = {**self.dic_config_default, **(dic_configuracion or {})}
        
        # Convertir a RGB si es necesario
        if imagen.mode != 'RGB':
            imagen = imagen.convert('RGB')
        
        # Redimensionar si es muy grande
        tamanio_max = config[CONFIG_KEY_TAMANIO_MAX]
        if imagen.width > tamanio_max[0] or imagen.height > tamanio_max[1]:
            imagen.thumbnail(tamanio_max, Image.Resampling.LANCZOS)
        
        # Aplicar preprocesamiento adicional si se especifica
        if 'operaciones_preproceso' in config:
            imagen = await self.add_aplicar_preprocesamiento(
                imagen,
                config['operaciones_preproceso'],
                config
            )
        
        return imagen
    
    async def add_guardar_imagen_con_detecciones(
        self,
        imagen: Image.Image,
        lst_detecciones: List[Dict[str, Any]],
        ruta_salida: Path,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> Path:
        """
        Guarda una imagen con las detecciones dibujadas.

        Args:
            imagen (Image.Image): Imagen base.
            lst_detecciones (List[Dict[str, Any]]): Lista de detecciones a dibujar.
            ruta_salida (Path): Ruta donde guardar la imagen.
            dic_configuracion (Dict[str, Any], opcional): Configuracion adicional.

        Returns:
            Path: Ruta de la imagen guardada.

        Raises:
            ValueError: Si los parametros son invalidos.
            RuntimeError: Si ocurre un error al guardar.
        """
        config = {**self.dic_config_default, **(dic_configuracion or {})}
        
        try:
            # Crear copia de la imagen para no modificar la original
            imagen_resultado = imagen.copy()
            draw = ImageDraw.Draw(imagen_resultado)
            
            # OPTIMIZACIÓN: Cargar fuente desde caché (evita recargar en cada request ~10-50ms)
            font_size = config['int_tamaño_fuente']
            fuente = FontCacheService.get_font(font_size)
            
            # Dibujar cada detección
            for i, deteccion in enumerate(lst_detecciones):
                bbox = deteccion['bbox']
                confianza = deteccion.get('confidence', 0.0)
                # str_firma_id asignado por agrupación (CRÍTICO: mantener para colores consistentes)
                firma_id = deteccion.get('str_firma_id', f'firma_{i}')
                
                # Coordenadas del bounding box
                x1, y1, x2, y2 = bbox
                
                # Dibujar rectángulo con grosor aumentado
                draw.rectangle(
                    [x1, y1, x2, y2],
                    outline=config['tuple_color_bbox'],
                    width=config['int_grosor_bbox']  # Ahora 8 por defecto
                )
                
                # Texto con ID completo + confianza (MEJORADO)
                texto = f"ID:{firma_id} | {confianza:.1%}"
                
                # Calcular posición del texto
                text_y = y1 - 100  # Mucho más espacio arriba
                text_x = x1
                
                # Fondo para el texto con TAMAÑO FIJO GRANDE (no depender de textbbox)
                # Crear cuadro grande fijo de 800x80 pixels
                ancho_cuadro = 800
                alto_cuadro = 90
                draw.rectangle(
                    [(text_x, text_y),
                     (text_x + ancho_cuadro, text_y + alto_cuadro)],
                    fill='black'
                )
                
                # Dibujar texto en AMARILLO brillante dentro del cuadro
                draw.text(
                    (text_x + 10, text_y + 10),  # Con padding interno
                    texto,
                    fill=(255, 255, 0),  # AMARILLO
                    font=fuente
                )
            
            # Crear directorio si no existe
            ruta_salida.parent.mkdir(parents=True, exist_ok=True)
            
            # Guardar imagen
            imagen_resultado.save(
                ruta_salida,
                quality=config['int_calidad_jpeg'],
                optimize=True
            )
            
            return ruta_salida
        
        except Exception as e:
            self._logger.error(f"Error guardando imagen con detecciones: {str(e)}")
            raise RuntimeError(f"Error guardando imagen: {str(e)}") from e
    
    def get_formatos_soportados(self) -> List[TipoDocumento]:
        """
        Retorna los formatos de documento soportados.

        Returns:
            List[TipoDocumento]: Lista de tipos soportados.
        """
        return [TipoDocumento.PDF, TipoDocumento.IMAGEN]
    
    def get_int_tamano_maximo_archivo(self) -> int:
        """
        Retorna el tamano maximo de archivo soportado en bytes.

        Returns:
            int: Tamano maximo en bytes (50MB).
        """
        return 50 * 1024 * 1024  # 50MB
    


    async def add_crear_thumbnail(
        self,
        imagen: Image.Image,
        tuple_tamanio: Tuple[int, int] = None
    ) -> Image.Image:
        """Crea un thumbnail de la imagen.

        Args:
            imagen (Image.Image): Imagen original.
            tuple_tamanio (Tuple[int, int], opcional): Tamaño del thumbnail.

        Returns:
            Image.Image: Thumbnail generado.
        """
        # Usar tamaño de configuración si no se proporciona
        if tuple_tamanio is None:
            # Usar valores predeterminados fijos para thumbnails (no configurables)
            tuple_tamanio = (300, 300)
        
        thumbnail = imagen.copy()
        thumbnail.thumbnail(tuple_tamanio, Image.Resampling.LANCZOS)
        return thumbnail
    
    async def add_aplicar_preprocesamiento(
        self,
        imagen: Image.Image,
        lst_operaciones: List[str],
        dic_parametros: Optional[Dict[str, Any]] = None
    ) -> Image.Image:
        """Aplica operaciones de preprocesamiento a la imagen.

        Args:
            imagen (Image.Image): Imagen original.
            lst_operaciones (List[str]): Lista de operaciones a aplicar.
            dic_parametros (Dict[str, Any], opcional): Parámetros para las operaciones.

        Returns:
            Image.Image: Imagen procesada.
        """
        imagen_procesada = imagen.copy()
        parametros = dic_parametros or {}
        
        for operacion in lst_operaciones:
            if operacion == 'mejorar_contraste':
                imagen_procesada = self._mejorar_contraste(imagen_procesada, parametros)
            elif operacion == 'reducir_ruido':
                imagen_procesada = self._reducir_ruido(imagen_procesada)
            elif operacion == 'ecualizar_histograma':
                imagen_procesada = self._ecualizar_histograma(imagen_procesada)
        
        return imagen_procesada
    
    # Métodos privados auxiliares
    
    async def _convertir_pdf_a_imagenes(self, ruta_pdf: Path, config: Dict[str, Any]) -> List[Image.Image]:
        """Convierte un PDF completo a imágenes."""
        return await asyncio.get_event_loop().run_in_executor(
            self._executor,
            self._convertir_pdf_sincrono,
            str(ruta_pdf),
            config
        )
    
    def _convertir_pdf_sincrono(self, str_ruta_pdf: str, config: Dict[str, Any]) -> List[Image.Image]:
        """Convierte un PDF de forma síncrona usando PyMuPDF con cierre garantizado."""
        imagenes = []
        
        #  CORRECCIÓN: Usar context manager para garantizar cierre del documento
        with TempFileManager.managed_fitz_document(str_ruta_pdf) as doc:
            # Crear matriz de transformación para DPI (desde .env: PDF_DPI)
            dpi = config['int_dpi']
            mat = fitz.Matrix(dpi / 72, dpi / 72)  # 72 es el DPI base
            
            self._logger.debug(f"DEBUG PDF: Convirtiendo PDF con DPI={dpi}")
            
            # Convertir cada página
            for page_num in range(len(doc)):
                page = doc.load_page(page_num)
                
                # Renderizar página como imagen con anti-aliasing
                pix = page.get_pixmap(matrix=mat, alpha=False, annots=True, clip=None)
                
                self._logger.debug(f"PDF página {page_num+1}: {pix.width}x{pix.height}px (DPI={dpi})")
                
                # Convertir a PIL Image
                img_data = pix.tobytes("ppm")
                img = Image.open(io.BytesIO(img_data))
                
                # Convertir a formato especificado (desde .env: PDF_FORMAT)
                if config['str_formato_salida'] == 'RGB' and img.mode != 'RGB':
                    img = img.convert('RGB')
                
                imagenes.append(img)
        
        # doc.close() se llama automáticamente al salir del context manager
        return imagenes
    
    def _convertir_pdf_pagina_sincrona(
        self, 
        str_ruta_pdf: str, 
        numero_pagina: int, 
        config: Dict[str, Any]
    ) -> List[Image.Image]:
        """Convierte una página específica del PDF usando PyMuPDF con cierre garantizado.
        """
        #  CORRECCIÓN: Usar context manager para garantizar cierre del documento
        with TempFileManager.managed_fitz_document(str_ruta_pdf) as doc:
            # Verificar que la página existe
            if numero_pagina < 1 or numero_pagina > len(doc):
                raise ValueError(f"Página {numero_pagina} no existe. El documento tiene {len(doc)} páginas.")
            
            dpi = config['int_dpi']  # Desde .env: PDF_DPI
            mat = fitz.Matrix(dpi / 72, dpi / 72)
            
            # Cargar la página específica (PyMuPDF usa índice 0-based)
            page = doc.load_page(numero_pagina - 1)
            
            # Renderizar página como imagen con anti-aliasing (sin alpha channel)
            pix = page.get_pixmap(matrix=mat, alpha=False, annots=True, clip=None)
            img_data = pix.tobytes("jpeg")
            
            # Context manager para liberar recursos automáticamente
            with Image.open(io.BytesIO(img_data)) as img:
                # Convertir a formato especificado solo si es necesario (desde .env: PDF_FORMAT)
                if config['str_formato_salida'] == 'RGB' and img.mode != 'RGB':
                    img_converted = img.convert('RGB')
                    return [img_converted]
                else:
                    # Crear copia para que sobreviva al cierre del context manager
                    return [img.copy()]
        
        # doc.close() se llama automáticamente al salir del context manager
    
    def _procesar_imagen_individual(self, ruta_imagen: Path) -> List[Image.Image]:
        """Procesa una imagen individual."""
        # Context manager para liberar recursos automáticamente
        with Image.open(ruta_imagen) as imagen:
            self._logger.debug(f"DEBUG PNG: Cargando imagen {ruta_imagen.name} con dimensiones {imagen.width}x{imagen.height}px")
            # Crear copia para que sobreviva al cierre del context manager
            return [imagen.copy()]
    
    async def _obtener_metadatos_pdf(self, ruta_pdf: Path) -> Dict[str, Any]:
        """Obtiene metadatos específicos de un PDF usando PyMuPDF."""
        try:
            # Usar PyMuPDF para obtener metadatos de forma eficiente
            metadatos = await asyncio.get_event_loop().run_in_executor(
                self._executor,
                self._obtener_metadatos_pdf_sincrono,
                str(ruta_pdf)
            )
            
            return metadatos
        
        except Exception as e:
            self._logger.warning(f"Error obteniendo metadatos PDF: {str(e)}")
            return {'numero_paginas': 1}
    
    def _obtener_metadatos_pdf_sincrono(self, str_ruta_pdf: str) -> Dict[str, Any]:
        """Obtiene metadatos de un PDF de forma síncrona con cierre garantizado."""
        #  CORRECCIÓN: Usar context manager para garantizar cierre del documento
        with TempFileManager.managed_fitz_document(str_ruta_pdf) as doc:
            # Obtener información básica
            metadatos = {
                'numero_paginas': len(doc),
                'metadatos_documento': doc.metadata
            }
            
            # Obtener dimensiones de la primera página si existe
            if len(doc) > 0:
                primera_pagina = doc.load_page(0)
                rect = primera_pagina.rect
                metadatos['dimensiones_primera_pagina'] = {
                    'ancho': int(rect.width),
                    'alto': int(rect.height)
                }
            
            return metadatos
        
        # doc.close() se llama automáticamente al salir del context manager
    
    def _obtener_metadatos_imagen(self, ruta_imagen: Path) -> Dict[str, Any]:
        """Obtiene metadatos específicos de una imagen."""
        try:
            with Image.open(ruta_imagen) as img:
                return {
                    'ancho': img.width,
                    'alto': img.height,
                    'modo': img.mode,
                    'formato': img.format,
                    'numero_paginas': 1
                }
        except Exception as e:
            self._logger.warning(f"Error obteniendo metadatos imagen: {str(e)}")
            return {'numero_paginas': 1}
    
    async def _validar_pdf(self, ruta_pdf: Path) -> Tuple[bool, str]:
        """Valida un archivo PDF usando PyMuPDF."""
        try:
            # Intentar abrir el PDF con PyMuPDF
            validacion = await asyncio.get_event_loop().run_in_executor(
                self._executor,
                self._validar_pdf_sincrono,
                str(ruta_pdf)
            )
            return validacion
        except Exception as e:
            return False, f"Error validando PDF: {str(e)}"
    
    def _validar_pdf_sincrono(self, str_ruta_pdf: str) -> Tuple[bool, str]:
        """Valida un archivo PDF de forma síncrona con cierre garantizado."""
        try:
            #  CORRECCIÓN: Usar context manager para garantizar cierre del documento
            with TempFileManager.managed_fitz_document(str_ruta_pdf) as doc:
                # Verificar que se puede abrir
                if doc.is_closed:
                    return False, "No se puede abrir el PDF"
                
                # Verificar que tiene al menos una página
                if len(doc) == 0:
                    return False, "El PDF no tiene páginas"
                
                # Intentar cargar la primera página
                primera_pagina = doc.load_page(0)
                rect = primera_pagina.rect
                
                # Verificar que la página tiene dimensiones válidas
                if rect.width <= 0 or rect.height <= 0:
                    return False, "PDF con dimensiones inválidas"
                
                # doc.close() se llama automáticamente al salir del context manager
                return True, ""
            
        except Exception as e:
            return False, f"PDF inválido: {str(e)}"
    
    def _validar_imagen(self, ruta_imagen: Path) -> Tuple[bool, str]:
        """Valida una imagen."""
        try:
            with Image.open(ruta_imagen) as img:
                # Verificar que se puede leer
                img.verify()
            return True, ""
        except Exception as e:
            return False, f"Imagen inválida: {str(e)}"
    
    def _mejorar_contraste(self, imagen: Image.Image, parametros: Dict[str, Any]) -> Image.Image:
        """Mejora el contraste de una imagen."""
        # Implementación básica usando PIL
        from PIL import ImageEnhance
        enhancer = ImageEnhance.Contrast(imagen)
        factor = parametros['factor_contraste']  # Debe estar en parametros
        return enhancer.enhance(factor)
    
    def _reducir_ruido(self, imagen: Image.Image) -> Image.Image:
        """Reduce el ruido de una imagen."""
        # Convertir PIL a OpenCV
        opencv_image = cv2.cvtColor(np.array(imagen), cv2.COLOR_RGB2BGR)
        
        # Aplicar filtro de reducción de ruido
        denoised = cv2.fastNlMeansDenoisingColored(opencv_image, None, 10, 10, 7, 21)
        
        # Convertir de vuelta a PIL
        rgb_image = cv2.cvtColor(denoised, cv2.COLOR_BGR2RGB)
        return Image.fromarray(rgb_image)
    
    def _ecualizar_histograma(self, imagen: Image.Image) -> Image.Image:
        """Ecualiza el histograma de una imagen."""
        # Convertir a array numpy
        img_array = np.array(imagen)
        
        # Ecualizar cada canal
        for i in range(3):  # RGB
            img_array[:, :, i] = cv2.equalizeHist(img_array[:, :, i])
        
        return Image.fromarray(img_array)
    
    def _compose_single_page_image(
        self, 
        imagen: Image.Image, 
        detecciones: List[Any]
    ) -> Image.Image:
        """Compone una imagen de una sola página con detecciones."""
        imagen_resultado = imagen.copy()
        draw = ImageDraw.Draw(imagen_resultado)
        self._dibujar_detecciones_en_imagen(draw, detecciones)
        return imagen_resultado
    
    def _compose_multi_page_image(
        self, 
        lst_imagenes: List[Image.Image],
        dic_detecciones_por_pagina: Dict[int, List[Any]]
    ) -> Image.Image:
        """Compone una imagen de múltiples páginas con detecciones."""
        ancho_max = max(img.width for img in lst_imagenes)
        alto_total = sum(img.height for img in lst_imagenes) + (len(lst_imagenes) - 1) * 20
        
        imagen_resultado = Image.new('RGB', (ancho_max, alto_total), color='white')
        draw = ImageDraw.Draw(imagen_resultado)
        
        y_offset = 0
        for i, imagen in enumerate(lst_imagenes):
            imagen_resultado.paste(imagen, (0, y_offset))
            
            detecciones = dic_detecciones_por_pagina.get(i, [])
            self._dibujar_detecciones_en_imagen(draw, detecciones, y_offset)
            
            if i < len(lst_imagenes) - 1:
                y_offset += imagen.height
                draw.line([(0, y_offset + 10), (ancho_max, y_offset + 10)], fill='gray', width=2)
                y_offset += 20
            else:
                y_offset += imagen.height
        
        return imagen_resultado
    
    def _resize_if_needed(
        self, 
        imagen: Image.Image, 
        max_width: int
    ) -> Image.Image:
        """Redimensiona una imagen si es necesario."""
        if imagen.width <= max_width:
            return imagen
        
        factor_escala = max_width / imagen.width
        nuevo_ancho = max_width
        nuevo_alto = int(imagen.height * factor_escala)
        
        imagen_redimensionada = imagen.resize((nuevo_ancho, nuevo_alto), Image.Resampling.LANCZOS)
        
        return imagen_redimensionada
    
    def _convert_to_rgb_for_jpeg(self, imagen: Image.Image) -> Image.Image:
        """Convierte una imagen a RGB para formato JPEG."""
        if imagen.mode in ("RGB", "L"):
            return imagen
        
        if imagen.mode not in ("RGBA", "LA", "P"):
            return imagen
        
        rgb_imagen = Image.new("RGB", imagen.size, (255, 255, 255))
        if imagen.mode == "P":
            imagen = imagen.convert("RGBA")
        
        mask = imagen.split()[-1] if imagen.mode == "RGBA" else None
        rgb_imagen.paste(imagen, mask=mask)
        
        return rgb_imagen
    
    def _save_image_to_buffer(
        self, 
        imagen: Image.Image,
        formato: str,
        calidad: int,
        optimize: bool,
        config: Dict[str, Any]
    ) -> bytes:
        """Guarda una imagen en un buffer."""
        buffer = io.BytesIO()
        
        if formato.upper() == "JPEG":
            imagen_rgb = self._convert_to_rgb_for_jpeg(imagen)
            imagen_rgb.save(
                buffer, 
                format='JPEG', 
                quality=calidad,
                optimize=optimize,
                progressive=True
            )
        elif formato.upper() == "WEBP":
            imagen.save(buffer, format='WEBP', quality=calidad, optimize=optimize)
        else:  # PNG por defecto
            compress_level = config.get('compress_level', self.obj_configuracion.obj_infraestructura.int_imagen_png_compress_level)
            imagen.save(buffer, format='PNG', optimize=optimize, compress_level=compress_level)
        
        buffer_data = buffer.getvalue()
        buffer.close()
        
        return buffer_data
    
    def _create_error_image(self) -> bytes:
        """Crea una imagen de error."""
        try:
            imagen_vacia = Image.new('RGB', (800, 600), color='white')
            buffer_error = io.BytesIO()
            imagen_vacia.save(buffer_error, format='PNG')
            buffer_data = buffer_error.getvalue()
            
            imagen_vacia.close()
            buffer_error.close()
            
            return buffer_data
        except Exception as nested_error:
            self._logger.error(f"Error creando imagen de error: {str(nested_error)}")
            return b''

    async def add_generar_imagen_con_detecciones(
        self,
        lst_imagenes: List[Image.Image],
        dic_detecciones_por_pagina: Dict[int, List[Any]],
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> bytes:
        """Genera una imagen con detecciones dibujadas."""
        try:
            config = dic_configuracion or {}
            
            # Componer imagen según número de páginas
            if len(lst_imagenes) == 1:
                detecciones = dic_detecciones_por_pagina.get(0, [])
                imagen_resultado = self._compose_single_page_image(lst_imagenes[0], detecciones)
            else:
                imagen_resultado = self._compose_multi_page_image(lst_imagenes, dic_detecciones_por_pagina)
            
            # Optimizar imagen según configuración (desde .env)
            formato = config.get('formato', 'PNG')  # Formato de salida
            calidad = config.get('calidad', 95)  # Calidad JPEG
            max_width = self.obj_configuracion.obj_infraestructura.int_imagen_max_width  # IMAGEN_MAX_WIDTH
            optimize = config.get('optimize', True)  # Optimización
            
            # Aplicar redimensionamiento si es necesario
            imagen_resultado = self._resize_if_needed(imagen_resultado, max_width)
            
            # Convertir a bytes con formato especificado
            buffer_data = self._save_image_to_buffer(imagen_resultado, formato, calidad, optimize, config)
            
            
            return buffer_data
            
        except Exception as e:
            self._logger.error(f"Error generando imagen con detecciones: {str(e)}")
            return self._create_error_image()

    def _generar_color_desde_firma_id(self, str_firma_id: str) -> str:
        """
        Genera un color HEX único y consistente basado en el firma_id.
        Usa hash para asegurar que el mismo firma_id siempre produzca el mismo color.
        
        OPTIMIZADO: Paleta de 20 colores altamente distinguibles con máximo contraste.
        
        Args:
            str_firma_id: Identificador único de la firma
            
        Returns:
            String con color en formato HEX (#RRGGBB)
        """
        # Paleta OPTIMIZADA de 25 colores MÁXIMAMENTE distinguibles
        # SIN BLANCO - Colores vibrantes y muy diferentes entre sí
        colores_predefinidos = [
            '#FF0000',  # Rojo brillante
            '#00FF00',  # Verde brillante
            '#0000FF',  # Azul brillante
            '#FF8000',  # Naranja fuerte
            '#FF00FF',  # Magenta
            '#00FFFF',  # Cyan
            '#FFFF00',  # Amarillo
            '#8000FF',  # Violeta
            '#FF0080',  # Rosa fuerte
            '#00FF80',  # Verde menta
            '#FF4040',  # Rojo coral
            '#40FF40',  # Verde claro
            '#4040FF',  # Azul electrico
            '#FFC000',  # Ámbar
            '#C000FF',  # Púrpura brillante
            '#00C0FF',  # Azul cielo
            '#FF8080',  # Rosa salmón
            '#80FF80',  # Verde pastel
            '#8080FF',  # Azul lavanda
            '#FFA040',  # Naranja suave
            '#A040FF',  # Morado
            '#40FFA0',  # Turquesa
            '#FF40A0',  # Rosa intenso
            '#A0FF40',  # Lima brillante
            '#40A0FF',  # Azul acero
        ]
        
        # Usar hash del firma_id para selección consistente
        # El mismo firma_id SIEMPRE producirá el mismo color
        hash_value = hash(str_firma_id)
        indice = hash_value % len(colores_predefinidos)
        
        color_hex = colores_predefinidos[indice]
        
        self._logger.debug(
            f"Firma {str_firma_id[:12]}... asignada a color {color_hex} (indice {indice})"
        )
        
        return color_hex

    def _extraer_datos_deteccion(
        self, deteccion: Any, indice: int
    ) -> tuple:
        """Extrae coordenadas, confianza y firma_id de una deteccion (objeto o dict)."""
        if hasattr(deteccion, 'flt_x1'):
            x1, y1 = deteccion.flt_x1, deteccion.flt_y1
            x2, y2 = deteccion.flt_x2, deteccion.flt_y2
            confianza = deteccion.flt_confianza
            firma_id = (
                deteccion.str_firma_id
                if hasattr(deteccion, 'str_firma_id') and deteccion.str_firma_id is not None
                else deteccion.str_id
            )
        else:
            bbox = deteccion.get('bbox', [0, 0, 100, 100])
            x1, y1, x2, y2 = bbox
            confianza = deteccion.get('confidence', 0.0)
            firma_id = deteccion.get('str_firma_id') or f'firma_{indice}'
        return x1, y1, x2, y2, confianza, firma_id

    def _dibujar_detecciones_en_imagen(
        self, 
        draw: ImageDraw.ImageDraw, 
        detecciones: List[Any], 
        y_offset: int = 0
    ) -> None:
        """
        Dibuja detecciones en una imagen.
        OPTIMIZADO: Cada firma distinta se dibuja con un color unico basado en su firma_id.
        Las firmas identicas en diferentes paginas tendran el MISMO color.
        """
        try:
            font_size = self.obj_configuracion.obj_ia.int_tamanio_fuente
            grosor_bbox = self.obj_configuracion.obj_ia.int_grosor_bbox
            fuente = FontCacheService.get_font(font_size)
            int_total_detecciones = len(detecciones)
            
            for i, deteccion in enumerate(detecciones):
                x1, y1, x2, y2, confianza, firma_id = self._extraer_datos_deteccion(deteccion, i)
                
                # Ajustar coordenadas Y con el offset
                y1 += y_offset
                y2 += y_offset
                
                # Color unico basado en firma_id (consistente entre paginas)
                color = self._generar_color_desde_firma_id(firma_id)
                
                # Si el color es blanco, usar borde negro adicional para visibilidad
                if color == '#FFFFFF':
                    draw.rectangle([(x1-3, y1-3), (x2+3, y2+3)], outline='black', width=2)
                
                # Dibujar rectangulo con grosor desde .env
                draw.rectangle([(x1, y1), (x2, y2)], outline=color, width=grosor_bbox)
                
                # Texto con ID acortado
                firma_id_corto = firma_id[:12] if len(firma_id) > 12 else firma_id
                texto = f"ID:{firma_id_corto} | {confianza:.1%}"
                
                # Posicionar texto debajo del rectangulo
                text_y = y2 + 20
                text_x = x1
                
                # Crear cuadro de texto GRANDE con tamano FIJO
                ancho_cuadro = 800
                alto_cuadro = 90
                
                draw.rectangle(
                    [(text_x, text_y),
                     (text_x + ancho_cuadro, text_y + alto_cuadro)],
                    fill="black"
                )
                
                # Dibujar texto GRANDE en amarillo
                draw.text(
                    (text_x + 10, text_y + 10),  # Padding interno de 10px
                    texto,
                    fill='yellow',
                    font=fuente
                )
                
                self._logger.debug(
                    f"Detección {i+1}/{int_total_detecciones}: "
                    f"Firma {firma_id} en ({x1:.0f},{y1:.0f})-({x2:.0f},{y2:.0f}) "
                    f"con color {color}"
                )
                
        except Exception as e:
            self._logger.warning(f"Error dibujando detección: {str(e)}", exc_info=True)
    
    def get_configuracion_predeterminada(self) -> Dict[str, Any]:
        """Retorna la configuración predeterminada."""
        # Obtener valores OBLIGATORIOS desde .env (sin fallback)
        grosor_bbox = self.obj_configuracion.obj_ia.int_grosor_bbox
        tamanio_fuente = self.obj_configuracion.obj_ia.int_tamanio_fuente
        
        return {
            'int_dpi': 200,
            'str_formato_salida': 'JPEG',
            'int_calidad_jpeg': 95,
            CONFIG_KEY_TAMANIO_MAX: (2048, 2048),
            'tuple_color_bbox': (255, 0, 0),
            'int_grosor_bbox': grosor_bbox,  # Desde .env
            CONFIG_KEY_TAMANIO_FUENTE: tamanio_fuente,  # Desde .env
            'bln_ecualizar_histograma': True,
            'flt_factor_nitidez': 1.2,
            'flt_factor_contraste': 1.1,
            'int_blur_kernel': 3,
            'flt_threshold_binarizacion': 0.5
        }
    
    def add_liberar_recursos(self) -> None:
        """Libera recursos del procesador (ThreadPoolExecutor)."""
        try:
            if hasattr(self, '_executor'):
                self._executor.shutdown(wait=False)
                self._logger.debug("ProcesadorDocumentosPDF: ThreadPoolExecutor liberado")
        except Exception:
            pass

    def __del__(self):
        """Destructor de la clase (fallback)."""
        self.add_liberar_recursos()

ProcesadorDocumentosPDFML = ProcesadorDocumentosPDF
