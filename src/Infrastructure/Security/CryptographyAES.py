"""
Implementacion de servicio de cifrado y descifrado AES.

Este modulo proporciona utilidades para cifrado y descifrado usando AES
en modo GCM (AEAD) con derivacion de clave SHA-256.
"""

import base64
import hashlib
import logging
import os
from typing import Optional
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

from src.Domain.Ports.CryptographyPort import ICryptographyService

logger = logging.getLogger(__name__)

# Prefijo de version para distinguir formato GCM vs CBC legacy
_VERSION_GCM = b'\x02'
_GCM_NONCE_SIZE = 12
_GCM_TAG_SIZE = 16


class CryptographyAES(ICryptographyService):
    """
    Servicio de cifrado y descifrado AES.

    Implementa:
        - AES-256-GCM (Galois/Counter Mode) - AEAD con autenticidad e integridad.
        - Derivacion de clave SHA-256 (32 bytes nativos = AES-256).
        - Nonce aleatorio de 12 bytes generado por os.urandom().
        - Formato v2: [0x02][Nonce 12B][Ciphertext][Tag 16B] en Base64.
        - Compatibilidad backward: decrypt auto-detecta CBC legacy (MD5 key).
    """

    @staticmethod
    def encrypt(str_input: str, str_passphrase: str, int_key_size: Optional[int] = None) -> str:
        """
        Encripta un string usando AES-256-GCM (AEAD) con clave derivada SHA-256.

        Args:
            str_input (str): String a encriptar.
            str_passphrase (str): Passphrase para generar la clave (SHA-256).
            int_key_size (int, opcional): Reservado para compatibilidad de interfaz.

        Returns:
            str: String encriptado en Base64 con formato v2 GCM: [0x02][Nonce][Ciphertext][Tag].

        Raises:
            ValueError: Si ocurre un error durante la encriptacion.
        """
        if not str_input:
            return str_input

        try:
            bytes_key = CryptographyAES._create_sha256_hash(str_passphrase)
            bytes_nonce = os.urandom(_GCM_NONCE_SIZE)
            obj_cipher = AES.new(bytes_key, AES.MODE_GCM, nonce=bytes_nonce)

            bytes_plaintext = str_input.encode('utf-8')
            bytes_ciphertext, bytes_tag = obj_cipher.encrypt_and_digest(bytes_plaintext)

            # Formato v2: version_byte + nonce + ciphertext + tag
            bytes_result = _VERSION_GCM + bytes_nonce + bytes_ciphertext + bytes_tag

            return base64.b64encode(bytes_result).decode('utf-8')

        except Exception as exc:
            raise ValueError(f"Error encriptando string: {exc}") from exc

    @staticmethod
    def decrypt(str_input: str, str_passphrase: str, int_key_size: Optional[int] = None) -> str:
        """
        Desencripta un string. Auto-detecta formato v2 GCM o v1 CBC legacy.

        Estrategia de compatibilidad:
            1. Si el primer byte es 0x02 - AES-256-GCM con SHA-256 key.
            2. Caso contrario → AES-256-CBC legacy con MD5 key (backward compatible).

        Args:
            str_input (str): String encriptado en Base64.
            str_passphrase (str): Passphrase para generar la clave.
            int_key_size (int, opcional): Reservado para compatibilidad de interfaz.

        Returns:
            str: String desencriptado.

        Raises:
            ValueError: Si ocurre un error durante la desencriptacion.
        """
        if not str_input:
            return str_input

        try:
            bytes_full_cipher = base64.b64decode(str_input)

            # Auto-detectar formato por version byte
            if len(bytes_full_cipher) > 0 and bytes_full_cipher[0:1] == _VERSION_GCM:
                return CryptographyAES._decrypt_gcm(bytes_full_cipher, str_passphrase)
            else:
                return CryptographyAES._decrypt_cbc_legacy(bytes_full_cipher, str_passphrase)

        except Exception as exc:
            raise ValueError(f"Error desencriptando string: {exc}") from exc

    @staticmethod
    def _decrypt_gcm(bytes_full_cipher: bytes, str_passphrase: str) -> str:
        """
        Desencripta formato v2 AES-256-GCM.

        Formato: [0x02 (1B)][Nonce (12B)][Ciphertext (variable)][Tag (16B)]

        Args:
            bytes_full_cipher: Datos cifrados completos (sin Base64).
            str_passphrase: Passphrase para SHA-256 key derivation.

        Returns:
            str: Texto desencriptado.
        """
        bytes_key = CryptographyAES._create_sha256_hash(str_passphrase)

        # Extraer componentes GCM
        bytes_nonce = bytes_full_cipher[1:1 + _GCM_NONCE_SIZE]
        bytes_tag = bytes_full_cipher[-_GCM_TAG_SIZE:]
        bytes_ciphertext = bytes_full_cipher[1 + _GCM_NONCE_SIZE:-_GCM_TAG_SIZE]

        obj_cipher = AES.new(bytes_key, AES.MODE_GCM, nonce=bytes_nonce)
        bytes_plaintext = obj_cipher.decrypt_and_verify(bytes_ciphertext, bytes_tag)

        return bytes_plaintext.decode('utf-8')

    @staticmethod
    def _decrypt_cbc_legacy(bytes_full_cipher: bytes, str_passphrase: str) -> str:
        """
        Desencripta formato v1 AES-256-CBC legacy (MD5 key derivation).

        Formato legacy: [IV (16B)][Ciphertext + PKCS7]
        Mantenido SOLO para descifrar datos existentes cifrados por versiones anteriores.

        Args:
            bytes_full_cipher: Datos cifrados completos (sin Base64).
            str_passphrase: Passphrase para MD5 key derivation (legacy).

        Returns:
            str: Texto desencriptado.
        """
        logger.warning(
            "Descifrado CBC legacy detectado (MD5 key derivation). "
            "Considerar re-cifrar con formato GCM v2 para mayor seguridad."
        )
        # nosec B303, B324 - MD5 legacy fallback
        bytes_key = CryptographyAES._create_md5_hash_legacy(str_passphrase)

        bytes_iv = bytes_full_cipher[:16]
        bytes_cipher = bytes_full_cipher[16:]

        # nosec B413 - AES-CBC legacy
        obj_cipher = AES.new(bytes_key, AES.MODE_CBC, bytes_iv)  # NOSONAR
        bytes_plaintext = unpad(obj_cipher.decrypt(bytes_cipher), AES.block_size)

        return bytes_plaintext.decode('utf-8')

    @staticmethod
    def _create_md5_hash_legacy(str_input: str) -> bytes:
        """
        Crea un hash MD5 del input string.

        Args:
            str_input (str): String a hashear.

        Returns:
            bytes: Hash MD5 de 32 bytes (formato hex string uppercase convertido a UTF-8 bytes).
        """
        bytes_input = str_input.encode('ascii')

        # nosec B303, B324 - MD5 legacy only
        obj_md5 = hashlib.md5(usedforsecurity=False)
        obj_md5.update(bytes_input)
        bytes_hash = obj_md5.digest()

        str_hex = ''.join(f'{byte:02X}' for byte in bytes_hash)
        bytes_key = str_hex.encode('utf-8')

        return bytes_key

    @staticmethod
    def encrypt_bytes(bytes_data: bytes, str_key: str) -> bytes:
        """
        Cifra bytes usando AES-256-GCM con clave derivada por SHA-256.

        Args:
            bytes_data (bytes): Datos binarios a cifrar.
            str_key (str): Passphrase para generar la clave (SHA-256).

        Returns:
            bytes: Datos cifrados con formato [0x02][Nonce][Ciphertext][Tag].

        Raises:
            ValueError: Si ocurre un error durante el cifrado.
        """
        if not bytes_data:
            return bytes_data

        try:
            bytes_key = CryptographyAES._create_sha256_hash(str_key)
            bytes_nonce = os.urandom(_GCM_NONCE_SIZE)
            obj_cipher = AES.new(bytes_key, AES.MODE_GCM, nonce=bytes_nonce)
            bytes_ciphertext, bytes_tag = obj_cipher.encrypt_and_digest(bytes_data)
            return _VERSION_GCM + bytes_nonce + bytes_ciphertext + bytes_tag
        except Exception as exc:
            raise ValueError(f"Error cifrando bytes: {exc}") from exc

    @staticmethod
    def decrypt_bytes(bytes_encrypted_data: bytes, str_key: str) -> bytes:
        """
        Descifra bytes. Auto-detecta formato v2 GCM o v1 CBC legacy.

        Args:
            bytes_encrypted_data (bytes): Datos cifrados.
            str_key (str): Passphrase para generar la clave.

        Returns:
            bytes: Datos descifrados.

        Raises:
            ValueError: Si ocurre un error durante el descifrado.
        """
        if not bytes_encrypted_data:
            return bytes_encrypted_data

        try:
            # Auto-detectar formato por version byte
            if len(bytes_encrypted_data) > 0 and bytes_encrypted_data[0:1] == _VERSION_GCM:
                return CryptographyAES._decrypt_bytes_gcm(bytes_encrypted_data, str_key)
            else:
                return CryptographyAES._decrypt_bytes_cbc_legacy(bytes_encrypted_data, str_key)
        except Exception as exc:
            raise ValueError(f"Error descifrando bytes: {exc}") from exc

    @staticmethod
    def _decrypt_bytes_gcm(bytes_encrypted_data: bytes, str_key: str) -> bytes:
        """Descifra bytes formato v2 AES-256-GCM."""
        bytes_key = CryptographyAES._create_sha256_hash(str_key)
        bytes_nonce = bytes_encrypted_data[1:1 + _GCM_NONCE_SIZE]
        bytes_tag = bytes_encrypted_data[-_GCM_TAG_SIZE:]
        bytes_ciphertext = bytes_encrypted_data[1 + _GCM_NONCE_SIZE:-_GCM_TAG_SIZE]
        obj_cipher = AES.new(bytes_key, AES.MODE_GCM, nonce=bytes_nonce)
        return obj_cipher.decrypt_and_verify(bytes_ciphertext, bytes_tag)

    @staticmethod
    def _decrypt_bytes_cbc_legacy(bytes_encrypted_data: bytes, str_key: str) -> bytes:
        """Descifra bytes formato v1 AES-256-CBC legacy (MD5 key)."""
        logger.warning("Descifrado bytes CBC legacy detectado (MD5 key derivation).")
        bytes_key = CryptographyAES._create_md5_hash_legacy(str_key)
        bytes_iv = bytes_encrypted_data[:16]
        bytes_cipher = bytes_encrypted_data[16:]
        obj_cipher = AES.new(bytes_key, AES.MODE_CBC, bytes_iv)  # NOSONAR
        return unpad(obj_cipher.decrypt(bytes_cipher), AES.block_size)

    @staticmethod
    def _create_sha256_hash(str_input: str) -> bytes:
        """
        Crea un hash SHA-256 del input string para derivacion de clave AES-256.

        Produce 32 bytes nativos = clave AES-256 directa (sin conversion hex).

        Args:
            str_input (str): String a hashear.

        Returns:
            bytes: Hash SHA-256 de 32 bytes.
        """
        bytes_input = str_input.encode('utf-8')
        obj_sha256 = hashlib.sha256()
        obj_sha256.update(bytes_input)
        return obj_sha256.digest()

    @staticmethod
    def encrypt_secure(str_input: str, str_passphrase: str) -> str:
        """
        Encripta usando AES-256-GCM con SHA-256 key derivation.

        NOTA: A partir de v1.2.0, encrypt() ya usa GCM+SHA-256 por defecto.
        Este metodo se mantiene como alias por compatibilidad de interfaz.

        Args:
            str_input (str): String a encriptar.
            str_passphrase (str): Passphrase para generar la clave.

        Returns:
            str: String encriptado en Base64 formato GCM v2.
        """
        return CryptographyAES.encrypt(str_input, str_passphrase)

    @staticmethod
    def decrypt_secure(str_input: str, str_passphrase: str) -> str:
        """
        Desencripta usando auto-deteccion GCM/CBC.

        NOTA: A partir de v1.2.0, decrypt() ya soporta auto-deteccion.
        Este metodo se mantiene como alias por compatibilidad de interfaz.

        Args:
            str_input (str): String encriptado en Base64.
            str_passphrase (str): Passphrase para generar la clave.

        Returns:
            str: String desencriptado.
        """
        return CryptographyAES.decrypt(str_input, str_passphrase)

    @staticmethod
    def generar_llave_hexadecimal(int_longitud: int) -> str:
        """
        Genera una llave hexadecimal aleatoria.

        Args:
            int_longitud (int): Longitud de la llave en bytes.

        Returns:
            str: String hexadecimal en uppercase.
        """
        bytes_random = os.urandom(int_longitud)
        return ''.join(f'{byte:02X}' for byte in bytes_random)


# Alias para compatibilidad con código existente
class ResGetKeys:
    """
    Clase auxiliar para representar el resultado de obtener llaves de cifrado.
    """

    def __init__(self, str_llave_simetrica: str):
        """
        Inicializa la clase con la llave simetrica.

        Args:
            str_llave_simetrica (str): Llave simetrica generada.
        """
        self.str_llave_simetrica = str_llave_simetrica
