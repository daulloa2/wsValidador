from __future__ import annotations
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional, Tuple, Union
from pathlib import Path
from PIL import Image
from src.Domain.Entities.DocumentoIA import DocumentoIA, TipoDocumento
class IProcesadorDocumentos(ABC):
    """Define el contrato para procesar documentos.

    Proporciona metodos para convertir, extraer, validar y optimizar documentos.
    """

    @abstractmethod
    async def add_convertir_a_imagenes(
        self,
        str_ruta_documento: str,
        tipo_documento: TipoDocumento,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> List[Image.Image]:
        """Convierte un documento en una lista de imagenes.

        Args:
            str_ruta_documento (str): Ruta del documento a convertir.
            tipo_documento (TipoDocumento): Tipo del documento.
            dic_configuracion (Dict[str, Any], opcional): Configuracion adicional.

        Returns:
            List[Image.Image]: Lista de imagenes generadas.
        """
        pass

    @abstractmethod
    async def add_extraer_pagina(
        self,
        str_ruta_documento: str,
        int_numero_pagina: int,
        tipo_documento: TipoDocumento,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> Image.Image:
        """Extrae una pagina especifica de un documento.

        Args:
            str_ruta_documento (str): Ruta del documento.
            int_numero_pagina (int): Numero de la pagina a extraer.
            tipo_documento (TipoDocumento): Tipo del documento.
            dic_configuracion (Dict[str, Any], opcional): Configuracion adicional.

        Returns:
            Image.Image: Imagen de la pagina extraida.
        """
        pass

    @abstractmethod
    async def add_obtener_metadatos_documento(
        self,
        str_ruta_documento: str,
        tipo_documento: TipoDocumento
    ) -> Dict[str, Any]:
        """Obtiene los metadatos de un documento.

        Args:
            str_ruta_documento (str): Ruta del documento.
            tipo_documento (TipoDocumento): Tipo del documento.

        Returns:
            Dict[str, Any]: Metadatos del documento.
        """
        pass

    @abstractmethod
    async def add_validar_documento(
        self,
        str_ruta_documento: str,
        tipo_documento: TipoDocumento
    ) -> Tuple[bool, str]:
        """Valida un documento segun su tipo.

        Args:
            str_ruta_documento (str): Ruta del documento.
            tipo_documento (TipoDocumento): Tipo del documento.

        Returns:
            Tuple[bool, str]: Resultado de la validacion y mensaje asociado.
        """
        pass

    @abstractmethod
    async def add_optimizar_imagen_para_ia(
        self,
        imagen: Image.Image,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> Image.Image:
        """Optimiza una imagen para su uso en IA.

        Args:
            imagen (Image.Image): Imagen a optimizar.
            dic_configuracion (Dict[str, Any], opcional): Configuracion adicional.

        Returns:
            Image.Image: Imagen optimizada.
        """
        pass

    @abstractmethod
    async def add_guardar_imagen_con_detecciones(
        self,
        imagen: Image.Image,
        lst_detecciones: List[Dict[str, Any]],
        str_ruta_salida: str,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> str:
        """Guarda una imagen con detecciones superpuestas.

        Args:
            imagen (Image.Image): Imagen base.
            lst_detecciones (List[Dict[str, Any]]): Lista de detecciones a superponer.
            str_ruta_salida (str): Ruta donde guardar la imagen.
            dic_configuracion (Dict[str, Any], opcional): Configuracion adicional.

        Returns:
            str: Ruta de la imagen guardada.
        """
        pass

    @abstractmethod
    def get_formatos_soportados(self) -> List[TipoDocumento]:
        """Obtiene los formatos de documentos soportados.

        Returns:
            List[TipoDocumento]: Lista de formatos soportados.
        """
        pass

    @abstractmethod
    def get_int_tamano_maximo_archivo(self) -> int:
        """Obtiene el tamano maximo permitido para un archivo.

        Returns:
            int: Tamano maximo en bytes.
        """
        pass

    @abstractmethod
    async def add_crear_thumbnail(
        self,
        imagen: Image.Image,
        tuple_tamano: Tuple[int, int] = (300, 300)
    ) -> Image.Image:
        """Crea un thumbnail de una imagen.

        Args:
            imagen (Image.Image): Imagen base.
            tuple_tamano (Tuple[int, int], opcional): Tamano del thumbnail. Por defecto (300, 300).

        Returns:
            Image.Image: Thumbnail generado.
        """
        pass

    @abstractmethod
    async def add_aplicar_preprocesamiento(
        self,
        imagen: Image.Image,
        lst_operaciones: List[str],
        dic_parametros: Optional[Dict[str, Any]] = None
    ) -> Image.Image:
        """Aplica preprocesamiento a una imagen.

        Args:
            imagen (Image.Image): Imagen a procesar.
            lst_operaciones (List[str]): Operaciones a aplicar.
            dic_parametros (Dict[str, Any], opcional): Parametros adicionales.

        Returns:
            Image.Image: Imagen procesada.
        """
        pass

    @abstractmethod
    def get_configuracion_predeterminada(self) -> Dict[str, Any]:
        """Obtiene la configuracion predeterminada del procesador.

        Returns:
            Dict[str, Any]: Configuracion predeterminada.
        """
        pass

    @abstractmethod
    async def add_generar_imagen_con_detecciones(
        self,
        lst_imagenes: List[Image.Image],
        dic_detecciones_por_pagina: Dict[int, List[Dict[str, Any]]],
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> bytes:
        """Genera una imagen con detecciones superpuestas.

        Args:
            lst_imagenes (List[Image.Image]): Lista de imagenes base.
            dic_detecciones_por_pagina (Dict[int, List[Dict[str, Any]]]): Detecciones por pagina.
            dic_configuracion (Dict[str, Any], opcional): Configuracion adicional.

        Returns:
            bytes: Imagen generada en formato binario.
        """
        pass
