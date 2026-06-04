from __future__ import annotations
from functools import lru_cache
from typing import Tuple, TYPE_CHECKING, Any

from src.Application.Common.Config.ApplicationConfiguration import ConfiguracionNegocio

if TYPE_CHECKING:
    from src.Infrastructure.Config import ConfiguracionApp, ConfiguracionIA, ConfiguracionCors, ConfiguracionSeguridad


class ConfiguracionSistema:
    """
    Agregado que combina todas las configuraciones del sistema.

    Proporciona acceso unificado a los parametros de configuracion de negocio, infraestructura, seguridad, IA y CORS.

    Args:
        negocio (ConfiguracionNegocio): Configuracion de negocio.
        cors: Configuracion de CORS.
        infraestructura: Configuracion de infraestructura.
        ia: Configuracion de inteligencia artificial.
        seguridad: Configuracion de seguridad.
    """

    def __init__(
        self,
        negocio: ConfiguracionNegocio,
        cors: ConfiguracionCors,
        infraestructura: ConfiguracionApp,
        ia: ConfiguracionIA,
        seguridad: ConfiguracionSeguridad
    ):
        """
        Inicializa el agregado con las configuraciones proporcionadas.

        Args:
            negocio (ConfiguracionNegocio): Configuracion de negocio.
            cors (ConfiguracionCors): Configuracion de CORS.
            infraestructura (ConfiguracionApp): Configuracion de infraestructura.
            ia (ConfiguracionIA): Configuracion de inteligencia artificial.
            seguridad (ConfiguracionSeguridad): Configuracion de seguridad.
        """
        self.obj_negocio = negocio
        self.obj_cors = cors
        self.obj_infraestructura = infraestructura
        self.obj_ia = ia
        self.obj_seguridad = seguridad

    @property
    def get_str_name(self) -> str:
        """
        Retorna el nombre de la aplicacion.

        Returns:
            str: Nombre de la aplicacion.
        """
        return self.obj_negocio.str_name

    @property
    def get_str_version(self) -> str:
        """
        Retorna la version de la aplicacion.

        Returns:
            str: Version de la aplicacion.
        """
        return self.obj_negocio.str_version

    @property
    def get_bln_debug(self) -> bool:
        """
        Indica si la aplicacion esta en modo debug.

        Returns:
            bool: True si esta en modo debug, de lo contrario False.
        """
        return self.obj_infraestructura.bln_debug

    @property
    def get_str_host(self) -> str:
        """
        Retorna el host de la aplicacion.

        Returns:
            str: Host de la aplicacion.
        """
        return self.obj_infraestructura.str_host

    @property
    def get_int_port(self) -> int:
        """
        Retorna el puerto de la aplicacion.

        Returns:
            int: Puerto de la aplicacion.
        """
        return self.obj_infraestructura.int_port

    @property
    def get_str_api_prefix(self) -> str:
        """
        Retorna el prefijo de la API.

        Returns:
            str: Prefijo de la API.
        """
        return self.obj_negocio.get_str_api_prefix

    @property
    def get_str_environment(self) -> str:
        """
        Retorna el entorno de ejecucion.

        Returns:
            str: Entorno de ejecucion.
        """
        return self.obj_infraestructura.str_environment

    def get_str_cors_origins_para_environment(self) -> list:
        """
        Retorna los origenes CORS segun el entorno.

        Returns:
            list: Lista de origenes permitidos para CORS.
        """
        if self.obj_infraestructura.get_bln_es_desarrollo:
            return self.obj_cors.lst_str_allowed_origins_development
        else:
            return self.obj_cors.lst_str_allowed_origins_production

    @property
    def get_bln_es_desarrollo(self) -> bool:
        """
        Indica si el entorno es desarrollo.

        Returns:
            bool: True si el entorno es desarrollo, de lo contrario False.
        """
        return self.obj_infraestructura.get_bln_es_desarrollo

    @property
    def get_bln_es_produccion(self) -> bool:
        """
        Indica si el entorno es produccion.

        Returns:
            bool: True si el entorno es produccion, de lo contrario False.
        """
        return self.obj_infraestructura.get_bln_es_produccion

    # Propiedades delegadas para compatibilidad (acceso directo)
    @property
    def str_imagen_output_format(self) -> str:
        """
        Retorna el formato de salida de las imagenes.

        Returns:
            str: Formato de salida de las imagenes.
        """
        return self.obj_infraestructura.str_imagen_output_format

    @property
    def int_imagen_max_width(self) -> int:
        """
        Retorna el ancho maximo permitido para imagenes.

        Returns:
            int: Ancho maximo de las imagenes.
        """
        return self.obj_infraestructura.int_imagen_max_width

    @property
    def int_imagen_jpeg_quality(self) -> int:
        """
        Retorna la calidad JPEG configurada para las imagenes.

        Returns:
            int: Calidad JPEG de las imagenes.
        """
        return self.obj_infraestructura.int_imagen_jpeg_quality

    @property
    def bln_imagen_optimize(self) -> bool:
        """
        Indica si las imagenes deben optimizarse.

        Returns:
            bool: True si las imagenes se optimizan, de lo contrario False.
        """
        return self.obj_infraestructura.bln_imagen_optimize

    @property
    def int_imagen_png_compress_level(self) -> int:
        """
        Retorna el nivel de compresion PNG configurado.

        Returns:
            int: Nivel de compresion PNG.
        """
        return self.obj_infraestructura.int_imagen_png_compress_level


