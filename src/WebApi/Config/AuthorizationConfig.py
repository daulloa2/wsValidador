import os
from typing import Optional
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.backends import default_backend
import base64
import logging
from dotenv import load_dotenv

load_dotenv()

obj_logger = logging.getLogger("AuthorizationConfig")


class JwtConfiguration:
    """
    Configuración JWT 
    - issuer: Emisor del token JWT
    - KeyTokenPub: Clave pública RSA para validar firma JWT
    - KeyEncryptToken: Clave simétrica AES para descifrar JWT
    """
    
    def __init__(self):
        """Inicializa la configuración JWT desde variables de entorno."""
        # Leer desde .env
        self.jwt_enabled = os.getenv("JWT_ENABLED", "true").lower() == "true"
        self.issuer = os.getenv("JWT_ISSUER")
        self.key_token_pub = os.getenv("JWT_PUBLIC_KEY")       # RSA Public Key (base64)
        self.key_encrypt_token = os.getenv("ENCRYPTION_KEY")    # AES Symmetric Key
        
        # Clock skew tolerance (tolerancia de diferencia de tiempo entre servidores)
        try:
            self.clock_skew_leeway = int(os.getenv("JWT_CLOCK_SKEW_LEEWAY_SECONDS", "60"))
        except ValueError:
            self.clock_skew_leeway = 60  # Default: 60 segundos
            obj_logger.warning("JWT_CLOCK_SKEW_LEEWAY_SECONDS inválido, usando 60s por defecto")
        
        # Validaciones y manejo de errores resiliente
        self._config_error = None  # Almacenar error de configuración para reportar después
        
        if not self.issuer:
            self._config_error = "JWT_ISSUER no configurado"
            obj_logger.error(f" {self._config_error}")
            self._rsa_public_key = None
            self._aes_key = None
            return
        
        if not self.key_token_pub:
            self._config_error = "JWT_PUBLIC_KEY no configurado"
            obj_logger.error(f" {self._config_error}")
            self._rsa_public_key = None
            self._aes_key = None
            return
        
        if not self.key_encrypt_token:
            self._config_error = "ENCRYPTION_KEY no configurado"
            obj_logger.error(f" {self._config_error}")
            self._rsa_public_key = None
            self._aes_key = None
            return
        
        # Cargar clave pública RSA
        try:
            self._rsa_public_key = self._load_rsa_public_key()
        except Exception as e:
            self._config_error = f"JWT_PUBLIC_KEY inválida: {str(e)}"
            obj_logger.error(f" {self._config_error}")
            self._rsa_public_key = None
            self._aes_key = None
            return
        
        self._aes_key = self.key_encrypt_token.encode('utf-8')
    
    def _load_rsa_public_key(self):
        """
        Carga la clave pública RSA desde base64.
        
        Returns:
            RSAPublicKey: Clave pública RSA.
        
        Raises:
            ValueError: Si la clave no puede ser cargada.
        """
        try:
            # Agregar padding de base64 si es necesario (debe ser múltiplo de 4)
            key_b64 = self.key_token_pub
            padding_needed = len(key_b64) % 4
            if padding_needed:
                key_b64 += '=' * (4 - padding_needed)
            
            # Decodificar base64
            public_key_bytes = base64.b64decode(key_b64)
            
            # Cargar clave DER (equivalente a ImportSubjectPublicKeyInfo)
            public_key = serialization.load_der_public_key(
                public_key_bytes,
                backend=default_backend()
            )
            
            return public_key
            
        except Exception as e:
            obj_logger.error(f"JWT_PUBLIC_KEY inválida (longitud: {len(self.key_token_pub)} caracteres)")
            obj_logger.error("La clave debe ser una clave pública RSA válida en formato base64")
            raise ValueError(f"Error loading RSA public key: {e}")
    
    def get_rsa_public_key(self):
        """
        Retorna la clave pública RSA para validación de firma JWT.
        
        Returns:
            RSAPublicKey | None: Clave pública RSA o None si no está configurada.
        """
        return self._rsa_public_key
    
    def get_rsa_public_key_pem(self) -> Optional[bytes]:
        """
        Retorna la clave pública RSA en formato PEM para PyJWT.
        
        Returns:
            bytes | None: Clave pública en formato PEM o None si no está configurada.
        """
        if not self._rsa_public_key:
            return None
        
        try:
            pem_public_key = self._rsa_public_key.public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo
            )
            return pem_public_key
        except Exception as e:
            obj_logger.error(f"Error convirtiendo RSA a PEM: {e}")
            return None
    
    def get_aes_key(self) -> Optional[bytes]:
        """
        Retorna la clave AES para descifrado de JWT.
        
        Returns:
            bytes | None: Clave AES o None si no está configurada.
        """
        return self._aes_key
    
    def validate_token_parameters(self) -> dict:
        """
        Retorna parámetros de validación JWT
        
        Returns:
            dict: Parámetros de validación JWT.
        """
        return {
            "verify_signature": True,
            "verify_exp": True,
            "verify_iss": True,
            "verify_aud": False,  
            "iss": self.issuer,
            "algorithms": ["RS256"],  # RSA signature (IssuerSigningKey)
            "options": {
                "verify_signature": True,
                "verify_exp": True,
                "require_exp": True,
                "require_iat": True,
                "leeway": self.clock_skew_leeway
            }
        }
    
    def is_jwt_enabled(self) -> bool:
        """
        Verifica si la autenticación JWT está completamente configurada.
        
        Returns:
            bool: True si JWT está configurado correctamente, False si hay errores.
        """
        if not self.jwt_enabled:
            return False
        
        return self._config_error is None and self._rsa_public_key is not None
    
    def get_config_error(self) -> Optional[str]:
        """
        Retorna el error de configuración JWT si existe.
        
        Returns:
            Optional[str]: Mensaje de error o None si no hay errores.
        """
        return self._config_error


