import logging
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from datetime import datetime
import asyncio
import jwt
from jwt.exceptions import InvalidTokenError, ExpiredSignatureError, ImmatureSignatureError
import base64
import json
import hashlib
import time
from typing import Optional, Tuple

from src.WebApi.Config.AuthorizationConfig import get_jwt_configuration
from src.Application.Common.ISO20022 import ResArgumentException


obj_logger = logging.getLogger("JwtAuthMiddleware")


class JwtAuthMiddleware(BaseHTTPMiddleware):
    """
    Middleware para validación automática de JWT.

    
    Valida tokens JWT firmados con RSA y opcionalmente cifrados con AES,

    """
    
    def __init__(self, app):
        """
        Inicializa el middleware de autenticación JWT.
        
        Args:
            app: Aplicación FastAPI.
        """
        super().__init__(app)
        
        self._jwt_config = get_jwt_configuration()
        
        # Cache de tokens validados (memoria local)
        # Formato: {token_hash: (payload, timestamp)}
        # Ciclo de vida del cache:
        # 1. Auto-limpieza: Tokens expirados se eliminan en _get_cached_token() (TTL check)
        # 2. Auto-limpieza: FIFO eviction cuando se alcanza _cache_max_size en _cache_token()
        # 3. Manual: cleanup_cache() disponible para shutdown (opcional - GC lo maneja)
        self._token_cache = {}
        self._cache_lock = asyncio.Lock()
        self._cache_ttl = 300  # 5 minutos (300 segundos)
        self._cache_max_size = 1000  # Máximo 1000 tokens en cache
        
        # Rutas excluidas de validación JWT
        self._lst_rutas_excluidas = [
            "/health",
            "/metrics",
            "/docs",
            "/redoc",
            "/openapi.json",
            "/auth/login",           # Endpoint de login no requiere JWT
            "/auth/refresh"          # Refresh token tiene su propia validación
        ]
        
        if self._jwt_config.is_jwt_enabled():
            obj_logger.info("JwtAuthMiddleware inicializado - JWT habilitado")
        else:
            obj_logger.warning("JwtAuthMiddleware inicializado - JWT deshabilitado (configuración incompleta)")
    
    def cleanup_cache(self) -> None:
        """Limpia el cache de tokens en memoria."""
        self._token_cache.clear()
    
    async def dispatch(self, request: Request, call_next):
        """
        Intercepta todas las peticiones HTTP para validar JWT.
        
        Args:
            request (Request): Petición HTTP entrante.
            call_next (Callable): Siguiente handler en la cadena.
        
        Returns:
            Response: Respuesta HTTP (continúa si JWT válido, error 401 si inválido).
        """
        # Log de entrada para debugging
        
        # Si JWT está deshabilitado, permitir todas las peticiones
        if not self._jwt_config.is_jwt_enabled():
            return await call_next(request)
        
        # Rutas excluidas
        if self._get_es_ruta_excluida(request.url.path):
            return await call_next(request)
        
        # Verificar configuración JWT
        config_response = self._check_jwt_configuration()
        if config_response:
            return config_response
        
        # Extraer y validar token
        str_token = self._extract_token_from_request(request)
        if str_token is None:
            return self._get_crear_respuesta_error(
                str_info_adicional="Token JWT requerido en header: Authorization Bearer <token>",
                int_status_code=401,
                str_id_servidor="Unauthorized"
            )
        
        # Procesar JWT y continuar request
        return await self._process_jwt_and_continue(request, call_next, str_token)
    
    def _check_jwt_configuration(self):
        """Verifica si JWT está correctamente configurado."""
        if not self._jwt_config.is_jwt_enabled():
            config_error = self._jwt_config.get_config_error()
            obj_logger.error(f"JWT mal configurado: {config_error}")
            return self._get_crear_respuesta_error(
                str_info_adicional=f"Configuración JWT inválida: {config_error}. Contacte al administrador del sistema.",
                int_status_code=500,
                str_id_servidor="JwtConfigError"
            )
        return None
    
    def _extract_token_from_request(self, request: Request):
        """Extrae el token JWT del header Authorization Bearer."""
        str_auth_header = request.headers.get("Authorization", "")
        
        if not str_auth_header.startswith("Bearer "):
            obj_logger.warning(f"JWT ausente o formato inválido: {request.url.path}")
            return None
        
        return str_auth_header.replace("Bearer ", "")
    
    async def _process_jwt_and_continue(self, request: Request, call_next, str_token: str):
        """Procesa el JWT, lo valida/cachea y continúa con el request."""
        try:
            # Obtener y validar payload (con cache)
            dic_payload = await self._get_or_validate_token(str_token)
            
            # Inyectar datos en request.state
            self._inject_jwt_into_request_state(request, dic_payload)
            
            
            return await call_next(request)
            
        except ExpiredSignatureError:
            return self._handle_expired_token_error(request)
        except ImmatureSignatureError as e:
            return self._handle_immature_signature_error(request, e)
        except InvalidTokenError as e:
            return self._handle_invalid_token_error(request, str_token, e)
        except Exception as e:
            return self._handle_unexpected_error(request, e)
    
    async def _get_or_validate_token(self, str_token: str) -> dict:
        """Obtiene token del cache o lo valida si no existe."""
        token_hash = self._get_token_hash(str_token)
        
        async with self._cache_lock:
            cached_payload = self._get_cached_token(token_hash)
            if cached_payload:
                return cached_payload
        
        # Validación fuera del lock
        dic_payload = self._validate_jwt_token(str_token)
        
        async with self._cache_lock:
            self._cache_token(token_hash, dic_payload)
        
        return dic_payload
    
    def _inject_jwt_into_request_state(self, request: Request, dic_payload: dict):
        """Inyecta datos del JWT en request.state para acceso posterior."""
        request.state.jwt_payload = dic_payload
        request.state.authenticated = True
        request.state.user_id = dic_payload.get("sub")
        request.state.username = dic_payload.get("username") or dic_payload.get("name")
        request.state.roles = dic_payload.get("role") or dic_payload.get("roles", [])
    
    def _handle_expired_token_error(self, request: Request):
        """Maneja error de token expirado."""
        obj_logger.warning(f"JWT expirado: {request.url.path}")
        return self._get_crear_respuesta_error(
            str_info_adicional="Token expirado - Por favor, inicia sesión nuevamente",
            int_status_code=401,
            str_id_servidor="TokenExpired"
        )
    
    def _handle_immature_signature_error(self, request: Request, error: ImmatureSignatureError):
        """Maneja error de token con iat futuro (clock skew)."""
        leeway = self._jwt_config.clock_skew_leeway
        obj_logger.error(f"JWT con iat futuro: {request.url.path} - Error: {str(error)}")
        obj_logger.error(f"El token tiene un 'iat' (issued at) en el FUTURO (más de {leeway} segundos adelante)")
        obj_logger.error(f"Causa probable: Reloj del servidor emisor está adelantado >{leeway} segundos")
        obj_logger.error("Solución: Sincronizar relojes entre servidores usando NTP")
        
        return self._get_crear_respuesta_error(
            str_info_adicional=f"Token inválido: {str(error)} - Reloj del servidor emisor >{leeway}s adelantado. Sincronizar NTP",
            int_status_code=401,
            str_id_servidor="ClockSkewError"
        )
    
    def _handle_invalid_token_error(self, _request: Request, str_token: str, error: InvalidTokenError):
        """Maneja error de token inválido con diagnóstico."""
        # Intentar decodificar sin verificar para diagnóstico
        self._log_token_diagnostics(str_token, error)
        
        obj_logger.error(f"Token recibido (primeros 100 chars): {str_token[:100]}...")
        obj_logger.error(f"Algoritmo esperado: RS256, Issuer esperado: {self._jwt_config.issuer}")
        
        return self._get_crear_respuesta_error(
            str_info_adicional=f"Token inválido: {str(error)}",
            int_status_code=401,
            str_id_servidor="InvalidToken"
        )
    
    def _log_token_diagnostics(self, str_token: str, error: Exception):
        """Decodifica token sin verificar para logging de diagnóstico."""
        try:
            import json
            import base64
            from datetime import datetime
            
            parts = str_token.split('.')
            if len(parts) >= 2:
                payload_bytes = base64.urlsafe_b64decode(parts[1] + '==')
                payload = json.loads(payload_bytes)
                iat = payload.get('iat')
                exp = payload.get('exp')
                now = datetime.now().timestamp()
                
                obj_logger.error(f"JWT inválido - Error: {str(error)}")
                obj_logger.error(f"Token iat: {iat} ({datetime.fromtimestamp(iat) if iat else 'N/A'})")
                obj_logger.error(f"Token exp: {exp} ({datetime.fromtimestamp(exp) if exp else 'N/A'})")
                obj_logger.error(f"Servidor now: {now} ({datetime.fromtimestamp(now)})")
                obj_logger.error(f"Diferencia iat-now: {iat - now if iat else 'N/A'} segundos")
        except Exception:
            obj_logger.error(f"JWT inválido - Error: {str(error)}")
    
    def _handle_unexpected_error(self, request: Request, error: Exception):
        """Maneja errores inesperados durante validación JWT."""
        obj_logger.error(f"Error inesperado validando JWT: {request.url.path} - {str(error)}")
        return self._get_crear_respuesta_error(
            str_info_adicional="Error en autenticación",
            int_status_code=500,
            str_id_servidor="AuthenticationError"
        )
    
    def _validate_jwt_token(self, str_token: str) -> dict:
        """
        Valida JWT con RSA
        Soporta tokens JWE (cifrados) y JWS (solo firmados).
        
        Args:
            str_token (str): Token JWT a validar.
        
        Returns:
            dict: Payload decodificado del token.
        
        Raises:
            jwt.ExpiredSignatureError: Si el token ha expirado.
            jwt.InvalidTokenError: Si el token es inválido.
        """
        # Detectar si el token es JWE (cifrado) o JWS (solo firmado)
        # JWE tiene 5 partes separadas por punto, JWS tiene 3 partes
        partes_token = str_token.split('.')
        
        if len(partes_token) == 5:
            # Es un token JWE (cifrado) - Primero descifrar con AES
            str_token = self._descifrar_jwe_token(str_token)
        
        # Obtener clave pública RSA en formato PEM para PyJWT
        pem_public_key = self._jwt_config.get_rsa_public_key_pem()
        
        if not pem_public_key:
            raise InvalidTokenError("JWT public key not configured")
        
        # Validar JWT con RSA-256 y parámetros de seguridad
        dic_payload = jwt.decode(
            str_token,
            pem_public_key,
            algorithms=["RS256"],
            issuer=self._jwt_config.issuer,
            options={
                "verify_signature": True,
                "verify_exp": True,
                "verify_iss": True,
                "verify_aud": False,
                "require_exp": True,
                "require_iat": True
            },
            leeway=self._jwt_config.clock_skew_leeway
        )
        
        return dic_payload
    
    def _descifrar_jwe_token(self, str_jwe_token: str) -> str:
        """
        Descifra un token JWE (JSON Web Encryption) usando AES.
        
        Args:
            str_jwe_token (str): Token JWE cifrado.
        
        Returns:
            str: Token JWS (firmado pero no cifrado) listo para validar.
        
        Raises:
            InvalidTokenError: Si el token no puede ser descifrado.
        """
        try:
            from jwcrypto import jwe, jwk
            
            # Obtener clave AES de la configuración (ya es bytes)
            aes_key = self._jwt_config.get_aes_key()
            
            if not aes_key:
                raise InvalidTokenError("AES key not configured for JWE decryption")
            
            
            # Crear JWK desde la clave AES (aes_key ya es bytes)
            key = jwk.JWK(kty="oct", k=base64.urlsafe_b64encode(aes_key).decode().rstrip('='))
            
            # Descifrar el token JWE
            jwe_token = jwe.JWE()
            jwe_token.deserialize(str_jwe_token)
            jwe_token.decrypt(key)
            
            # Retornar el payload descifrado (que es un JWT/JWS)
            return jwe_token.payload.decode('utf-8')
            
        except ImportError:
            raise InvalidTokenError("jwcrypto library not installed - required for JWE token decryption")
        except Exception as e:
            obj_logger.error(f"Error descifrando token JWE: {str(e)}")
            raise InvalidTokenError(f"Failed to decrypt JWE token: {str(e)}")
    
    def _get_token_hash(self, str_token: str) -> str:
        """
        Genera hash SHA-256 del token para usar como clave de cache.
        
        Args:
            str_token (str): Token JWT/JWE completo.
        
        Returns:
            str: Hash SHA-256 del token (hexadecimal).
        """
        return hashlib.sha256(str_token.encode('utf-8')).hexdigest()
    
    def _get_cached_token(self, token_hash: str) -> Optional[dict]:
        """
        Busca token validado en cache de memoria.
        
        Args:
            token_hash (str): Hash SHA-256 del token.
        
        Returns:
            Optional[dict]: Payload del token si está en cache y no expiró, None en caso contrario.
        """
        if token_hash in self._token_cache:
            payload, timestamp = self._token_cache[token_hash]
            
            # Verificar si el cache entry no ha expirado
            if time.time() - timestamp < self._cache_ttl:
                return payload
            
            # Cache expirado - eliminar
            del self._token_cache[token_hash]
        
        return None
    
    def _cache_token(self, token_hash: str, payload: dict) -> None:
        """
        Cachea token validado en memoria.
        
        Args:
            token_hash (str): Hash SHA-256 del token.
            payload (dict): Payload decodificado del token.
        """
        # Limitar tamaño del cache (FIFO simple)
        if len(self._token_cache) >= self._cache_max_size:
            # Eliminar el más antiguo (primer elemento)
            oldest_key = next(iter(self._token_cache))
            del self._token_cache[oldest_key]
        
        # Agregar nuevo token al cache
        self._token_cache[token_hash] = (payload, time.time())
    
    def _get_es_ruta_excluida(self, str_ruta: str) -> bool:
        """
        Verifica si una ruta está excluida de validación JWT.
        
        Args:
            str_ruta (str): Ruta de la petición.
        
        Returns:
            bool: True si la ruta está excluida.
        """
        return any(str_ruta.startswith(str_exc) for str_exc in self._lst_rutas_excluidas)
    
    def _get_crear_respuesta_error(
        self,
        str_info_adicional: str,
        int_status_code: int,
        str_id_servidor: str
    ) -> JSONResponse:
        """
        Crea una respuesta de error estandarizada.
        
        Args:
            str_info_adicional (str): Mensaje descriptivo del error.
            int_status_code (int): Código HTTP del error.
            str_id_servidor (str): Identificador del servidor o tipo de error.
        
        Returns:
            JSONResponse: Respuesta JSON con estructura de error.
        """
        obj_respuesta = ResArgumentException(
            dt_res_fecha_msj_crea=datetime.now(),
            str_res_estado_transaccion="ERR",
            str_res_codigo=str(int_status_code),
            str_res_id_servidor=str_id_servidor,
            str_res_info_adicional=str_info_adicional
        )
        
        return JSONResponse(
            status_code=int_status_code,
            content=obj_respuesta.model_dump(mode='json'),
            media_type="application/json; charset=UTF-8"
        )
