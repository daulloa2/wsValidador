import time
import asyncio
from typing import Dict, Tuple, Optional
from collections import defaultdict, deque
from fastapi import Request, HTTPException, status
from starlette.middleware.base import BaseHTTPMiddleware
import logging
from src.Infrastructure.Config import ConfiguracionSeguridad
from src.Infrastructure.RateLimiting.RateLimiter import RateLimiter

class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Middleware de limitación de tasa con soporte para Redis (multi-instancia).
    
    CARACTERÍSTICAS:
    - Redis: Rate limiting distribuido para clustering (preferido)
    - In-Memory: Fallback si Redis no está disponible (solo single-instance)
    - Fail-open: No bloquea el servicio si hay errores
    """

    def __init__(
        self, 
        app, 
        obj_config_seguridad: ConfiguracionSeguridad,
        rate_limiter: Optional[RateLimiter] = None,
        lst_excluded_paths: Optional[list] = None
    ):
        """Inicializa el middleware con configuracion de limites y rutas excluidas.

        Args:
            app: Aplicacion FastAPI.
            obj_config_seguridad (ConfiguracionSeguridad): Configuracion de seguridad.
            rate_limiter (RateLimiter, opcional): Rate limiter Redis (para clustering).
            lst_excluded_paths (list, opcional): Rutas excluidas del rate limiting.
        """
        super().__init__(app)
        self.obj_config = obj_config_seguridad
        self.rate_limiter = rate_limiter  # Redis-based rate limiter (multi-instancia)
        self.lst_excluded_paths = lst_excluded_paths or [
            "/docs", "/redoc", "/openapi.json", "/", "/health", "/info"
        ]

        # FALLBACK: In-memory rate limiting (solo para single-instance)
        # Se usa solo si Redis no está disponible
        self.dic_ip_requests: Dict[str, deque] = defaultdict(deque)
        self.dic_ip_tokens: Dict[str, Tuple[float, float]] = defaultdict(lambda: (10.0, time.time()))
        self._max_tracked_ips = 10_000  # Límite de IPs rastreadas en memoria

        self.int_requests_per_minute = obj_config_seguridad.int_rate_limit_requests_per_minute
        self.int_burst_size = obj_config_seguridad.int_rate_limit_burst
        self.flt_refill_rate = self.int_requests_per_minute / 60.0

        self._logger = logging.getLogger(__name__)
        self._cleanup_task: Optional[asyncio.Task] = None
        
        # Log del modo de rate limiting activo
        if self.rate_limiter:
            self._logger.info(
                "RateLimitMiddleware inicializado con Redis (multi-instancia) - "
                f"Límites: {self.int_requests_per_minute} req/min, burst: {self.int_burst_size}"
            )
        else:
            self._logger.warning(
                "RateLimitMiddleware usando in-memory fallback (single-instance ONLY) - "
                f"Límites: {self.int_requests_per_minute} req/min, burst: {self.int_burst_size}"
            )

        self._cleanup_task = asyncio.create_task(self._cleanup_old_ips())

    def shutdown(self):
        """Cancela la tarea de limpieza de IPs en shutdown."""
        if self._cleanup_task and not self._cleanup_task.done():
            self._cleanup_task.cancel()
            self._logger.debug("RateLimit cleanup task cancelada")

    async def _cleanup_old_ips(self):
        """Limpia IPs inactivas para prevenir fugas de memoria."""
        while True:
            try:
                await asyncio.sleep(300)
                current_time = time.time()
                inactive_threshold = 3600

                old_token_ips = [
                    ip for ip, (tokens, last_refill) in self.dic_ip_tokens.items()
                    if current_time - last_refill > inactive_threshold
                ]
                for ip in old_token_ips:
                    del self.dic_ip_tokens[ip]

                old_request_ips = [
                    ip for ip, requests in self.dic_ip_requests.items()
                    if not requests or (current_time - requests[-1] if requests else 0) > inactive_threshold
                ]
                for ip in old_request_ips:
                    del self.dic_ip_requests[ip]

            except asyncio.CancelledError:
                self._logger.debug("Cleanup task cancelada durante shutdown")
                raise
            except Exception as e:
                self._logger.error(f"Error in cleanup task: {e}")
                await asyncio.sleep(60)

    async def dispatch(self, obj_request: Request, call_next):
        """Procesa la peticion aplicando rate limiting.

        Args:
            obj_request (Request): Peticion HTTP entrante.
            call_next (Callable): Siguiente handler en la cadena.

        Returns:
            Response: Respuesta HTTP procesada.
        """
        if not self.obj_config.bln_rate_limit_enabled:
            return await call_next(obj_request)

        str_path = obj_request.url.path
        str_client_ip = self._get_client_ip(obj_request)

        if self._get_is_excluded_path(str_path):
            return await call_next(obj_request)

        try:
            # Intentar usar Redis rate limiter primero (preferido para multi-instancia)
            if self.rate_limiter:
                bln_allowed, int_retry_after = self._check_redis_rate_limit(
                    str_client_ip, 
                    str_path
                )
                str_reason = f"Límite de rate limit excedido. Reintentar en {int_retry_after}s" if not bln_allowed else ""
            else:
                # Fallback a in-memory (solo single-instance)
                bln_allowed, str_reason = self._get_rate_limit_check(str_client_ip)
                int_retry_after = 60

            if not bln_allowed:
                self._logger.warning(
                    f"Rate limit excedido para IP {str_client_ip}",
                    extra={
                        "client_ip": str_client_ip,
                        "path": str_path,
                        "reason": str_reason,
                        "mode": "redis" if self.rate_limiter else "in-memory"
                    }
                )

                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail={
                        "error": "Rate limit exceeded",
                        "message": str_reason,
                        "retry_after": 60
                    },
                    headers={"Retry-After": "60"}
                )

            response = await call_next(obj_request)

            response.headers["X-RateLimit-Limit"] = str(self.int_requests_per_minute)
            response.headers["X-RateLimit-Remaining"] = str(self._get_remaining_requests(str_client_ip))
            response.headers["X-RateLimit-Reset"] = str(int(time.time()) + 60)

            return response

        except HTTPException:
            raise
        except Exception as e:
            self._logger.error(f"Error en rate limiting: {str(e)}")
            return await call_next(obj_request)
    
    def _check_redis_rate_limit(
        self, 
        client_ip: str, 
        path: str
    ) -> Tuple[bool, Optional[int]]:
        """
        Verifica rate limit usando Redis (multi-instancia).
        
        Args:
            client_ip: IP del cliente
            path: Ruta del endpoint
            
        Returns:
            Tuple[bool, Optional[int]]: (permitido, segundos_retry_after)
        """
        # Mapear rutas a categorías de endpoint
        endpoint_category = self._map_path_to_category(path)
        
        # Usar RateLimiter de Redis
        is_allowed, retry_after = self.rate_limiter.check_rate_limit(
            client_id=client_ip,
            endpoint=endpoint_category
        )
        
        return is_allowed, retry_after
    
    def _map_path_to_category(self, path: str) -> str:
        """
        Mapea una ruta a una categoría de endpoint para rate limiting.
        
        Args:
            path: Ruta del request
            
        Returns:
            str: Categoría del endpoint (deteccion_firmas, validacion_ocr, etc.)
        """
        if "DeteccionFirmaManuscrita" in path or "deteccion" in path.lower():
            return "deteccion_firmas"
        elif "ValidacionOCR" in path and "Completa" not in path:
            return "validacion_ocr"
        elif "ValidacionCompleta" in path:
            return "validacion_completa"
        else:
            return "default"

    def _get_client_ip(self, obj_request: Request) -> str:
        """Obtiene la IP real del cliente.

        Args:
            obj_request (Request): Peticion HTTP.

        Returns:
            str: Direccion IP del cliente.
        """
        lst_forwarded_headers = [
            "X-Forwarded-For",
            "X-Real-IP", 
            "CF-Connecting-IP",
            "X-Client-IP"
        ]

        for str_header in lst_forwarded_headers:
            str_header_value = obj_request.headers.get(str_header)
            if str_header_value:
                str_ip = str_header_value.split(",")[0].strip()
                if self._get_is_valid_ip(str_ip):
                    return str_ip

        str_host = getattr(obj_request.client, 'host', '127.0.0.1')
        return str_host

    def _get_is_valid_ip(self, str_ip: str) -> bool:
        """Valida si una cadena es una direccion IP valida.

        Args:
            str_ip (str): Direccion IP a validar.

        Returns:
            bool: True si es una direccion IP valida.
        """
        import ipaddress
        try:
            ipaddress.ip_address(str_ip)
            return True
        except ValueError:
            return False

    def _get_is_excluded_path(self, str_path: str) -> bool:
        """Verifica si una ruta esta excluida del rate limiting.

        Args:
            str_path (str): Ruta de la peticion.

        Returns:
            bool: True si la ruta esta excluida.
        """
        return any(str_path.startswith(str_excluded) for str_excluded in self.lst_excluded_paths)

    def _get_rate_limit_check(self, str_client_ip: str) -> Tuple[bool, str]:
        """Verifica si una peticion esta dentro de los limites.

        Args:
            str_client_ip (str): Direccion IP del cliente.

        Returns:
            Tuple[bool, str]: Si esta permitido y razon en caso de rechazo.
        """
        flt_current_time = time.time()
        
        # Evictar IPs antiguas si se supera el límite
        if len(self.dic_ip_tokens) > self._max_tracked_ips:
            oldest_ips = sorted(
                self.dic_ip_tokens.items(), key=lambda x: x[1][1]
            )[:len(self.dic_ip_tokens) - self._max_tracked_ips]
            for ip, _ in oldest_ips:
                self.dic_ip_tokens.pop(ip, None)
                self.dic_ip_requests.pop(ip, None)

        flt_tokens, flt_last_refill = self.dic_ip_tokens[str_client_ip]

        flt_time_passed = flt_current_time - flt_last_refill
        flt_new_tokens = min(
            self.int_burst_size,
            flt_tokens + (flt_time_passed * self.flt_refill_rate)
        )

        self.dic_ip_tokens[str_client_ip] = (flt_new_tokens, flt_current_time)

        if flt_new_tokens < 1.0:
            flt_wait_time = (1.0 - flt_new_tokens) / self.flt_refill_rate
            return False, f"Rate limit excedido. Intente nuevamente en {flt_wait_time:.1f} segundos"

        self.dic_ip_tokens[str_client_ip] = (flt_new_tokens - 1.0, flt_current_time)

        bln_window_ok = self._get_sliding_window_check(str_client_ip, flt_current_time)
        if not bln_window_ok:
            return False, f"Limite de {self.int_requests_per_minute} peticiones por minuto excedido"

        return True, ""

    def _get_sliding_window_check(self, str_client_ip: str, flt_current_time: float) -> bool:
        """Verifica limite de peticiones usando ventana deslizante.

        Args:
            str_client_ip (str): Direccion IP del cliente.
            flt_current_time (float): Tiempo actual en segundos.

        Returns:
            bool: True si esta dentro del limite.
        """
        deque_requests = self.dic_ip_requests[str_client_ip]

        flt_cutoff_time = flt_current_time - 60.0
        while deque_requests and deque_requests[0] < flt_cutoff_time:
            deque_requests.popleft()

        if len(deque_requests) >= self.int_requests_per_minute:
            return False

        deque_requests.append(flt_current_time)

        return True

    def _get_remaining_requests(self, str_client_ip: str) -> int:
        """Calcula las peticiones restantes en la ventana actual.

        Args:
            str_client_ip (str): Direccion IP del cliente.

        Returns:
            int: Numero de peticiones restantes.
        """
        deque_requests = self.dic_ip_requests.get(str_client_ip, deque())
        return max(0, self.int_requests_per_minute - len(deque_requests))
