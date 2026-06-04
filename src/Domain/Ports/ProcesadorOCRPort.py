from __future__ import annotations
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional, Tuple
from PIL import Image

class IProcesadorOCR(ABC):
    """
    Define el contrato para procesar documentos con OCR.
    
    Proporciona metodos para extraer texto de documentos e imagenes,
    validar calidad de OCR, procesar resultados y precargar modelos.
    """
    
    @abstractmethod
    async def add_precargar_modelo(self) -> None:
        """
        Precarga el modelo OCR ejecutando una inferencia dummy.
        
        Fuerza la inicializacion del modelo al arrancar la aplicacion,
        evitando la demora en el primer request real.
        
        Raises:
            Exception: Si ocurre un error durante la precarga del modelo.
        """
        pass
    
    @abstractmethod
    async def add_extraer_texto_documento(
        self,
        str_ruta_documento: str,
        str_tipo_documento: str,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Extrae texto de un documento usando OCR.
        
        Args:
            str_ruta_documento: Ruta del documento a procesar
            str_tipo_documento: Tipo de documento (PDF, JPEG, PNG, etc.)
            dic_configuracion: Configuracion adicional para el OCR
            
        Returns:
            Dict con resultados del OCR:
                - str_texto_completo: Texto extraido completo
                - lst_texto_por_pagina: Lista de texto por pagina
                - lst_detecciones: Lista de detecciones individuales con coordenadas
                - dic_metadatos: Metadatos del procesamiento (tiempo, confianza promedio, etc.)
        """
        pass
    
    @abstractmethod
    async def add_extraer_texto_imagen(
        self,
        obj_imagen: Image.Image,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Extrae texto de una imagen usando OCR.
        
        Args:
            obj_imagen: Imagen PIL a procesar
            dic_configuracion: Configuracion adicional para el OCR
            
        Returns:
            Dict con resultados del OCR similar a add_extraer_texto_documento
        """
        pass
    
    @abstractmethod
    async def add_validar_calidad_ocr(
        self,
        dic_resultado_ocr: Dict[str, Any],
        flt_umbral_confianza_ocr: float = 0.4
    ) -> Tuple[bool, str, float]:
        """
        Valida la calidad del resultado OCR.
        
        Args:
            dic_resultado_ocr: Resultado del OCR a validar
            flt_umbral_confianza_ocr: Umbral minimo de confianza para detecciones OCR (0.0-1.0)
            
        Returns:
            Tupla con:
                - bool: True si la calidad es aceptable
                - str: Mensaje descriptivo
                - float: Confianza promedio calculada
        """
        pass
    
    @abstractmethod
    async def add_procesar_documento_completo(
        self,
        str_ruta_documento: str,
        str_tipo_documento: str,
        flt_umbral_confianza_ocr: float = 0.4,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Procesa un documento completo con OCR y validaciones.
        
        Args:
            str_ruta_documento: Ruta del documento
            str_tipo_documento: Tipo de documento
            flt_umbral_confianza_ocr: Umbral minimo de confianza para detecciones OCR (0.0-1.0)
            dic_configuracion: Configuracion adicional
            
        Returns:
            Dict con procesamiento completo:
                - bln_exito: Si el procesamiento fue exitoso
                - str_texto_completo: Texto extraido
                - lst_texto_por_pagina: Texto por pagina
                - lst_detecciones: Detecciones con coordenadas y confianza
                - dic_metricas: Metricas de calidad y rendimiento
                - dic_validacion: Resultado de validaciones
        """
        pass
    
    @abstractmethod
    async def add_normalizar_texto(
        self,
        str_texto: str,
        bln_remover_espacios_extra: bool = True
    ) -> str:
        """
        Normaliza texto extraido por OCR (limpieza de espacios).
        
        La normalización de acentos se realiza con normalizar_texto_espanol()
        en el pipeline de ProcesamientoOCRService.
        
        Args:
            str_texto: Texto a normalizar
            bln_remover_espacios_extra: Si remover espacios multiples
            
        Returns:
            Texto normalizado
        """
        pass
