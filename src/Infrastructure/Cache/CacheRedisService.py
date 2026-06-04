from typing import Any, Dict, List, Optional, Union, Callable, TypeVar, Generic
from functools import wraps
from redis.exceptions import ConnectionError, TimeoutError, RedisError
from src.Infrastructure.Config import ConfiguracionRedis
from src.Domain.Exceptions import ErrorProcesamiento
import logging
import redis
import json
import hashlib
import asyncio

T = TypeVar("T")


class ServicioCacheRedis:
    """Servicio de cache Redis con pool de conexiones y reconexion automatica.

    Responsabilidades:
    - Operaciones CRUD en Redis (get, set, delete, exists)
    - Pool de conexiones para optimizacion
    - Reconexion automatica en background si falla
    - Metricas de hits/misses/errors
    - Fallback graceful si Redis no disponible
    """

    def __init__(
        self, obj_config: ConfiguracionRedis, obj_servicio_cifrado: Optional[Any] = None
    ):
        """Inicializa servicio Redis con pool de conexiones.

        Args:
            obj_config: Configuracion de Redis (host, port, timeout, etc)
            obj_servicio_cifrado: Servicio de cifrado para connection strings
        """
        self.obj_config = obj_config
        self.obj_servicio_cifrado = obj_servicio_cifrado
        self.obj_logger = logging.getLogger(__name__)
        self.obj_redis: Optional[redis.Redis] = None
        self.obj_pool: Optional[redis.ConnectionPool] = None
        self.bln_connected = False
        self.bln_usar_redis_json = False
        self._redis_unavailable_warning_emitted = False
        
        # Reconexión en background (no bloquea requests)
        self._reconnect_task: Optional[asyncio.Task] = None
        self._last_reconnect_attempt = 0
        self._reconnect_interval = 30  # Intentar reconectar cada 30 segundos

        # Métricas de rendimiento
        self.dic_metrics = {
            "hits": 0,
            "misses": 0,
            "errors": 0,
            "total_operations": 0,
            "reconnections": 0,
        }

        # Configuraciones de índices (simula FT commands)
        self.dic_indices = {}

    def _warn_redis_unavailable_once(self, str_detalle: str) -> None:
        """Emite un único warning cuando Redis no está disponible.

        Los siguientes eventos de indisponibilidad se registran como debug para evitar ruido.
        """
        str_mensaje = (
            "Redis no disponible: "
            f"{str_detalle}. La aplicación funcionará sin cache Redis."
        )
        if not self._redis_unavailable_warning_emitted:
            self.obj_logger.warning(str_mensaje)
            self._redis_unavailable_warning_emitted = True
        else:
            self.obj_logger.debug(str_mensaje)

    def add_finalizar(self) -> None:
        """Cierra las conexiones y libera recursos del pool Redis.

        Libera recursos correctamente durante el cierre de la aplicacion.
        """
        try:
            # Cancelar task de reconexión en background si existe
            if self._reconnect_task and not self._reconnect_task.done():
                self._reconnect_task.cancel()
            
            # Cerrar conexión individual si existe
            if self.obj_redis is not None:
                try:
                    self.obj_redis.close()
                except Exception as exc_close:
                    self.obj_logger.warning(f"Error cerrando conexión Redis: {exc_close}")
            
            # Desconectar pool de conexiones
            if self.obj_pool is not None:
                try:
                    self.obj_pool.disconnect()
                except Exception as exc_pool:
                    self.obj_logger.warning(f"Error desconectando pool Redis: {exc_pool}")
            
            self.bln_connected = False
            
        except Exception as exc_cleanup:
            self.obj_logger.error(f"Error durante cleanup Redis: {exc_cleanup}")

    def add_inicializar_conexion(self) -> None:
        """Inicializa el pool de conexiones Redis.

        Configura y establece la conexion con Redis utilizando los parametros proporcionados en la configuracion.
        """
        if not self.obj_config.bln_redis_enabled:
            self.bln_connected = False
            return

        try:
            dic_params_conexion = {}

            if self.obj_servicio_cifrado:
                try:
                    # Lee REDIS_CONNECTION y REDIS_TOKEN desde .env
                    dic_config_redis = (
                        self.obj_servicio_cifrado.get_obtener_configuracion_redis()
                    )

                    # Parsear server (host:port) estrictamente desde REDIS_CONNECTION
                    str_server = str(dic_config_redis.get("server", "")).strip()
                    if not str_server:
                        raise ValueError("Campo 'server' vacío en REDIS_CONNECTION descifrado")

                    if ":" in str_server:
                        str_host, str_port = str_server.split(":", 1)
                        int_port = int(str_port)
                    else:
                        str_host = str_server
                        int_port = 6379

                    dic_params_conexion = {
                        "host": str_host,
                        "port": int_port,
                        "password": dic_config_redis.get("password"),
                        "db": dic_config_redis.get("database", 0),
                        "username": dic_config_redis.get("user"),
                        "socket_connect_timeout": self.obj_config.int_socket_connect_timeout,
                        "socket_timeout": self.obj_config.int_socket_timeout,
                        "socket_keepalive": True,     #  Mantener conexiones vivas
                        "decode_responses": True,
                        "max_connections": self.obj_config.int_max_connections,
                        "retry_on_timeout": True,     #  Retry automático en timeout
                        "health_check_interval": 30   #  Health check cada 30 segundos
                    }

                    self.bln_usar_redis_json = True

                except Exception as exc_connection:
                    self.obj_logger.debug(
                        f"Error leyendo REDIS_CONNECTION: {str(exc_connection)}"
                    )
                    self.bln_connected = False
                    self._warn_redis_unavailable_once(
                        "Configuración REDIS_CONNECTION inválida o no descifrable"
                    )
                    return
            else:
                self.bln_connected = False
                self._warn_redis_unavailable_once(
                    "Servicio de cifrado Redis no disponible"
                )
                return

            # Crear pool de conexiones (emula ConnectionMultiplexer.Connect)
            self.obj_pool = redis.ConnectionPool(**dic_params_conexion)

            # Crear cliente Redis (emula _redis.GetDatabase(0))
            self.obj_redis = redis.Redis(connection_pool=self.obj_pool)

            # Verificar conexión (emula ping) - Síncrono porque redis-py no es async
            self.obj_redis.ping()
            self.bln_connected = True
            str_msg_redis_ok = "Redis disponible: conexión establecida correctamente"
            if self.obj_logger.isEnabledFor(logging.INFO):
                self.obj_logger.info(str_msg_redis_ok)
            else:
                # Si el ambiente corre con LOG_LEVEL=WARNING, mantener visible el estado al arranque.
                self.obj_logger.warning(str_msg_redis_ok)

        except (ConnectionError, TimeoutError, RedisError) as exc:
            self.bln_connected = False
            self._warn_redis_unavailable_once(str(exc))
            # No lanzar excepción - permitir que la aplicación funcione sin Redis
        except Exception as exc:
            self.bln_connected = False
            self._warn_redis_unavailable_once(f"Error conectando a Redis: {str(exc)}")
            # No lanzar excepción - emula el comportamiento de RedisService.cs
            # que establece _ft = default! en el catch

    def _ensure_connection(self) -> bool:
        """Asegura que exista una conexion activa a Redis de forma no bloqueante.

        Usa health_check_interval del pool (30s) en lugar de ping por operacion
        para evitar round-trips redundantes. Solo verifica el flag de conexion.

        Returns:
            bool: True si la conexion esta activa. False si no hay conexion.
        """
        # Si no está habilitado Redis, retornar False inmediatamente
        if not self.obj_config.bln_redis_enabled:
            return False

        # Confiar en health_check_interval=30 del pool para deteccion de fallos.
        # No hacer ping explicito en cada operacion (redundante y costoso).
        if self.bln_connected and self.obj_redis:
            return True

        # Si no estamos conectados, programar reconexion en background
        self._schedule_background_reconnect()
        return False
    
    def _schedule_background_reconnect(self):
        """Programa una reconexion en background sin bloquear el request actual."""
        import time
        current_time = time.time()
        
        # Solo intentar si pasó el intervalo y no hay un task activo
        if (current_time - self._last_reconnect_attempt) < self._reconnect_interval:
            return
        
        # Si ya hay un task de reconexión activo, no crear otro
        if self._reconnect_task and not self._reconnect_task.done():
            return
        
        # Actualizar timestamp
        self._last_reconnect_attempt = current_time
        
        # Crear task en background (fire-and-forget)
        try:
            loop = asyncio.get_event_loop()
            self._reconnect_task = loop.create_task(self._background_reconnect())
        except RuntimeError:
            # No hay event loop activo - modo sync, intentar reconectar directo
            self.get_reconectar()
    
    async def _background_reconnect(self):
        """Intenta reconectar en background sin bloquear requests."""
        try:
            
            # Ejecutar reconexión en executor para no bloquear
            loop = asyncio.get_event_loop()
            success = await loop.run_in_executor(None, self.get_reconectar)
            
            if success:
                self.obj_logger.info(" Reconexión a Redis exitosa")
            else:
                self.obj_logger.debug("Reconexión a Redis falló")
                
        except Exception as e:
            self.obj_logger.debug(f"Error en reconexión automática a Redis: {e}")
    
    def get_reconectar(self) -> bool:
        """Reconecta a Redis si la conexion se perdio.

        Returns:
            bool: True si la reconexion fue exitosa.
        """
        try:
            # Verificar conexión existente
            if self.obj_redis and self.bln_connected:
                try:
                    self.obj_redis.ping()
                    return True
                except (redis.ConnectionError, redis.TimeoutError):
                    pass

            # Reconectar
            if not self.obj_pool or not self.obj_redis:
                self.add_inicializar_conexion()
                if not self.bln_connected or not self.obj_redis:
                    return False

            # Verificar nueva conexión
            self.obj_redis.ping()
            self.bln_connected = True
            self.dic_metrics["reconnections"] += 1

            return True

        except Exception as exc:
            self.bln_connected = False
            self.obj_logger.debug(f"Error en reconexión Redis: {str(exc)}")
            return False

    def get_redis_status(self) -> bool:
        """Obtiene el estado de conexion de Redis.

        Returns:
            bool: True si esta conectado.
        """
        return self.bln_connected and self.obj_redis is not None

    async def add_crear_indice(
        self,
        str_nombre_indice: str,
        dic_schema: Dict[str, str],
        str_prefijo: Optional[str] = None,
    ) -> bool:
        """Crea un indice para busquedas optimizadas.

        Args:
            str_nombre_indice (str): Nombre del indice.
            dic_schema (Dict[str, str]): Esquema de campos.
            str_prefijo (str, opcional): Prefijo para las claves.

        Returns:
            bool: True si el indice fue creado exitosamente.
        """
        try:
            # Asegurar conexión activa (con reconexión automática)
            loop = asyncio.get_event_loop()
            if not await loop.run_in_executor(None, self._ensure_connection):
                return False

            if not self.obj_redis:
                return False

            # Guardar configuración del índice
            str_idx_name = f"idx:{str_nombre_indice}"
            self.dic_indices[str_idx_name] = {
                "schema": dic_schema,
                "prefix": str_prefijo or str_nombre_indice,
            }

            return True

        except Exception as exc:
            self.obj_logger.error(
                f"Error creando índice {str_nombre_indice}: {str(exc)}"
            )
            return False

    async def add_insertar_dato(
        self,
        str_nombre_indice: str,
        str_id: str,
        obj_datos: T,
        int_expiracion_horas: Optional[int] = None,
    ) -> bool:
        """Inserta datos en Redis con indice y expiracion.

        Args:
            str_nombre_indice (str): Nombre del indice.
            str_id (str): ID del dato.
            obj_datos (T): Objeto a insertar.
            int_expiracion_horas (int, opcional): Horas de expiracion.

        Returns:
            bool: True si el dato fue insertado exitosamente.
        """
        if obj_datos is None:
            return False

        try:
            # Asegurar conexión activa (con reconexión automática)
            loop = asyncio.get_event_loop()
            if not await loop.run_in_executor(None, self._ensure_connection):
                return False

            if not self.obj_redis:
                return False

            # Generar clave: "{str_name_index}:{str_id}"
            str_clave = f"{str_nombre_indice}:{str_id}"

            # Serializar a JSON (emula JSON.SetAsync)
            str_json = json.dumps(obj_datos, ensure_ascii=False, default=str)

            # Insertar en Redis con TTL atómico (setex evita keys huérfanas si
            # el proceso muere entre set y expire)
            if int_expiracion_horas is None:
                int_expiracion_horas = (
                    self.obj_config.get_expiration_for_type("default") // 3600
                )

            self.obj_redis.setex(str_clave, int_expiracion_horas * 3600, str_json)

            self.dic_metrics["total_operations"] += 1
            return True

        except (ConnectionError, TimeoutError, RedisError) as exc:
            self.bln_connected = False
            self.dic_metrics["errors"] += 1
            self._warn_redis_unavailable_once(str(exc))
            self._schedule_background_reconnect()
            return False
        except Exception as exc:
            self.dic_metrics["errors"] += 1
            self.obj_logger.error(
                f"Error insertando dato {str_nombre_indice}:{str_id}: {str(exc)}"
            )
            return False

    async def get_obtener_datos(
        self, str_nombre_indice: str, int_limite: int = 100
    ) -> List[T]:
        """Obtiene datos mediante busqueda.

        Args:
            str_nombre_indice (str): Nombre del indice.
            int_limite (int): Limite de resultados.

        Returns:
            List[T]: Lista de resultados obtenidos.
        """
        try:
            lst_todos_resultados: List[Any] = []

            # Asegurar conexión activa (con reconexión automática)
            loop = asyncio.get_event_loop()
            if not await loop.run_in_executor(None, self._ensure_connection):
                return []

            if not self.obj_redis:
                return []

            # Buscar todas las claves que coincidan con el patrón
            # Emula la búsqueda FT.SearchAsync con paginación
            str_patron = f"{str_nombre_indice}:*"

            # Obtener claves (equivalente a SearchResult.Documents)
            lst_claves = []
            for str_clave in self.obj_redis.scan_iter(
                match=str_patron, count=100
            ):
                lst_claves.append(str_clave)
                if len(lst_claves) >= int_limite:
                    break

            # Obtener valores de cada clave
            for str_clave in lst_claves:
                str_valor = self.obj_redis.get(str_clave)
                if str_valor:
                    try:
                        # Deserializar JSON (emula JsonSerializer.Deserialize<List<T>>)
                        obj_dato = json.loads(str_valor)
                        lst_todos_resultados.append(obj_dato)
                    except json.JSONDecodeError:
                        self.obj_logger.warning(f"Error deserializando {str_clave}")
                        continue

            self.dic_metrics["total_operations"] += 1
            self.dic_metrics["hits"] += 1

            return lst_todos_resultados

        except (ConnectionError, TimeoutError, RedisError) as exc:
            self.bln_connected = False
            self.dic_metrics["errors"] += 1
            self._warn_redis_unavailable_once(str(exc))
            self._schedule_background_reconnect()
            return []
        except Exception as exc:
            self.dic_metrics["errors"] += 1
            self.obj_logger.error(
                f"Error obteniendo datos {str_nombre_indice}: {str(exc)}"
            )
            return []

    async def del_eliminar_dato(self, str_nombre_indice: str, str_id: str) -> bool:
        """Elimina un dato especifico.

        Args:
            str_nombre_indice (str): Nombre del indice.
            str_id (str): ID del dato a eliminar.

        Returns:
            bool: True si el dato fue eliminado exitosamente.
        """
        try:
            # Asegurar conexión activa (con reconexión automática)
            loop = asyncio.get_event_loop()
            if not await loop.run_in_executor(None, self._ensure_connection):
                return False

            if not self.obj_redis:
                return False

            # Generar clave: "{str_name_index}:{str_id}"
            str_clave = f"{str_nombre_indice}:{str_id}"

            # Eliminar (emula JSON.DelAsync)
            int_resultado = self.obj_redis.delete(str_clave)

            self.dic_metrics["total_operations"] += 1
            return int_resultado > 0

        except (ConnectionError, TimeoutError, RedisError) as exc:
            self.bln_connected = False
            self.dic_metrics["errors"] += 1
            self._warn_redis_unavailable_once(str(exc))
            self._schedule_background_reconnect()
            return False
        except Exception as exc:
            self.dic_metrics["errors"] += 1
            self.obj_logger.error(
                f"Error eliminando dato {str_nombre_indice}:{str_id}: {str(exc)}"
            )
            return False

    def add_generar_clave(self, str_prefix: str, *args, **kwargs) -> str:
        """Genera una clave unica para cache basada en parametros.

        Args:
            str_prefix (str): Prefijo de la clave.
            *args: Argumentos posicionales.
            **kwargs: Argumentos nombrados.

        Returns:
            str: Clave generada.
        """
        str_params = json.dumps([args, sorted(kwargs.items())], sort_keys=True)
        str_hash = hashlib.sha512(str_params.encode()).hexdigest()[:12]
        return f"{str_prefix}:{str_hash}"

    @staticmethod
    def generar_hash_documento(bytes_content: bytes) -> str:
        """
        Genera hash SHA-256 del contenido de un documento para cache deduplicado.

        Permite cachear resultados de procesamiento ML/OCR por contenido
        exacto del documento, evitando reprocesar el mismo archivo.

        Args:
            bytes_content (bytes): Contenido binario del documento.

        Returns:
            str: Hash SHA-256 hexadecimal (64 caracteres).
        """
        return hashlib.sha256(bytes_content).hexdigest()

    def generar_clave_documento(
        self,
        bytes_content: bytes,
        str_endpoint: str,
        str_extra_params: str = ""
    ) -> str:
        """
        Genera clave Redis basada en SHA-256 del documento + endpoint.

        El hash garantiza que el mismo documento procesado por el mismo
        endpoint con los mismos parámetros retorna resultado cacheado.

        Args:
            bytes_content: Contenido binario del documento.
            str_endpoint: Identificador del endpoint (ep1_firmas, ep2_ocr, ep3_completa).
            str_extra_params: Parámetros adicionales que afectan el resultado (e.g. config).

        Returns:
            str: Clave Redis en formato "doccache:<endpoint>:<sha256>[:extra_hash]".
        """
        str_doc_hash = self.generar_hash_documento(bytes_content)
        str_key = f"doccache:{str_endpoint}:{str_doc_hash}"
        if str_extra_params:
            str_params_hash = hashlib.sha256(str_extra_params.encode()).hexdigest()[:8]
            str_key = f"{str_key}:{str_params_hash}"
        return str_key

    async def get_obtener_dato_por_clave(self, str_clave: str) -> Optional[Any]:
        """Obtiene un dato por su clave exacta (GET directo sin scan).

        Args:
            str_clave (str): Clave completa del dato en Redis.

        Returns:
            Optional[Any]: Dato deserializado o None si no existe/error.
        """
        try:
            loop = asyncio.get_event_loop()
            if not await loop.run_in_executor(None, self._ensure_connection):
                return None
            if not self.obj_redis:
                return None

            str_valor = self.obj_redis.get(str_clave)
            self.dic_metrics["total_operations"] += 1

            if str_valor:
                self.dic_metrics["hits"] += 1
                return json.loads(str_valor)

            self.dic_metrics["misses"] += 1
            return None

        except (ConnectionError, TimeoutError, RedisError) as exc:
            self.bln_connected = False
            self.dic_metrics["errors"] += 1
            self._warn_redis_unavailable_once(str(exc))
            self._schedule_background_reconnect()
            return None
        except Exception as exc:
            self.dic_metrics["errors"] += 1
            self.obj_logger.error(f"Error obteniendo dato por clave {str_clave}: {exc}")
            return None

    async def add_guardar_dato_por_clave(
        self, str_clave: str, obj_datos: Any, int_expiracion_segundos: int
    ) -> bool:
        """Guarda un dato con clave exacta y TTL en segundos (SET directo).

        Args:
            str_clave (str): Clave completa del dato en Redis.
            obj_datos (Any): Objeto a serializar y guardar.
            int_expiracion_segundos (int): TTL en segundos.

        Returns:
            bool: True si se guardó exitosamente.
        """
        if obj_datos is None:
            return False
        try:
            loop = asyncio.get_event_loop()
            if not await loop.run_in_executor(None, self._ensure_connection):
                return False
            if not self.obj_redis:
                return False

            str_json = json.dumps(obj_datos, ensure_ascii=False, default=str)
            self.obj_redis.setex(str_clave, int_expiracion_segundos, str_json)
            self.dic_metrics["total_operations"] += 1
            return True

        except (ConnectionError, TimeoutError, RedisError) as exc:
            self.bln_connected = False
            self.dic_metrics["errors"] += 1
            self._warn_redis_unavailable_once(str(exc))
            self._schedule_background_reconnect()
            return False
        except Exception as exc:
            self.dic_metrics["errors"] += 1
            self.obj_logger.error(f"Error guardando dato por clave {str_clave}: {exc}")
            return False

