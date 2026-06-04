from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any
import jwt
from jwt.exceptions import InvalidTokenError, ExpiredSignatureError
import logging

from src.Domain.Exceptions import ErrorValidacion


class JWTHandler:
    """Manejador de tokens JWT que proporciona operaciones de autenticación y autorización."""

    def __init__(
        self, 
        str_secret_key: str, 
        str_algorithm: str = "HS256",
        int_access_token_expire_minutes: int = 30,
        int_refresh_token_expire_days: int = 7
    ):
        """Inicializa el manejador JWT con configuración de seguridad.

        Args:
            str_secret_key (str): Clave secreta para firmar los tokens.
            str_algorithm (str, opcional): Algoritmo de firma. Por defecto, "HS256".
            int_access_token_expire_minutes (int, opcional): Minutos de expiración para tokens de acceso. Por defecto, 30.
            int_refresh_token_expire_days (int, opcional): Días de expiración para tokens de actualización. Por defecto, 7.

        Raises:
            ErrorValidacion: Si la clave secreta no cumple con los requisitos mínimos.
        """
        if not str_secret_key or len(str_secret_key) < 32:
            raise ErrorValidacion("La clave secreta debe tener al menos 32 caracteres")
        
        self.str_secret_key = str_secret_key
        self.str_algorithm = str_algorithm
        self.int_access_token_expire_minutes = int_access_token_expire_minutes
        self.int_refresh_token_expire_days = int_refresh_token_expire_days
        self._logger = logging.getLogger(__name__)

    def add_access_token(
        self, 
        dic_data: Dict[str, Any], 
        obj_expires_delta: Optional[timedelta] = None
    ) -> str:
        """Crea un token de acceso JWT con los datos proporcionados.

        Args:
            dic_data (Dict[str, Any]): Datos a incluir en el payload del token.
            obj_expires_delta (timedelta, opcional): Duración personalizada del token. Por defecto, usa la configuración.

        Returns:
            str: Token de acceso JWT generado.

        Raises:
            ErrorValidacion: Si ocurre un error al crear el token.
        """
        dic_to_encode = dic_data.copy()
        
        if obj_expires_delta:
            dtt_expire = datetime.now(timezone.utc) + obj_expires_delta
        else:
            dtt_expire = datetime.now(timezone.utc) + timedelta(minutes=self.int_access_token_expire_minutes)
        
        dic_to_encode.update({
            "exp": dtt_expire,
            "iat": datetime.now(timezone.utc),
            "type": "access"
        })
        
        try:
            str_encoded_jwt = jwt.encode(dic_to_encode, self.str_secret_key, algorithm=self.str_algorithm)
            
            
            return str_encoded_jwt
            
        except Exception as e:
            self._logger.error(f"Error creando access token: {str(e)}")
            raise ErrorValidacion(f"Error al crear token: {str(e)}")

    def add_refresh_token(
        self, 
        dic_data: Dict[str, Any]
    ) -> str:
        """Crea un token de actualización JWT con duración extendida.

        Args:
            dic_data (Dict[str, Any]): Datos a incluir en el payload del token.

        Returns:
            str: Token de actualización JWT generado.

        Raises:
            ErrorValidacion: Si ocurre un error al crear el token.
        """
        dic_to_encode = dic_data.copy()
        dtt_expire = datetime.now(timezone.utc) + timedelta(days=self.int_refresh_token_expire_days)
        
        dic_to_encode.update({
            "exp": dtt_expire,
            "iat": datetime.now(timezone.utc),
            "type": "refresh"
        })
        
        try:
            str_encoded_jwt = jwt.encode(dic_to_encode, self.str_secret_key, algorithm=self.str_algorithm)
            
            
            return str_encoded_jwt
            
        except Exception as e:
            self._logger.error(f"Error creando refresh token: {str(e)}")
            raise ErrorValidacion(f"Error al crear refresh token: {str(e)}")

    def get_token_payload(self, str_token: str) -> Dict[str, Any]:
        """Verifica y obtiene el payload decodificado de un token JWT.

        Args:
            str_token (str): Token JWT a verificar.

        Returns:
            Dict[str, Any]: Payload decodificado del token.

        Raises:
            ErrorValidacion: Si el token es inválido o ha expirado.
        """
        try:
            dic_payload = jwt.decode(
                str_token, 
                self.str_secret_key, 
                algorithms=[self.str_algorithm]
            )
            
            str_token_type = dic_payload.get("type")
            if not str_token_type:
                raise ErrorValidacion("Token sin tipo especificado")
            
            return dic_payload
            
        except ExpiredSignatureError:
            self._logger.warning("Token expirado")
            raise ErrorValidacion("Token expirado")
            
        except InvalidTokenError as e:
            self._logger.warning(f"Token inválido: {str(e)}")
            raise ErrorValidacion("Token inválido")
            
        except Exception as e:
            self._logger.error(f"Error verificando token: {str(e)}")
            raise ErrorValidacion(f"Error al verificar token: {str(e)}")

    def get_access_token_payload(self, str_token: str) -> Dict[str, Any]:
        """Verifica y obtiene el payload específico de un token de acceso.

        Args:
            str_token (str): Token de acceso JWT a verificar.

        Returns:
            Dict[str, Any]: Payload decodificado del token de acceso.

        Raises:
            ErrorValidacion: Si el token no es un token de acceso válido.
        """
        dic_payload = self.get_token_payload(str_token)
        
        if dic_payload.get("type") != "access":
            raise ErrorValidacion("Token no es un access token válido")
        
        return dic_payload

    def get_refresh_token_payload(self, str_token: str) -> Dict[str, Any]:
        """Verifica y obtiene el payload específico de un token de actualización.

        Args:
            str_token (str): Token de actualización JWT a verificar.

        Returns:
            Dict[str, Any]: Payload decodificado del token de actualización.

        Raises:
            ErrorValidacion: Si el token no es un token de actualización válido.
        """
        dic_payload = self.get_token_payload(str_token)
        
        if dic_payload.get("type") != "refresh":
            raise ErrorValidacion("Token no es un refresh token válido")
        
        return dic_payload

    def add_new_access_token_from_refresh(self, str_refresh_token: str) -> str:
        """Genera un nuevo token de acceso utilizando un token de actualización válido.

        Args:
            str_refresh_token (str): Token de actualización válido.

        Returns:
            str: Nuevo token de acceso generado.

        Raises:
            ErrorValidacion: Si el token de actualización es inválido.
        """
        dic_payload = self.get_refresh_token_payload(str_refresh_token)
        
        dic_new_token_data = {
            "sub": dic_payload.get("sub"),
            "username": dic_payload.get("username"),
            "roles": dic_payload.get("roles", [])
        }
        
        return self.add_access_token(dic_new_token_data)

    def get_token_info(self, str_token: str) -> Dict[str, Any]:
        """Obtiene información detallada del token sin validar su expiración.

        Args:
            str_token (str): Token JWT del cual obtener información.

        Returns:
            Dict[str, Any]: Información detallada del token.

        Raises:
            ErrorValidacion: Si ocurre un error al analizar el token.
        """
        try:
            dic_payload = jwt.decode(
                str_token, 
                self.str_secret_key, 
                algorithms=[self.str_algorithm],
                options={"verify_exp": False}
            )
            
            return {
                "str_user_id": dic_payload.get("sub"),
                "str_username": dic_payload.get("username"),
                "lst_roles": dic_payload.get("roles", []),
                "str_token_type": dic_payload.get("type"),
                "dtt_issued_at": datetime.fromtimestamp(dic_payload.get("iat", 0)),
                "dtt_expires_at": datetime.fromtimestamp(dic_payload.get("exp", 0)),
                "bln_is_expired": datetime.now(timezone.utc) > datetime.fromtimestamp(dic_payload.get("exp", 0))
            }
            
        except Exception as e:
            self._logger.error(f"Error obteniendo información del token: {str(e)}")
            raise ErrorValidacion(f"Error al analizar token: {str(e)}")
