"""
Puerto (interfaz) para servicios de criptografía.
Permite al Domain usar cifrado sin depender de Infrastructure.
"""
from abc import ABC, abstractmethod
from typing import Optional


class ICryptographyService(ABC):
    """
    Interfaz para servicios de cifrado/descifrado.
    
    Implementaciones en Infrastructure deben proveer cifrado AES-256-CBC
    u otros algoritmos seguros.
    """
    
    @staticmethod
    @abstractmethod
    def encrypt(str_data: str, str_key: str) -> str:
        """
        Cifra un string usando la clave proporcionada.
        
        Args:
            str_data: Datos en texto plano a cifrar.
            str_key: Clave de cifrado.
            
        Returns:
            str: Datos cifrados (base64 u otro encoding seguro).
            
        Raises:
            Exception: Si el cifrado falla.
        """
        pass
    
    @staticmethod
    @abstractmethod
    def decrypt(str_encrypted_data: str, str_key: str) -> str:
        """
        Descifra un string usando la clave proporcionada.
        
        Args:
            str_encrypted_data: Datos cifrados a descifrar.
            str_key: Clave de descifrado.
            
        Returns:
            str: Datos descifrados en texto plano.
            
        Raises:
            Exception: Si el descifrado falla.
        """
        pass
    
    @staticmethod
    @abstractmethod
    def encrypt_bytes(bytes_data: bytes, str_key: str) -> bytes:
        """
        Cifra bytes usando la clave proporcionada.
        
        Args:
            bytes_data: Datos binarios a cifrar.
            str_key: Clave de cifrado.
            
        Returns:
            bytes: Datos cifrados.
            
        Raises:
            Exception: Si el cifrado falla.
        """
        pass
    
    @staticmethod
    @abstractmethod
    def decrypt_bytes(bytes_encrypted_data: bytes, str_key: str) -> bytes:
        """
        Descifra bytes usando la clave proporcionada.
        
        Args:
            bytes_encrypted_data: Datos cifrados a descifrar.
            str_key: Clave de descifrado.
            
        Returns:
            bytes: Datos descifrados.
            
        Raises:
            Exception: Si el descifrado falla.
        """
        pass
