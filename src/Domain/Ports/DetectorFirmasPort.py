from __future__ import annotations
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional, Tuple
from pathlib import Path
from src.Domain.Entities.DocumentoIA import DocumentoIA
from src.Domain.Entities.DeteccionFirma import DeteccionFirma

class IDetectorFirmas(ABC):
    """Define el contrato para detectores de firmas manuscritas.

    Establece las operaciones necesarias para la deteccion de firmas usando modelos de inteligencia artificial.
    """

    @abstractmethod
    async def add_inicializar_modelo(
        self,
        str_ruta_modelo: str,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> None:
        """Inicializa el modelo de deteccion de firmas.

        Args:
            str_ruta_modelo (str): Ruta del archivo del modelo de IA.
            dic_configuracion (Dict[str, Any], opcional): Parametros de configuracion del modelo.
        """
        pass

    @abstractmethod
    async def add_detectar_firmas_imagen(
        self,
        str_ruta_imagen: str,
        flt_umbral_confianza: float = 0.5,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """Detecta firmas manuscritas en una imagen.

        Args:
            str_ruta_imagen (str): Ruta de la imagen a analizar.
            flt_umbral_confianza (float, opcional): Confianza minima para considerar una deteccion.
            dic_configuracion (Dict[str, Any], opcional): Configuracion adicional para la deteccion.

        Returns:
            List[Dict[str, Any]]: Lista de detecciones con coordenadas y metricas.
        """
        pass

    @abstractmethod
    async def add_detectar_firmas_documento(
        self,
        documento: DocumentoIA,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> List[DeteccionFirma]:
        """Detecta firmas manuscritas en un documento completo.

        Args:
            documento (DocumentoIA): Entidad de documento a procesar.
            dic_configuracion (Dict[str, Any], opcional): Configuracion especifica para el documento.

        Returns:
            List[DeteccionFirma]: Lista de detecciones encontradas.
        """
        pass

    @abstractmethod
    async def add_procesar_lote_imagenes(
        self,
        lst_rutas_imagenes: List[str],
        flt_umbral_confianza: float = 0.5,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> List[List[Dict[str, Any]]]:
        """Procesa multiples imagenes en lote para optimizar rendimiento.

        Args:
            lst_rutas_imagenes (List[str]): Lista de rutas de imagenes a procesar.
            flt_umbral_confianza (float, opcional): Confianza minima para las detecciones.
            dic_configuracion (Dict[str, Any], opcional): Configuracion comun para todas las imagenes.

        Returns:
            List[List[Dict[str, Any]]]: Lista de detecciones por cada imagen procesada.
        """
        pass

    @abstractmethod
    def get_informacion_modelo(self) -> Dict[str, Any]:
        """Obtiene metadatos e informacion del modelo actualmente cargado.

        Returns:
            Dict[str, Any]: Informacion del modelo (nombre, version, clases, etc.).
        """
        pass

    @abstractmethod
    def get_esta_inicializado(self) -> bool:
        """Verifica si el modelo esta cargado y listo para procesar.

        Returns:
            bool: True si el modelo esta inicializado correctamente.
        """
        pass

    @abstractmethod
    def get_clases_soportadas(self) -> List[str]:
        """Obtiene las clases de objetos que puede detectar el modelo.

        Returns:
            List[str]: Lista de nombres de clases que puede identificar.
        """
        pass

    @abstractmethod
    async def add_validar_imagen(self, str_ruta_imagen: str) -> Tuple[bool, str]:
        """Valida si una imagen es procesable por el modelo actual.

        Args:
            str_ruta_imagen (str): Ruta de la imagen a validar.

        Returns:
            Tuple[bool, str]: Resultado de validacion y mensaje de error si aplica.
        """
        pass

    @abstractmethod
    async def add_liberar_recursos(self) -> None:
        """Libera los recursos computacionales del modelo (memoria GPU, cache, etc.)."""
        pass

    @abstractmethod
    def get_metricas_rendimiento(self) -> Dict[str, Any]:
        """Obtiene metricas de rendimiento del modelo actual.

        Returns:
            Dict[str, Any]: Estadisticas de uso y rendimiento.
        """
        pass