# ============================================================================
# Singleton pattern
# ============================================================================

_jwt_config: Optional[JwtConfiguration] = None


def get_jwt_configuration() -> JwtConfiguration:
    """
    Obtiene la configuración JWT singleton.
    
    Returns:
        JwtConfiguration: Instancia única de la configuración JWT.
    """
    global _jwt_config
    if _jwt_config is None:
        _jwt_config = JwtConfiguration()
        if _jwt_config.is_jwt_enabled():
            obj_logger.info(" AuthorizationConfig inicializado - JWT completamente configurado")
        else:
            obj_logger.warning(" AuthorizationConfig inicializado - JWT parcialmente configurado")
    return _jwt_config


def reset_jwt_configuration():
    """
    Resetea la configuración JWT (útil para testing).
    """
    global _jwt_config
    _jwt_config = None


# ============================================================================
# Configuración de políticas de autorización
# ============================================================================

class AuthorizationPolicies:
    """
    Define políticas de autorización por roles.
    """
    
    # Roles disponibles
    ROLE_INVITADO_INTERNO = "InvitadoInterno"
    ROLE_SOCIO = "Socio"
    ROLE_USUARIO = "Usuario"
    ROLE_INVITADO_EXTERNO = "InvitadoExterno"
    
    @staticmethod
    def get_invitado_interno_policy() -> dict:
        """
        Política para InvitadoInterno.

        Returns:
            dict: Configuración de la política.
        """
        return {
            "name": "InvitadoInternoPolicy",
            "required_roles": [AuthorizationPolicies.ROLE_INVITADO_INTERNO],
            "require_authenticated": True
        }
    
    @staticmethod
    def get_all_policies() -> list[dict]:
        """
        Retorna todas las políticas de autorización disponibles.
        
        Returns:
            list[dict]: Lista de políticas.
        """
        return [
            AuthorizationPolicies.get_invitado_interno_policy()
        ]