@lru_cache()
def get_obtener_configuraciones() -> Tuple:
    """
    Obtiene todas las configuraciones del sistema.

    Returns:
        tuple: Tupla con todas las configuraciones (negocio, cors, infraestructura, ia, seguridad).
    """
    from src.Infrastructure.Config import ConfiguracionApp, ConfiguracionIA, ConfiguracionCors, ConfiguracionSeguridad
    return (
        ConfiguracionNegocio(),
        ConfiguracionCors(),
        ConfiguracionApp(),
        ConfiguracionIA(),
        ConfiguracionSeguridad()
    )


@lru_cache()
def get_obtener_configuracion_sistema() -> ConfiguracionSistema:
    """
    Obtiene la configuracion completa del sistema (cached).

    Returns:
        ConfiguracionSistema: Configuracion agregada del sistema.
    """
    negocio, cors, infraestructura, ia, seguridad = get_obtener_configuraciones()
    return ConfiguracionSistema(negocio, cors, infraestructura, ia, seguridad)


@lru_cache()
def get_obtener_configuracion_negocio() -> ConfiguracionNegocio:
    """
    Obtiene solo la configuracion de negocio.

    Returns:
        ConfiguracionNegocio: Configuracion de negocio.
    """
    return ConfiguracionNegocio()


@lru_cache()
def get_obtener_configuracion_infraestructura():
    """
    Obtiene solo la configuracion de infraestructura.

    Returns:
        ConfiguracionApp: Configuracion de infraestructura.
    """
    from src.Infrastructure.Config import ConfiguracionApp
    return ConfiguracionApp()


@lru_cache()
def get_obtener_configuracion_ia():
    """
    Obtiene solo la configuracion de inteligencia artificial.

    Returns:
        ConfiguracionIA: Configuracion de IA.
    """
    from src.Infrastructure.Config import ConfiguracionIA
    return ConfiguracionIA()


@lru_cache()
def get_obtener_configuracion_seguridad():
    """
    Obtiene solo la configuracion de seguridad.

    Returns:
        ConfiguracionSeguridad: Configuracion de seguridad.
    """
    from src.Infrastructure.Config import ConfiguracionSeguridad
    return ConfiguracionSeguridad()


@lru_cache()
def get_obtener_configuracion_cors():
    """
    Obtiene solo la configuracion de CORS.

    Returns:
        ConfiguracionCors: Configuracion de CORS.
    """
    from src.Infrastructure.Config import ConfiguracionCors
    return ConfiguracionCors()
