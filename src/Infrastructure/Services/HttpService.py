
"""
Servicio HTTP generico para comunicacion con APIs externas.

Este modulo proporciona un servicio para realizar solicitudes HTTP asincronas, con soporte para reintentos, manejo de headers, timeouts y logging opcional.
"""

import asyncio
import json
import logging
from typing import Any, Optional, Dict
import httpx

from ...Domain.Ports.HttpServicePort import IHttpService, SolicitudServicio

_background_tasks: set = set()


class HttpService(IHttpService):
    """
    Servicio HTTP generico para comunicacion con APIs externas.

    Soporta metodos HTTP comunes, manejo de headers, configuracion de timeouts, reintentos automaticos y logging opcional de solicitudes y respuestas.
    """

    def __init__(
        self,
        int_timeout_default: int = 30,
        int_max_reintentos: int = 3,
        bln_habilitar_logs: bool = True
    ):
        """
        Inicializa el servicio HTTP con configuraciones predeterminadas.

        Args:
            int_timeout_default (int): Timeout por defecto en segundos.
            int_max_reintentos (int): Numero maximo de reintentos permitidos.
            bln_habilitar_logs (bool): Indica si se habilita el logging.
        """
        self.int_timeout_default = int_timeout_default
        self.int_max_reintentos = int_max_reintentos
        self.bln_habilitar_logs = bln_habilitar_logs
        self._client: Optional[httpx.AsyncClient] = None

    def _get_obtener_cliente(self) -> httpx.AsyncClient:
        """
        Obtiene un cliente HTTP reutilizable con configuracion predeterminada.

        Returns:
            httpx.AsyncClient: Cliente HTTP configurado.
        """
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.int_timeout_default),
                follow_redirects=True,
                verify=True
            )
        return self._client

    def _prepare_headers(self, obj_solicitud: SolicitudServicio) -> dict:
        """
        Prepara los headers para la solicitud HTTP.

        Args:
            obj_solicitud (SolicitudServicio): Objeto con los datos de la solicitud.

        Returns:
            dict: Diccionario con los headers configurados.
        """
        return {
            "Content-Type": "application/json",
            "Accept": "application/json",
            **obj_solicitud.dic_headers_adicionales
        }

    def _prepare_body(self, obj_solicitud: SolicitudServicio) -> Optional[str]:
        """
        Prepara el cuerpo de la solicitud HTTP.

        Args:
            obj_solicitud (SolicitudServicio): Objeto con los datos de la solicitud.

        Returns:
            Optional[str]: Cuerpo de la solicitud en formato JSON o None.
        """
        if obj_solicitud.obj_solicitud is None:
            return None

        if isinstance(obj_solicitud.obj_solicitud, (dict, list)):
            return json.dumps(obj_solicitud.obj_solicitud)

        if isinstance(obj_solicitud.obj_solicitud, str):
            return obj_solicitud.obj_solicitud

        if hasattr(obj_solicitud.obj_solicitud, '__dict__'):
            return json.dumps(obj_solicitud.obj_solicitud.__dict__)

        return None

    async def _execute_http_request(
        self,
        cliente: httpx.AsyncClient,
        obj_solicitud: SolicitudServicio,
        dic_headers: dict,
        str_json_body: str
    ) -> httpx.Response:
        """
        Ejecuta la solicitud HTTP segun el metodo especificado.

        Args:
            cliente (httpx.AsyncClient): Cliente HTTP configurado.
            obj_solicitud (SolicitudServicio): Objeto con los datos de la solicitud.
            dic_headers (dict): Headers configurados para la solicitud.
            str_json_body (str): Cuerpo de la solicitud en formato JSON.

        Returns:
            httpx.Response: Respuesta HTTP obtenida.

        Raises:
            ValueError: Si el metodo HTTP no es soportado.
        """
        metodo = obj_solicitud.str_tipo_metodo
        url = obj_solicitud.str_url_servicio
        timeout = obj_solicitud.int_timeout_segundos

        if metodo == "GET":
            return await cliente.get(url, headers=dic_headers, timeout=timeout)
        if metodo == "POST":
            return await cliente.post(url, headers=dic_headers, content=str_json_body, timeout=timeout)
        if metodo == "PUT":
            return await cliente.put(url, headers=dic_headers, content=str_json_body, timeout=timeout)
        if metodo == "DELETE":
            return await cliente.delete(url, headers=dic_headers, timeout=timeout)
        if metodo == "PATCH":
            return await cliente.patch(url, headers=dic_headers, content=str_json_body, timeout=timeout)

        raise ValueError(f"Metodo HTTP no soportado: {metodo}")

    def _parse_response(self, response: httpx.Response) -> dict:
        """
        Parsea la respuesta HTTP y la convierte en un diccionario.

        Args:
            response (httpx.Response): Respuesta HTTP obtenida.

        Returns:
            dict: Respuesta parseada o codigo de estado.
        """
        if response.text and len(response.text) > 0:
            try:
                return response.json()
            except Exception:
                return {"str_respuesta_texto": response.text}
        return {"str_codigo_status": response.status_code}

    async def _handle_retry_logic(
        self,
        int_intento: int,
        str_client_http: str
    ) -> None:
        """
        Maneja la logica de reintentos con backoff exponencial.

        Args:
            int_intento (int): Numero de intento actual.
            str_client_http (str): Nombre del cliente HTTP para logging.
        """
        if int_intento >= self.int_max_reintentos:
            raise

        int_espera = int_intento * 2
        logging.warning(
            f"HttpService [{str_client_http}] - "
            f"Intento {int_intento}/{self.int_max_reintentos} fallo. "
            f"Reintentando en {int_espera}s..."
        )
        await asyncio.sleep(int_espera)

    def _should_retry_status_error(self, ex_status: httpx.HTTPStatusError) -> bool:
        """
        Determina si un error de estado HTTP debe reintentarse.

        Args:
            ex_status (httpx.HTTPStatusError): Excepcion de estado HTTP.

        Returns:
            bool: True si el error es reintetable, False en caso contrario.
        """
        status_code = ex_status.response.status_code
        return not (400 <= status_code < 500)

    async def add_enviar_solicitud_client(
        self,
        obj_solicitud: SolicitudServicio,
        str_client_http: str
    ) -> Any:
        """
        Envia una solicitud HTTP y espera la respuesta.

        Args:
            obj_solicitud (SolicitudServicio): Objeto con los datos de la solicitud.
            str_client_http (str): Nombre del cliente HTTP para logging.

        Returns:
            Any: Respuesta deserializada en formato diccionario.

        Raises:
            Exception: Si ocurre un error durante la comunicacion.
        """
        try:
            if self.bln_habilitar_logs:
                logging.debug(f"Iniciando solicitud HTTP a {obj_solicitud.str_url}")

            cliente = self._get_obtener_cliente()
            dic_headers = self._prepare_headers(obj_solicitud)
            str_json_body = self._prepare_body(obj_solicitud)

            int_intento = 0
            ultima_excepcion = None

            while int_intento < self.int_max_reintentos:
                try:
                    int_intento += 1

                    response = await self._execute_http_request(
                        cliente, obj_solicitud, dic_headers, str_json_body
                    )
                    response.raise_for_status()

                    obj_respuesta = self._parse_response(response)

                    if self.bln_habilitar_logs:
                        logging.debug(f"Respuesta exitosa de {obj_solicitud.str_url}")

                    return obj_respuesta

                except (httpx.TimeoutException, httpx.ConnectError) as ex_temporal:
                    ultima_excepcion = ex_temporal
                    await self._handle_retry_logic(int_intento, str_client_http)

                except httpx.HTTPStatusError as ex_status:
                    if not self._should_retry_status_error(ex_status):
                        logging.error(
                            f"HttpService [{str_client_http}] - "
                            f"Error cliente: {ex_status.response.status_code}"
                        )
                        raise

                    ultima_excepcion = ex_status
                    await self._handle_retry_logic(int_intento, str_client_http)

            if ultima_excepcion:
                raise ultima_excepcion

        except Exception as ex:
            logging.error(
                f"HttpService.add_enviar_solicitud_client [{str_client_http}] ERROR: {str(ex)}"
            )
            raise

    async def add_enviar_solicitud_sin_respuesta(
        self,
        obj_solicitud: SolicitudServicio,
        str_client_http: str
    ) -> None:
        """
        Envia una solicitud HTTP sin esperar respuesta (fire-and-forget).

        Args:
            obj_solicitud (SolicitudServicio): Objeto con los datos de la solicitud.
            str_client_http (str): Nombre del cliente HTTP para logging.
        """
        try:
            task = asyncio.create_task(
                self._add_enviar_sin_esperar(obj_solicitud, str_client_http)
            )
            _background_tasks.add(task)
            task.add_done_callback(_background_tasks.discard)
        except Exception as ex:
            logging.error(
                f"HttpService.add_enviar_solicitud_sin_respuesta [{str_client_http}] ERROR: {str(ex)}"
            )

    async def _add_enviar_sin_esperar(
        self,
        obj_solicitud: SolicitudServicio,
        str_client_http: str
    ) -> None:
        """
        Envia una solicitud HTTP en segundo plano (helper privado).

        Args:
            obj_solicitud (SolicitudServicio): Objeto con los datos de la solicitud.
            str_client_http (str): Nombre del cliente HTTP para logging.
        """
        try:
            await self.add_enviar_solicitud_client(obj_solicitud, str_client_http)
        except Exception as ex:
            logging.error(
                f"HttpService._add_enviar_sin_esperar [{str_client_http}] ERROR: {str(ex)}"
            )

    async def __aenter__(self):
        """
        Inicializa el cliente HTTP al entrar en el contexto.

        Returns:
            HttpService: Instancia del servicio HTTP.
        """
        self._get_obtener_cliente()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """
        Cierra el cliente HTTP al salir del contexto.
        """
        await self.add_cerrar()

    async def add_cerrar(self) -> None:
        """Cierra el cliente HTTP y libera conexiones del pool."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None
