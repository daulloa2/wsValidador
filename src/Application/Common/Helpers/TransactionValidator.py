from typing import Any, Optional, Dict
import logging
from src.Application.Common.ISO20022 import ResComun
from src.Application.Common.Helpers.ResponseHelper import ResponseHelper
from src.Domain.Ports.ILogsService import ILogsService
class TransactionValidator:
    """
    Validador de respuestas de transacciones de persistencia.

    Provee metodos para validar si las respuestas de transacciones son validas, establecer errores y loguear los resultados de validacion.
    """

    @staticmethod
    async def add_validar_transaccion(
        obj_respuesta_dat: Any,
        obj_response: ResComun,
        obj_config: Optional[Any] = None,
        obj_logs_service: Optional[ILogsService] = None,
        str_operacion: str = "TRANSACTION",
        str_metodo: str = "add_validar_transaccion",
        str_clase: str = "TransactionValidator"
    ) -> bool:
        """
        Valida si una respuesta de transaccion de persistencia es valida.

        Args:
            obj_respuesta_dat (Any): Respuesta de la capa de datos (DAT).
            obj_response (ResComun): Objeto de respuesta ISO20022 a llenar con error si falla la validacion.
            obj_config (Any, optional): Configuracion del sistema.
            obj_logs_service (ILogsService, optional): Servicio de logs.
            str_operacion (str): Nombre de la operacion para logs.
            str_metodo (str): Nombre del metodo para logs.
            str_clase (str): Nombre de la clase para logs.

        Returns:
            bool: True si la validacion es exitosa, False en caso contrario.
        """
        try:
            if obj_respuesta_dat is None:
                await TransactionValidator._add_establecer_error_validacion(
                    obj_response=obj_response,
                    str_codigo="500",
                    str_mensaje="Respuesta de transaccion es nula",
                    obj_config=obj_config,
                    obj_logs_service=obj_logs_service,
                    str_operacion=str_operacion,
                    str_metodo=str_metodo,
                    str_clase=str_clase
                )
                return False

            if hasattr(obj_respuesta_dat, 'str_codigo_respuesta'):
                str_codigo = getattr(obj_respuesta_dat, 'str_codigo_respuesta', None)
                if str_codigo not in ["00", "0", "200", "OK"]:
                    str_mensaje = getattr(obj_respuesta_dat, 'str_mensaje', "Error en transaccion")
                    await TransactionValidator._add_establecer_error_validacion(
                        obj_response=obj_response,
                        str_codigo=str_codigo or "500",
                        str_mensaje=str_mensaje,
                        obj_config=obj_config,
                        obj_logs_service=obj_logs_service,
                        str_operacion=str_operacion,
                        str_metodo=str_metodo,
                        str_clase=str_clase
                    )
                    return False

            if hasattr(obj_respuesta_dat, 'bln_exitoso'):
                bln_exitoso = getattr(obj_respuesta_dat, 'bln_exitoso', False)
                if not bln_exitoso:
                    str_mensaje = getattr(obj_respuesta_dat, 'str_mensaje', "Transaccion no exitosa")
                    await TransactionValidator._add_establecer_error_validacion(
                        obj_response=obj_response,
                        str_codigo="500",
                        str_mensaje=str_mensaje,
                        obj_config=obj_config,
                        obj_logs_service=obj_logs_service,
                        str_operacion=str_operacion,
                        str_metodo=str_metodo,
                        str_clase=str_clase
                    )
                    return False

            if hasattr(obj_respuesta_dat, 'lst_datos'):
                lst_datos = getattr(obj_respuesta_dat, 'lst_datos', [])
                if lst_datos is None:
                    logging.warning("Transaccion exitosa pero sin datos")

            return True

        except Exception as ex:
            logging.error(f"TransactionValidator.add_validar_transaccion ERROR: {str(ex)}")
            await TransactionValidator._add_establecer_error_validacion(
                obj_response=obj_response,
                str_codigo="500",
                str_mensaje=f"Error validando transaccion: {str(ex)}",
                obj_config=obj_config,
                obj_logs_service=obj_logs_service,
                str_operacion=str_operacion,
                str_metodo=str_metodo,
                str_clase=str_clase
            )
            return False

    @staticmethod
    async def _add_establecer_error_validacion(
        obj_response: ResComun,
        str_codigo: str,
        str_mensaje: str,
        obj_config: Optional[Any],
        obj_logs_service: Optional[ILogsService],
        str_operacion: str,
        str_metodo: str,
        str_clase: str
    ) -> None:
        """
        Establece un error de validacion en el objeto response y lo registra en logs.

        Args:
            obj_response (ResComun): Objeto de respuesta a modificar.
            str_codigo (str): Codigo de error.
            str_mensaje (str): Mensaje de error.
            obj_config (Any): Configuracion del sistema.
            obj_logs_service (ILogsService, optional): Servicio de logs.
            str_operacion (str): Nombre de la operacion para logs.
            str_metodo (str): Nombre del metodo para logs.
            str_clase (str): Nombre de la clase para logs.
        """
        try:
            await ResponseHelper.add_establecer_respuesta_error(
                response=obj_response,
                str_codigo=str_codigo,
                str_mensaje=str_mensaje,
                obj_config=obj_config
            )

            if obj_logs_service:
                try:
                    obj_error = Exception(f"Validacion fallida: {str_mensaje}")
                    await obj_logs_service.add_save_exception_logs(
                        obj_transaction=obj_response,
                        str_operacion=str_operacion,
                        str_metodo=str_metodo,
                        str_clase=str_clase,
                        obj_error=obj_error
                    )
                except Exception:
                    pass

        except Exception as ex:
            logging.error(f"TransactionValidator._add_establecer_error_validacion ERROR: {str(ex)}")

    @staticmethod
    def get_validar_respuesta_tiene_datos(
        obj_respuesta_dat: Any,
        str_campo_datos: str = "lst_datos"
    ) -> bool:
        """
        Valida si una respuesta contiene datos en el campo especificado.

        Args:
            obj_respuesta_dat (Any): Respuesta de la capa de datos.
            str_campo_datos (str): Nombre del campo de datos (por defecto "lst_datos").

        Returns:
            bool: True si contiene datos, False en caso contrario.
        """
        try:
            if hasattr(obj_respuesta_dat, str_campo_datos):
                lst_datos = getattr(obj_respuesta_dat, str_campo_datos, None)
                if lst_datos is not None and len(lst_datos) > 0:
                    return True
            return False
        except Exception:
            return False
