from abc import ABC, abstractmethod
from typing import Any, Dict, TypeVar
from datetime import datetime

T = TypeVar('T')

class ILogsService(ABC):
    """Define el contrato para servicios de logging externo.

    Establece los metodos necesarios para el envio de logs a servicios externos.
    """

    @abstractmethod
    async def add_save_header_logs(
        self,
        obj_transaction: Any,
        str_operacion: str,
        str_metodo: str,
        str_clase: str
    ) -> None:
        """Guarda un log de entrada (solicitud).

        Args:
            obj_transaction (Any): Objeto de transaccion (Header o Command).
            str_operacion (str): Nombre de la operacion (ej: DETECCION_FIRMA_MANUSCRITA).
            str_metodo (str): Nombre del metodo que ejecuta.
            str_clase (str): Nombre de la clase.
        """
        pass

    @abstractmethod
    async def add_save_response_logs(
        self,
        obj_transaction: Any,
        str_operacion: str,
        str_metodo: str,
        str_clase: str
    ) -> None:
        """Guarda un log de salida (respuesta).

        Args:
            obj_transaction (Any): Objeto de transaccion (ResComun o Response).
            str_operacion (str): Nombre de la operacion.
            str_metodo (str): Nombre del metodo.
            str_clase (str): Nombre de la clase.
        """
        pass

    @abstractmethod
    async def add_save_exception_logs(
        self,
        obj_transaction: Any,
        str_operacion: str,
        str_metodo: str,
        str_clase: str,
        obj_error: Exception
    ) -> None:
        """Guarda un log de excepcion.

        Args:
            obj_transaction (Any): Objeto de transaccion.
            str_operacion (str): Nombre de la operacion.
            str_metodo (str): Nombre del metodo.
            str_clase (str): Nombre de la clase.
            obj_error (Exception): Excepcion capturada.
        """
        pass

    @abstractmethod
    async def add_save_http_error_logs(
        self,
        obj_transaction: Any,
        obj_error: Exception,
        str_metodo: str,
        str_clase: str
    ) -> None:
        """Guarda un log de error HTTP.

        Args:
            obj_transaction (Any): Objeto de transaccion.
            obj_error (Exception): Excepcion HTTP.
            str_metodo (str): Nombre del metodo.
            str_clase (str): Nombre de la clase.
        """
        pass

    @abstractmethod
    async def add_save_excepcion_database(
        self,
        obj_transaction: Any,
        obj_error: Exception,
        str_metodo: str,
        str_clase: str
    ) -> None:
        """Guarda un log de error de base de datos.

        Args:
            obj_transaction (Any): Objeto de transaccion.
            obj_error (Exception): Excepcion de base de datos.
            str_metodo (str): Nombre del metodo.
            str_clase (str): Nombre de la clase.
        """
        pass
