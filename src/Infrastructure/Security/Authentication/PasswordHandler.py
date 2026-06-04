import re
from typing import Tuple, List
from passlib.context import CryptContext
import logging

from src.Domain.Exceptions import ErrorValidacion


class PasswordHandler:
    """Manejador de contraseñas que proporciona operaciones de hashing y validación seguras."""

    def __init__(self):
        """Inicializa el manejador de contraseñas con configuración de seguridad bcrypt."""
        self.pwd_context = CryptContext(
            schemes=["bcrypt"],
            deprecated="auto",
            bcrypt__rounds=12
        )
        self._logger = logging.getLogger(__name__)

    def add_password_hash(self, str_password: str) -> str:
        """Genera un hash seguro de una contraseña utilizando bcrypt.

        Args:
            str_password (str): Contraseña en texto plano.

        Returns:
            str: Hash seguro de la contraseña.

        Raises:
            ErrorValidacion: Si la contraseña está vacía o ocurre un error.
        """
        if not str_password:
            raise ErrorValidacion("La contraseña no puede estar vacía")
        
        try:
            str_hashed = self.pwd_context.hash(str_password)
            
            
            return str_hashed
            
        except Exception as e:
            self._logger.error(f"Error hasheando contraseña: {str(e)}")
            raise ErrorValidacion(f"Error al procesar contraseña: {str(e)}")

    def get_password_verification(self, str_plain_password: str, str_hashed_password: str) -> bool:
        """Verifica si una contraseña en texto plano coincide con su hash almacenado.

        Args:
            str_plain_password (str): Contraseña en texto plano.
            str_hashed_password (str): Hash almacenado de la contraseña.

        Returns:
            bool: True si la contraseña coincide con el hash, False en caso contrario.
        """
        if not str_plain_password or not str_hashed_password:
            return False
        
        try:
            bln_is_valid = self.pwd_context.verify(str_plain_password, str_hashed_password)
            
            
            return bln_is_valid
            
        except Exception as e:
            self._logger.error(f"Error verificando contraseña: {str(e)}")
            return False

    def get_password_strength_validation(self, str_password: str) -> Tuple[bool, List[str]]:
        """Valida la fortaleza de una contraseña según políticas de seguridad establecidas.

        Args:
            str_password (str): Contraseña a validar.

        Returns:
            Tuple[bool, List[str]]: True si la contraseña es válida, lista de errores en caso contrario.
        """
        if not str_password:
            return False, ["La contraseña no puede estar vacía"]
        
        lst_errors = []
        
        if len(str_password) < 8:
            lst_errors.append("La contraseña debe tener al menos 8 caracteres")
        
        if len(str_password) > 128:
            lst_errors.append("La contraseña no puede exceder 128 caracteres")
        
        if not re.search(r'[a-z]', str_password):
            lst_errors.append("La contraseña debe contener al menos una letra minúscula")
        
        if not re.search(r'[A-Z]', str_password):
            lst_errors.append("La contraseña debe contener al menos una letra mayúscula")
        
        if not re.search(r'\d', str_password):
            lst_errors.append("La contraseña debe contener al menos un número")
        
        if not re.search(r'[!@#$%^&*()_+\-=\[\]{};:"\\|,.<>?]', str_password):
            lst_errors.append("La contraseña debe contener al menos un carácter especial")
        
        lst_common_patterns = [
            "password", "123456", "qwerty", "admin", "letmein", 
            "welcome", "monkey", "dragon", "pass", "master"
        ]
        
        str_password_lower = str_password.lower()
        for str_pattern in lst_common_patterns:
            if str_pattern in str_password_lower:
                lst_errors.append(f"La contraseña no debe contener patrones comunes como '{str_pattern}'")
                break
        
        if self._get_has_repetitive_sequences(str_password):
            lst_errors.append("La contraseña no debe contener secuencias repetitivas")
        
        bln_is_valid = len(lst_errors) == 0
        
        return bln_is_valid, lst_errors

    def get_needs_rehash(self, str_hashed_password: str) -> bool:
        """Verifica si un hash de contraseña necesita ser actualizado por cambios de configuración.

        Args:
            str_hashed_password (str): Hash de la contraseña a verificar.

        Returns:
            bool: True si el hash necesita ser actualizado, False en caso contrario.
        """
        try:
            return self.pwd_context.needs_update(str_hashed_password)
        except Exception:
            return True

    def add_temp_password(self, int_length: int = 12) -> str:
        """Genera una contraseña temporal segura con la longitud especificada.

        Args:
            int_length (int, opcional): Longitud de la contraseña. Por defecto, 12.

        Returns:
            str: Contraseña temporal generada.
        """
        import secrets
        import string
        
        if int_length < 8:
            int_length = 8
        
        str_alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
        
        while True:
            str_password = ''.join(secrets.choice(str_alphabet) for _ in range(int_length))
            
            bln_is_valid, _ = self.get_password_strength_validation(str_password)
            if bln_is_valid:
                return str_password

    def _get_has_repetitive_sequences(self, str_password: str) -> bool:
        """Verifica si la contraseña contiene secuencias de caracteres repetitivas.

        Args:
            str_password (str): Contraseña a analizar.

        Returns:
            bool: True si contiene secuencias repetitivas, False en caso contrario.
        """
        for int_i in range(len(str_password) - 2):
            if str_password[int_i] == str_password[int_i + 1] == str_password[int_i + 2]:
                return True
        
        for int_i in range(len(str_password) - 2):
            if str_password[int_i:int_i+3].isdigit():
                lst_nums = [int(x) for x in str_password[int_i:int_i+3]]
                if (lst_nums[1] == lst_nums[0] + 1 and lst_nums[2] == lst_nums[1] + 1) or \
                   (lst_nums[1] == lst_nums[0] - 1 and lst_nums[2] == lst_nums[1] - 1):
                    return True
        
        return False
