"""
Utilidad para redactar datos sensibles en logs.

Este modulo provee funciones para enmascarar datos sensibles antes de registrarlos.

Campos sensibles redactados:
    - Tokens de autenticacion (JWT, API keys)
    - Passwords y credenciales
    - Datos personales (DNI, email, telefono)
    - Documentos en base64 (solo prefijo)
    - Numeros de tarjetas de credito
"""

import re
from typing import Any, Dict, List, Union, Optional


class LogRedactor:
    """
    Redacta informacion sensible de logs para evitar exposicion de datos.
    """
    
    # Patrones de campos sensibles (case-insensitive)
    SENSITIVE_FIELDS = {
        'password', 'contrasena', 'pwd', 'passwd',
        'token', 'jwt', 'api_key', 'apikey', 'secret',
        'authorization', 'auth',
        'documento_base64', 'str_documento_base64',
        'tarjeta', 'card_number', 'cvv', 'pin',
        'dni', 'passport', 'ssn',
        'private_key', 'privatekey'
    }
    
    # Patrones de valores sensibles (regex)
    SENSITIVE_VALUE_PATTERNS = {
        'email': re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'),
        'phone': re.compile(r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b'),
        'credit_card': re.compile(r'\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b'),
        'jwt_token': re.compile(r'eyJ[A-Za-z0-9_-]*\.eyJ[A-Za-z0-9_-]*\.[A-Za-z0-9_-]*'),
    }
    
    REDACTED_PLACEHOLDER = "[REDACTED]"
    BASE64_PREFIX_LENGTH = 20  # Mostrar solo primeros 20 caracteres de base64
    
    @staticmethod
    def redact_dict(data: Dict[str, Any], deep_copy: bool = True) -> Dict[str, Any]:
        """
        Redacta campos sensibles en un diccionario.

        Args:
            data (dict): Diccionario con posibles campos sensibles.
            deep_copy (bool): Si True, crea una copia profunda antes de redactar.

        Returns:
            dict: Diccionario con campos sensibles redactados.
        """
        if deep_copy:
            import copy
            data = copy.deepcopy(data)
        
        return LogRedactor._redact_dict_recursive(data)
    
    @staticmethod
    def _redact_dict_recursive(data: Any) -> Any:
        """
        Redacta recursivamente estructuras anidadas.
        """
        if isinstance(data, dict):
            redacted = {}
            for key, value in data.items():
                # Redactar por nombre de campo
                if LogRedactor._is_sensitive_field(key):
                    redacted[key] = LogRedactor._redact_value(value, key)
                else:
                    # Recursión para valores anidados
                    redacted[key] = LogRedactor._redact_dict_recursive(value)
            return redacted
        
        elif isinstance(data, (list, tuple)):
            return [LogRedactor._redact_dict_recursive(item) for item in data]
        
        else:
            return data
    
    @staticmethod
    def _is_sensitive_field(field_name: str) -> bool:
        """
        Verifica si un nombre de campo es sensible.
        """
        field_lower = field_name.lower()
        return any(sensitive in field_lower for sensitive in LogRedactor.SENSITIVE_FIELDS)
    
    @staticmethod
    def _redact_value(value: Any, field_name: str) -> Optional[str]:
        """
        Redacta un valor sensible segun su tipo.
        """
        if value is None:
            return None
        
        # Redacción especial para base64 (mostrar prefijo)
        if 'base64' in field_name.lower() and isinstance(value, str):
            if len(value) > LogRedactor.BASE64_PREFIX_LENGTH:
                return f"{value[:LogRedactor.BASE64_PREFIX_LENGTH]}...[REDACTED {len(value)} chars]"
            return LogRedactor.REDACTED_PLACEHOLDER
        
        # Redacción estándar para otros campos sensibles
        return LogRedactor.REDACTED_PLACEHOLDER
    
    @staticmethod
    def redact_string(text: str) -> str:
        """
        Redacta patrones sensibles en una cadena de texto.

        Args:
            text (str): Texto que puede contener informacion sensible.

        Returns:
            str: Texto con patrones sensibles redactados.
        """
        if not isinstance(text, str):
            return text
        
        redacted = text
        
        # Redactar emails (mantener dominio para debugging)
        redacted = LogRedactor.SENSITIVE_VALUE_PATTERNS['email'].sub(
            lambda m: f"***@{m.group().split('@')[1]}", redacted
        )
        
        # Redactar teléfonos (mantener últimos 4 dígitos)
        redacted = LogRedactor.SENSITIVE_VALUE_PATTERNS['phone'].sub(
            lambda m: f"***-***-{m.group()[-4:]}", redacted
        )
        
        # Redactar tarjetas de crédito (mantener últimos 4 dígitos)
        redacted = LogRedactor.SENSITIVE_VALUE_PATTERNS['credit_card'].sub(
            lambda m: f"****-****-****-{m.group()[-4:]}", redacted
        )
        
        # Redactar JWT tokens completamente
        redacted = LogRedactor.SENSITIVE_VALUE_PATTERNS['jwt_token'].sub(
            LogRedactor.REDACTED_PLACEHOLDER, redacted
        )
        
        return redacted
    
    @staticmethod
    def redact_exception(exc: Exception) -> str:
        """
        Redacta informacion sensible de mensajes de excepcion.

        Args:
            exc (Exception): Excepcion que puede contener informacion sensible.

        Returns:
            str: Mensaje de excepcion redactado.
        """
        exc_message = str(exc)
        return LogRedactor.redact_string(exc_message)
    
    @staticmethod
    def safe_repr(obj: Any, max_length: int = 100) -> str:
        """
        Representacion segura de un objeto para logs.

        Args:
            obj (Any): Objeto a representar.
            max_length (int): Longitud maxima de la representacion.

        Returns:
            str: Representacion segura del objeto.
        """
        if isinstance(obj, dict):
            redacted = LogRedactor.redact_dict(obj, deep_copy=False)
            repr_str = str(redacted)
        elif isinstance(obj, str):
            repr_str = LogRedactor.redact_string(obj)
        else:
            repr_str = str(obj)
        
        # Truncar si es muy largo
        if len(repr_str) > max_length:
            return f"{repr_str[:max_length]}...[TRUNCATED]"
        
        return repr_str


# Funciones de conveniencia para uso directo

def redact_for_logging(data: Dict | str | Exception | Any) -> Dict | str:
    """
    Redacta datos antes de hacer logging.

    Args:
        data (dict | str | Exception | Any): Dato que puede contener informacion sensible.

    Returns:
        dict | str: Dato redactado listo para logging.
    """
    if isinstance(data, dict):
        return LogRedactor.redact_dict(data)
    elif isinstance(data, str):
        return LogRedactor.redact_string(data)
    elif isinstance(data, Exception):
        return LogRedactor.redact_exception(data)
    else:
        return LogRedactor.safe_repr(data)



def safe_log_dict(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Alias para redact_dict con mejor nombre semantico.

    Args:
        data (dict): Diccionario a redactar.

    Returns:
        dict: Diccionario redactado.
    """
    return LogRedactor.redact_dict(data)
