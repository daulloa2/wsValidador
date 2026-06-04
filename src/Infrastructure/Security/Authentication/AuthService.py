from typing import Dict, Any, Optional, Tuple, List
from datetime import datetime, timedelta, timezone
import logging
import jwt
import base64
import os
from cryptography.fernet import Fernet
from dotenv import load_dotenv

from src.Infrastructure.Security.Authentication.JwtHandler import JWTHandler
from src.Infrastructure.Security.Authentication.PasswordHandler import PasswordHandler
from src.Domain.Exceptions import ErrorValidacion

# Load environment variables
load_dotenv()

class AuthService:
    """Servicio de aplicación que orquesta los procesos de autenticación y autorización."""

    def __init__(self, obj_jwt_handler: JWTHandler, obj_password_handler: PasswordHandler):
        """Inicializa el servicio de autenticación con los handlers necesarios.

        Args:
            obj_jwt_handler (JWTHandler): Handler para gestión de tokens JWT.
            obj_password_handler (PasswordHandler): Handler para gestión de contraseñas.

        Raises:
            ErrorValidacion: Si los handlers requeridos no son proporcionados.
        """
        if not obj_jwt_handler or not obj_password_handler:
            raise ErrorValidacion("Los handlers JWT y password son requeridos")
        
        self.obj_jwt_handler = obj_jwt_handler
        self.obj_password_handler = obj_password_handler
        # Usar JWT_SECRET_KEY
        self.secret_key = os.getenv("JWT_SECRET_KEY")
        self.issuer = os.getenv("JWT_ISSUER")
        self.key_token_pub = os.getenv("JWT_PUBLIC_KEY")
        self.key_encrypt_token = base64.urlsafe_b64encode(os.getenv("ENCRYPTION_KEY").encode())
        self.cipher = Fernet(self.key_encrypt_token)
        # Usar BASIC_AUTH_SISTEMA (unificado con BasicAuthMiddleware)
        self.basic_auth_key = os.getenv("BASIC_AUTH_SISTEMA")
        self._logger = logging.getLogger(__name__)

    def generate_jwt(self, dic_payload: dict, int_expiration_minutes: int = 60) -> str:
        """Genera un token JWT.

        Args:
            dic_payload (dict): Datos a incluir en el payload del token.
            int_expiration_minutes (int, opcional): Minutos hasta la expiración. Por defecto, 60.

        Returns:
            str: Token JWT generado.
        """
        dic_payload.update({
            "iss": self.issuer,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=int_expiration_minutes)
        })
        str_token = jwt.encode(dic_payload, self.secret_key, algorithm="HS256")
        return str_token

    def validate_jwt(self, str_token: str) -> dict:
        """Valida un token JWT.

        Args:
            str_token (str): Token JWT a validar.

        Returns:
            dict: Payload decodificado del token.

        Raises:
            ValueError: Si el token ha expirado o es inválido.
        """
        try:
            dic_decoded = jwt.decode(str_token, self.secret_key, algorithms=["HS256"], issuer=self.issuer)
            return dic_decoded
        except jwt.ExpiredSignatureError:
            raise ValueError("El token ha expirado")
        except jwt.InvalidTokenError:
            raise ValueError("Token inválido")

    def encrypt_data(self, str_data: str) -> str:
        """Encripta datos sensibles.

        Args:
            str_data (str): Datos a encriptar.

        Returns:
            str: Datos encriptados.
        """
        bytes_encrypted = self.cipher.encrypt(str_data.encode())
        return bytes_encrypted.decode()

    def decrypt_data(self, str_encrypted_data: str) -> str:
        """Desencripta datos sensibles.

        Args:
            str_encrypted_data (str): Datos encriptados a desencriptar.

        Returns:
            str: Datos desencriptados.
        """
        bytes_decrypted = self.cipher.decrypt(str_encrypted_data.encode())
        return bytes_decrypted.decode()

    def add_user_authentication(
        self, 
        str_username: str, 
        str_password: str,
        str_stored_password_hash: str,
        lst_user_roles: List[str] = None
    ) -> Dict[str, Any]:
        """Autentica un usuario y genera tokens de acceso y actualización.

        Args:
            str_username (str): Nombre de usuario.
            str_password (str): Contraseña proporcionada por el usuario.
            str_stored_password_hash (str): Hash de la contraseña almacenada.
            lst_user_roles (List[str], opcional): Roles asignados al usuario.

        Returns:
            Dict[str, Any]: Tokens generados y detalles de autenticación.

        Raises:
            ErrorValidacion: Si las credenciales son inválidas.
        """
        if not str_username or not str_password:
            raise ErrorValidacion("Usuario y contraseña son requeridos")
        
        bln_is_valid = self.obj_password_handler.get_password_verification(
            str_password, str_stored_password_hash
        )
        
        if not bln_is_valid:
            self._logger.warning(f"Intento de autenticación fallido para usuario: {str_username}")
            raise ErrorValidacion("Credenciales inválidas")
        
        dic_token_data = {
            "sub": str_username,
            "username": str_username,
            "roles": lst_user_roles or []
        }
        
        str_access_token = self.obj_jwt_handler.add_access_token(dic_token_data)
        str_refresh_token = self.obj_jwt_handler.add_refresh_token(dic_token_data)
        
        
        return {
            "str_access_token": str_access_token,
            "str_refresh_token": str_refresh_token,
            "str_token_type": "Bearer",
            "int_expires_in": self.obj_jwt_handler.int_access_token_expire_minutes * 60
        }

    def get_token_validation(self, str_token: str) -> Dict[str, Any]:
        """Valida un token de acceso y obtiene la información del usuario.

        Args:
            str_token (str): Token de acceso a validar.

        Returns:
            Dict[str, Any]: Información del usuario y estado del token.

        Raises:
            ErrorValidacion: Si el token es inválido.
        """
        if not str_token:
            raise ErrorValidacion("Token requerido")
        
        try:
            dic_payload = self.obj_jwt_handler.get_access_token_payload(str_token)
            
            return {
                "str_user_id": dic_payload.get("sub"),
                "str_username": dic_payload.get("username"),
                "lst_roles": dic_payload.get("roles", []),
                "bln_is_valid": True
            }
            
        except ErrorValidacion:
            return {
                "str_user_id": None,
                "str_username": None,
                "lst_roles": [],
                "bln_is_valid": False
            }

    def add_token_refresh(self, str_refresh_token: str) -> Dict[str, Any]:
        """Genera un nuevo token de acceso utilizando un token de actualización válido.

        Args:
            str_refresh_token (str): Token de actualización válido.

        Returns:
            Dict[str, Any]: Nuevo token de acceso y detalles.

        Raises:
            ErrorValidacion: Si el token de actualización es inválido.
        """
        if not str_refresh_token:
            raise ErrorValidacion("Refresh token requerido")
        
        try:
            str_new_access_token = self.obj_jwt_handler.add_new_access_token_from_refresh(str_refresh_token)
            
            return {
                "str_access_token": str_new_access_token,
                "str_token_type": "Bearer",
                "int_expires_in": self.obj_jwt_handler.int_access_token_expire_minutes * 60
            }
            
        except ErrorValidacion as e:
            self._logger.warning(f"Error renovando token: {str(e)}")
            raise

    def add_user_password(self, str_username: str, str_new_password: str) -> str:
        """Registra o actualiza la contraseña de un usuario con validación de fortaleza.

        Args:
            str_username (str): Nombre de usuario.
            str_new_password (str): Nueva contraseña a registrar.

        Returns:
            str: Hash de la nueva contraseña.

        Raises:
            ErrorValidacion: Si la contraseña no cumple con los requisitos de fortaleza.
        """
        if not str_username or not str_new_password:
            raise ErrorValidacion("Usuario y contraseña son requeridos")
        
        bln_is_valid, lst_errors = self.obj_password_handler.get_password_strength_validation(str_new_password)
        
        if not bln_is_valid:
            str_error_msg = f"Contraseña no cumple requisitos: {'; '.join(lst_errors)}"
            raise ErrorValidacion(str_error_msg)
        
        str_password_hash = self.obj_password_handler.add_password_hash(str_new_password)
        
        
        return str_password_hash

    def get_user_authorization(self, str_token: str, lst_required_roles: List[str]) -> bool:
        """Verifica si un usuario tiene autorización para acceder a un recurso específico.

        Args:
            str_token (str): Token de acceso del usuario.
            lst_required_roles (List[str]): Roles requeridos para el recurso.

        Returns:
            bool: True si el usuario tiene autorización, False en caso contrario.
        """
        try:
            dic_user_info = self.get_token_validation(str_token)
            
            if not dic_user_info["bln_is_valid"]:
                return False
            
            lst_user_roles = dic_user_info.get("lst_roles", [])
            
            # Si no se requieren roles específicos, token válido es suficiente
            if not lst_required_roles:
                return True
            
            # Verificar si el usuario tiene al menos uno de los roles requeridos
            bln_has_role = any(str_role in lst_user_roles for str_role in lst_required_roles)
            
            return bln_has_role
            
        except Exception as e:
            self._logger.error(f"Error verificando autorización: {str(e)}")
            return False

    def add_temp_user_password(self, str_username: str) -> Tuple[str, str]:
        """Genera una contraseña temporal para un usuario y retorna la contraseña y su hash.

        Args:
            str_username (str): Nombre de usuario.

        Returns:
            Tuple[str, str]: Contraseña temporal y su hash.

        Raises:
            ErrorValidacion: Si el nombre de usuario no es proporcionado.
        """
        if not str_username:
            raise ErrorValidacion("Usuario requerido")
        
        str_temp_password = self.obj_password_handler.add_temp_password()
        str_password_hash = self.obj_password_handler.add_password_hash(str_temp_password)
        
        
        return str_temp_password, str_password_hash

    def get_token_info(self, str_token: str) -> Dict[str, Any]:
        """Obtiene información detallada de un token sin validar su estado.

        Args:
            str_token (str): Token del cual obtener información.

        Returns:
            Dict[str, Any]: Información del token.

        Raises:
            ErrorValidacion: Si el token no es proporcionado.
        """
        if not str_token:
            raise ErrorValidacion("Token requerido")
        
        return self.obj_jwt_handler.get_token_info(str_token)

    def validate_basic_auth(self, str_provided_key: str) -> bool:
        """Valida la clave de autenticación básica proporcionada.

        Args:
            str_provided_key (str): Clave de autenticación básica.

        Returns:
            bool: True si la clave es válida, False en caso contrario.

        Raises:
            ValueError: Si la clave proporcionada es inválida.
        """
        if str_provided_key != self.basic_auth_key:
            raise ValueError("Clave de autenticación básica inválida")
        return True
