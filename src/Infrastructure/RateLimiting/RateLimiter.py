"""
Rate Limiter usando Redis para prevenir abuso de API.

Implementa rate limiting por IP con sliding window para
proteger endpoints de detección y OCR contra DoS.
Incluye fallback en memoria cuando Redis no está disponible.
"""

import logging
import time
import uuid
import threading
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta

from src.Infrastructure.Cache.CacheRedisService import ServicioCacheRedis


class RateLimiter:
    """
    Rate limiter distribuido usando Redis con sliding window.
    
    Casos de uso REALES:
    - Prevenir abuso de endpoints costosos (YOLO, OCR)
    - Proteger contra ataques DoS
    - Límites por IP/usuario/API key
    
    Ejemplo:
        - 10 requests/minuto por IP para detección de firmas
        - 5 requests/minuto para validación completa (más costosa)
    
    Fallback: Si Redis no está disponible, usa un diccionario en memoria
    con tamaño acotado y limpieza automática para mantener la protección.
    """
    
    # Límites por defecto (requests por ventana)
    DEFAULT_LIMITS = {
        'deteccion_firmas': {'requests': 10, 'window_seconds': 60},
        'validacion_ocr': {'requests': 8, 'window_seconds': 60},
        'validacion_completa': {'requests': 5, 'window_seconds': 60},
        'default': {'requests': 20, 'window_seconds': 60}
    }
    
    # Máximo de claves en memoria para evitar memory leak (~1KB por entrada ≈ 5MB max)
    _MAX_MEMORY_ENTRIES = 5000
    
    def __init__(self, redis_service: ServicioCacheRedis, custom_limits: Optional[dict] = None):
        """
        Inicializa el rate limiter.
        
        Args:
            redis_service: Servicio Redis subyacente
            custom_limits: Límites personalizados por endpoint
        """
        self._redis = redis_service
        self._logger = logging.getLogger(__name__)
        self._limits = {**self.DEFAULT_LIMITS, **(custom_limits or {})}
        
        # Fallback en memoria: {key: [timestamp1, timestamp2, ...]}
        self._memory_store: Dict[str, List[float]] = {}
        self._memory_lock = threading.Lock()
        self._last_cleanup = time.time()
        
        self._logger.info(
            f"RateLimiter inicializado con límites: "
            f"firmas={self._limits['deteccion_firmas']}, "
            f"ocr={self._limits['validacion_ocr']}, "
            f"completo={self._limits['validacion_completa']}"
        )
    
    def check_rate_limit(
        self, 
        client_id: str, 
        endpoint: str = 'default'
    ) -> Tuple[bool, Optional[int]]:
        """
        Verifica si el cliente ha excedido el rate limit.
        
        IMPORTANTE: Fail-open - Si Redis no está disponible, permite el request.
        Rate limiting es una mejora de seguridad, NO debe bloquear el servicio.
        
        Args:
            client_id: Identificador del cliente (IP, user_id, API key)
            endpoint: Nombre del endpoint para aplicar límite específico
            
        Returns:
            Tuple[bool, Optional[int]]: 
                - bool: True si permite el request, False si excede límite
                - int: Segundos hasta que se resetee el límite (solo si excedió)
        """
        # Si Redis no está disponible, usar fallback en memoria
        if not self._redis or not self._redis.bln_connected:
            self._logger.debug("Redis no disponible - usando rate limit en memoria (fallback)")
            return self._check_rate_limit_memory(client_id, endpoint)
        
        try:
            # Obtener configuración de límite para este endpoint
            limit_config = self._limits.get(endpoint, self._limits['default'])
            max_requests = limit_config['requests']
            window_seconds = limit_config['window_seconds']
            
            # Clave Redis: "ratelimit:<endpoint>:<client_id>"
            key = f"ratelimit:{endpoint}:{client_id}"
            current_time = int(time.time())
            window_start = current_time - window_seconds
            
            # Sliding window: contar requests en la ventana de tiempo
            # Usar sorted set de Redis con timestamp como score
            
            # 1. Eliminar requests antiguos fuera de la ventana
            self._redis.obj_redis.zremrangebyscore(key, 0, window_start)
            
            # 2. Contar requests en ventana actual
            request_count = self._redis.obj_redis.zcard(key)
            
            if request_count >= max_requests:
                # Límite excedido - calcular tiempo de espera
                oldest_request = self._redis.obj_redis.zrange(key, 0, 0, withscores=True)
                if oldest_request:
                    oldest_timestamp = int(oldest_request[0][1])
                    retry_after = (oldest_timestamp + window_seconds) - current_time
                    
                    self._logger.warning(
                        f"Rate limit excedido: {client_id} en {endpoint} "
                        f"({request_count}/{max_requests} requests en {window_seconds}s). "
                        f"Retry after: {retry_after}s"
                    )
                    return False, max(1, retry_after)
                
                return False, window_seconds
            
            # 3. Registrar este request (uuid4 garantiza unicidad multi-instancia)
            self._redis.obj_redis.zadd(key, {f"{current_time}:{uuid.uuid4().hex[:12]}": current_time})
            
            # 4. Setear TTL para limpieza automática
            self._redis.obj_redis.expire(key, window_seconds + 10)
            
            self._logger.debug(
                f"Rate limit OK: {client_id} en {endpoint} "
                f"({request_count + 1}/{max_requests} requests)"
            )
            
            return True, None
            
        except Exception as exc:
            # Si Redis falla durante operación, usar fallback en memoria
            self._logger.warning(
                f"Error en Redis rate limiter - usando fallback en memoria: {exc}",
                exc_info=False
            )
            return self._check_rate_limit_memory(client_id, endpoint)
    
    def _check_rate_limit_memory(
        self,
        client_id: str,
        endpoint: str
    ) -> Tuple[bool, Optional[int]]:
        """
        Fallback de rate limiting en memoria cuando Redis no está disponible.
        
        Usa sliding window con lista de timestamps por clave,
        con tamaño acotado y limpieza periódica para evitar memory leak.
        """
        limit_config = self._limits.get(endpoint, self._limits['default'])
        max_requests = limit_config['requests']
        window_seconds = limit_config['window_seconds']
        key = f"{endpoint}:{client_id}"
        current_time = time.time()
        
        with self._memory_lock:
            # Limpieza periódica: cada 60s o si se excede el límite de entradas
            if (current_time - self._last_cleanup > 60
                    or len(self._memory_store) > self._MAX_MEMORY_ENTRIES):
                self._cleanup_memory_store(current_time)
            
            # Obtener o crear la lista de timestamps
            timestamps = self._memory_store.get(key, [])
            
            # Filtrar solo timestamps dentro de la ventana activa
            window_start = current_time - window_seconds
            timestamps = [ts for ts in timestamps if ts > window_start]
            
            if len(timestamps) >= max_requests:
                # Límite excedido
                retry_after = int(timestamps[0] + window_seconds - current_time)
                self._memory_store[key] = timestamps
                self._logger.warning(
                    f"Rate limit (memoria) excedido: {client_id} en {endpoint} "
                    f"({len(timestamps)}/{max_requests}). Retry after: {max(1, retry_after)}s"
                )
                return False, max(1, retry_after)
            
            # Registrar request
            timestamps.append(current_time)
            self._memory_store[key] = timestamps
        
        return True, None
    
    def _cleanup_memory_store(self, current_time: float) -> None:
        """Elimina entradas expiradas del store en memoria (debe llamarse con lock)."""
        max_window = max(cfg['window_seconds'] for cfg in self._limits.values())
        cutoff = current_time - max_window
        
        keys_to_delete = [
            k for k, timestamps in self._memory_store.items()
            if not timestamps or timestamps[-1] < cutoff
        ]
        for k in keys_to_delete:
            del self._memory_store[k]
        
        self._last_cleanup = current_time
        if keys_to_delete:
            self._logger.debug(
                f"Rate limiter memory cleanup: {len(keys_to_delete)} entradas expiradas eliminadas, "
                f"{len(self._memory_store)} activas"
            )
    
    def reset_rate_limit(self, client_id: str, endpoint: str = 'default') -> bool:
        """
        Resetea el contador de rate limit para un cliente.
        
        FAIL-GRACEFUL: Si Redis no disponible, retorna False pero no falla.
        
        Args:
            client_id: Identificador del cliente
            endpoint: Endpoint específico o 'default' para todos
            
        Returns:
            bool: True si se reseteó exitosamente
        """
        if not self._redis or not self._redis.bln_connected:
            self._logger.warning("Redis no disponible - No se puede resetear rate limit")
            return False
        
        try:
            if endpoint == 'default':
                # Resetear todos los endpoints para este cliente
                pattern = f"ratelimit:*:{client_id}"
                keys = self._redis.add_keys(pattern)
                count = 0
                for key in keys:
                    if self._redis.add_delete(key):
                        count += 1
                
                self._logger.info(f"Rate limit reseteado para {client_id}: {count} claves")
                return count > 0
            else:
                # Resetear endpoint específico
                key = f"ratelimit:{endpoint}:{client_id}"
                success = self._redis.add_delete(key)
                
                if success:
                    self._logger.info(f"Rate limit reseteado: {client_id} en {endpoint}")
                
                return success
                
        except Exception as exc:
            self._logger.error(f"Error reseteando rate limit: {exc}")
            return False
    
    def get_current_usage(self, client_id: str, endpoint: str = 'default') -> dict:
        """
        Obtiene el uso actual de rate limit para un cliente.
        
        Args:
            client_id: Identificador del cliente
            endpoint: Endpoint a consultar
            
        Returns:
            dict: {
                'current_requests': int,
                'max_requests': int,
                'window_seconds': int,
                'remaining': int,
                'reset_at': datetime
            }
        """
        try:
            limit_config = self._limits.get(endpoint, self._limits['default'])
            max_requests = limit_config['requests']
            window_seconds = limit_config['window_seconds']
            
            key = f"ratelimit:{endpoint}:{client_id}"
            current_time = int(time.time())
            window_start = current_time - window_seconds
            
            # Limpiar antiguos y contar
            self._redis.obj_redis.zremrangebyscore(key, 0, window_start)
            request_count = self._redis.obj_redis.zcard(key)
            
            # Calcular cuándo se resetea
            oldest_request = self._redis.obj_redis.zrange(key, 0, 0, withscores=True)
            reset_timestamp = current_time + window_seconds
            if oldest_request:
                reset_timestamp = int(oldest_request[0][1]) + window_seconds
            
            return {
                'current_requests': request_count,
                'max_requests': max_requests,
                'window_seconds': window_seconds,
                'remaining': max(0, max_requests - request_count),
                'reset_at': datetime.fromtimestamp(reset_timestamp).isoformat()
            }
            
        except Exception as exc:
            self._logger.error(f"Error obteniendo uso de rate limit: {exc}")
            return {
                'current_requests': 0,
                'max_requests': limit_config['requests'],
                'window_seconds': limit_config['window_seconds'],
                'remaining': limit_config['requests'],
                'reset_at': None
            }
    
    def get_metrics(self) -> dict:
        """
        Obtiene métricas agregadas de rate limiting.
        
        Returns:
            dict: Estadísticas de uso
        """
        try:
            # Contar claves de rate limit activas
            pattern = "ratelimit:*"
            keys = self._redis.add_keys(pattern)
            
            # Agrupar por endpoint
            endpoint_counts = {}
            for key in keys:
                parts = key.split(':')
                if len(parts) >= 2:
                    endpoint = parts[1]
                    endpoint_counts[endpoint] = endpoint_counts.get(endpoint, 0) + 1
            
            return {
                'total_active_clients': len(keys),
                'endpoints': endpoint_counts,
                'limits_configured': self._limits
            }
            
        except Exception as exc:
            self._logger.error(f"Error obteniendo métricas de rate limiter: {exc}")
            return {}
