
"""
Servicio para manejo seguro de credenciales cifradas y descifrado de configuraciones.

Este modulo proporciona utilidades para cifrar y descifrar strings de conexion usando AES-GCM
(modo autenticado), con fallback AES-CBC para compatibilidad con datos cifrados previamente.
"""

import os
import base64
import json
import logging
from typing import Dict, Optional, Any
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import padding as crypto_padding

from src.Domain.Exceptions import ErrorProcesamiento

# Prefijo para distinguir datos cifrados con GCM vs CBC legacy
_PREFIJO_GCM = "GCMV1:"
_LONGITUD_NONCE_GCM = 12  # 96 bits (recomendado NIST)
_LONGITUD_TAG_GCM = 16    # 128 bits

class ServicioCifradoConexiones:
    """
    Servicio para descifrar strings de conexion cifrados desde variables de entorno.
    """
    
    def __init__(self, obj_config_redis=None):
        """
        Inicializa el servicio de cifrado.

        Args:
            obj_config_redis: Opcional, instancia de ConfiguracionRedis con las variables cargadas.
        """
        self.obj_logger = logging.getLogger(__name__)
        self.obj_config_redis = obj_config_redis
        
    def get_obtener_configuracion_redis(self) -> Dict[str, Any]:
        """
        Lee y descifra la configuracion de Redis desde variables de entorno o configuracion inyectada.

        Prioridad:
            1. Variables de entorno REDIS_CONNECTION/REDIS_TOKEN
            2. Config inyectado obj_config_redis

        Returns:
            Dict[str, Any]: Configuracion descifrada de Redis.

        Raises:
            ValueError: Si no se encuentra configuracion valida.
            Exception: Si ocurre un error durante el descifrado.
        """
        str_redis_connection = None
        str_redis_token = None
        
        # PRIORIDAD 1: Variables de entorno
        str_redis_connection = os.getenv("REDIS_CONNECTION")
        str_redis_token = os.getenv("REDIS_TOKEN")
        if str_redis_connection and str_redis_token:
            self.obj_logger.debug("Usando configuración Redis desde variables de entorno")
        
        # PRIORIDAD 2: Config inyectado
        if (not str_redis_connection or not str_redis_token) and self.obj_config_redis:
            str_redis_connection = self.obj_config_redis.str_redis_connection
            str_redis_token = self.obj_config_redis.str_redis_token
            if str_redis_connection and str_redis_token:
                self.obj_logger.debug("Usando configuración Redis desde ConfiguracionRedis inyectado")
        
        if not str_redis_connection or not str_redis_token:
            raise ValueError(
                "Configuración Redis no encontrada. Verifica variables REDIS_CONNECTION/REDIS_TOKEN"
            )
        
        try:
            # Descifrar el string de conexión (sin prefijo !CIF!)
            str_descifrado = self._descifrar_string(str_redis_connection, str_redis_token)
            
            # Parsear JSON
            dic_config = json.loads(str_descifrado)
            
            # Validar campos requeridos
            if "server" not in dic_config:
                raise ValueError("Campo 'server' no encontrado en configuración Redis")
            
            # Valores por defecto
            dic_config.setdefault("database", 0)
            dic_config.setdefault("connectTimeout", 5000)
            dic_config.setdefault("syncTimeout", 1000)
            
            return dic_config
            
        except json.JSONDecodeError as exc:
            self.obj_logger.error(f"Error parseando JSON de configuración Redis: {exc}")
            raise ValueError(f"Formato JSON inválido en configuración Redis: {exc}")
            
        except Exception as exc:
            self.obj_logger.error(f"Error descifrando configuración Redis: {exc}")
            raise
    
    def _descifrar_string(self, str_cifrado: str, str_token: str) -> str:
        """
        Descifra un string cifrado. Detecta automáticamente el formato:

        Args:
            str_cifrado (str): String cifrado en base64.
            str_token (str): Token de cifrado como string (usado directamente en UTF-8).

        Returns:
            str: String descifrado.

        Raises:
            ErrorProcesamiento: Si ocurre un error durante el descifrado.
        """
        try:
            str_cifrado = self._normalizar_cadena_cifrada(str_cifrado)
            bytes_clave = str_token.encode('utf-8')
            if len(bytes_clave) not in [16, 24, 32]:
                raise ValueError(
                    f"La clave debe tener 16, 24 o 32 bytes. Actual: {len(bytes_clave)} bytes"
                )

            prefijo_cif = "IUNJRiE"
            if str_cifrado.startswith(prefijo_cif + _PREFIJO_GCM):
                str_cifrado = str_cifrado[len(prefijo_cif):]
            
            # Detectar formato: GCM (nuevo) vs CBC (legacy)
            if str_cifrado.startswith(_PREFIJO_GCM):
                return self._descifrar_aes_gcm(str_cifrado, bytes_clave)
            
            return self._descifrar_aes_cbc_legacy(str_cifrado, bytes_clave)
            
        except ErrorProcesamiento:
            raise
        except Exception as exc:
            self.obj_logger.error("Error en descifrado: %s", exc)
            raise ErrorProcesamiento(f"Error descifrando string: {exc}")

    def _normalizar_cadena_cifrada(self, str_cadena: str) -> str:
        """Normaliza cadenas cifradas serializadas en JSON o .env.

        Casos soportados:
        - Secuencias JSON escapadas: \u002B (+), \u002F (/), \u003D (=)
        - Saltos de línea y espacios accidentales
        - Comillas envolventes
        """
        if str_cadena is None:
            return ""

        str_normalizada = str(str_cadena).strip().strip('"').strip("'")

        dic_reemplazos = {
            "\\u002B": "+",
            "\\u002b": "+",
            "\\u002F": "/",
            "\\u002f": "/",
            "\\u003D": "=",
            "\\u003d": "=",
        }

        for str_origen, str_destino in dic_reemplazos.items():
            str_normalizada = str_normalizada.replace(str_origen, str_destino)

        # Base64 no debe contener espacios/saltos de línea.
        str_normalizada = "".join(str_normalizada.split())
        return str_normalizada
    
    def _descifrar_aes_gcm(self, str_cifrado: str, bytes_clave: bytes) -> str:
        """Descifra datos en formato AES-GCM (GCMV1:base64(nonce+tag+ciphertext))."""
        str_payload = str_cifrado[len(_PREFIJO_GCM):]
        bytes_datos = base64.b64decode(str_payload)
        
        # Extraer nonce (12 bytes) + tag (16 bytes) + ciphertext
        bytes_nonce = bytes_datos[:_LONGITUD_NONCE_GCM]
        bytes_tag = bytes_datos[_LONGITUD_NONCE_GCM:_LONGITUD_NONCE_GCM + _LONGITUD_TAG_GCM]
        bytes_cifrado = bytes_datos[_LONGITUD_NONCE_GCM + _LONGITUD_TAG_GCM:]
        
        obj_aesgcm = AESGCM(bytes_clave)
        # En cryptography, el tag se concatena al ciphertext para decrypt
        bytes_descifrado = obj_aesgcm.decrypt(bytes_nonce, bytes_cifrado + bytes_tag, None)
        
        return bytes_descifrado.decode('utf-8')
    
    def _descifrar_aes_cbc_legacy(self, str_cifrado: str, bytes_clave: bytes) -> str:
        """Descifra datos en formato AES-CBC legacy (compatibilidad con sistemas externos .NET)."""
        # Remover prefijo !CIF! (base64 = "IUNJRiE") si existe
        prefijo_cif = "IUNJRiE"
        if str_cifrado.startswith(prefijo_cif):
            str_cifrado = str_cifrado[len(prefijo_cif):]

        bytes_iv = bytes(16)
        bytes_cifrado = base64.b64decode(str_cifrado)
        
        cipher = Cipher(
            algorithms.AES(bytes_clave),
            modes.CBC(bytes_iv), 
            backend=default_backend()
        )
        decryptor = cipher.decryptor()
        bytes_descifrado = decryptor.update(bytes_cifrado) + decryptor.finalize()
        
        unpadder = crypto_padding.PKCS7(128).unpadder()
        bytes_sin_padding = unpadder.update(bytes_descifrado) + unpadder.finalize()
        
        return bytes_sin_padding.decode('utf-8')
    
    def get_cifrar_aes_gcm(self, str_plano: str, str_token: str, bln_agregar_prefijo: bool = True) -> str:
        """
        Cifra un string usando AES-GCM (cifrado autenticado).

        Formato de salida: GCMV1:base64(nonce + tag + ciphertext)
        - nonce: 12 bytes aleatorios (NIST recomendado)
        - tag: 16 bytes de autenticación
        - ciphertext: datos cifrados

        Args:
            str_plano (str): String a cifrar (tipicamente JSON).
            str_token (str): Token de cifrado como string (se usa en UTF-8).
            bln_agregar_prefijo (bool): Si True, agrega prefijo "IUNJRiE" adicional.

        Returns:
            str: String cifrado en formato GCMV1:base64(...).

        Raises:
            ErrorProcesamiento: Si ocurre un error durante el cifrado.
        """
        try:
            bytes_clave = str_token.encode('utf-8')
            
            if len(bytes_clave) not in [16, 24, 32]:
                raise ValueError(f"Clave inválida: debe tener 16/24/32 bytes. Actual: {len(bytes_clave)} bytes")
            
            # Generar nonce aleatorio (12 bytes = 96 bits, recomendado NIST para GCM)
            bytes_nonce = os.urandom(_LONGITUD_NONCE_GCM)
            
            # Cifrar con AES-GCM (cifrado autenticado: confidencialidad + integridad)
            obj_aesgcm = AESGCM(bytes_clave)
            bytes_cifrado_con_tag = obj_aesgcm.encrypt(bytes_nonce, str_plano.encode('utf-8'), None)
            
            # En cryptography, encrypt() retorna ciphertext + tag concatenados
            # Separar para formato explícito: nonce + tag + ciphertext
            bytes_cifrado = bytes_cifrado_con_tag[:-_LONGITUD_TAG_GCM]
            bytes_tag = bytes_cifrado_con_tag[-_LONGITUD_TAG_GCM:]
            
            # Ensamblar: nonce(12) + tag(16) + ciphertext
            bytes_payload = bytes_nonce + bytes_tag + bytes_cifrado
            str_cifrado = _PREFIJO_GCM + base64.b64encode(bytes_payload).decode('utf-8')
            
            # Prefijo !CIF! adicional si se solicita
            if bln_agregar_prefijo:
                PREFIJO_CIF = "IUNJRiE"
                str_cifrado = PREFIJO_CIF + str_cifrado
            
            return str_cifrado
            
        except Exception as exc:
            self.obj_logger.error(f"Error cifrando AES-GCM: {exc}")
            raise ErrorProcesamiento(f"Error cifrando string: {exc}")
