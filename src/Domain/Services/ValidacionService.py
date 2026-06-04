from __future__ import annotations
from typing import Tuple, Optional
import logging
import re

from src.Domain.Exceptions import ErrorValidacion
from src.Domain.Constants import ConstantesValidacion, MensajesValidacion

# Constante para extraer solo dígitos (remueve todo no-dígito)
_REGEX_NON_DIGIT = r'\D'


class ServicioValidacion:
    """Servicio de validaciones centralizadas de reglas de negocio.

    Responsabilidades:
    - Validar umbrales de confianza [0.0, 1.0]
    - Validar dimensiones y areas de detecciones
    - Validar porcentajes y ratios
    - Evitar duplicacion de logica de validacion
    """

    def __init__(self):
        """Inicializa servicio de validacion."""
        self._logger = logging.getLogger(__name__)

    @staticmethod
    def validar_umbral_confianza(
        flt_valor: Optional[float], 
        str_nombre_campo: str = "umbral de confianza"
    ) -> Optional[float]:
        """Valida que un umbral de confianza este en el rango valido [0.0, 1.0].

        Args:
            flt_valor (float, opcional): Valor del umbral a validar.
            str_nombre_campo (str): Nombre descriptivo del campo para mensajes de error.

        Returns:
            float | None: El valor validado o None si no se proporciono.

        Raises:
            ErrorValidacion: Si el valor esta fuera del rango permitido.
        """
        # Si es None, retornar None (se usará valor del .env)
        if flt_valor is None:
            return None
        
        if not isinstance(flt_valor, (int, float)):
            raise ErrorValidacion(
                f"{str_nombre_campo} debe ser un numero, recibido: {type(flt_valor).__name__}"
            )
        
        if not (ConstantesValidacion.FLT_CONFIANZA_MINIMA <= flt_valor <= ConstantesValidacion.FLT_CONFIANZA_MAXIMA):
            raise ErrorValidacion(
                f"{str_nombre_campo} {MensajesValidacion.MSG_FUERA_RANGO.format(min=ConstantesValidacion.FLT_CONFIANZA_MINIMA, max=ConstantesValidacion.FLT_CONFIANZA_MAXIMA)}, recibido: {flt_valor}"
            )
        
        return float(flt_valor)
    
    @staticmethod
    def normalizar_texto_espanol(str_texto: str) -> str:
        """Normaliza texto español preservando Ñ/ñ y mayúsculas/minúsculas.
        
        Específico para validación de nombres/texto en español ecuatoriano.
        - NO convierte a minúsculas (preserva MAYÚSCULAS y minúsculas)
        - Remueve acentos/tildes preservando case (Á-A, á-a, É-E, é-e, etc.)
        - PRESERVA Ñ/ñ (importante para nombres ecuatorianos)
        - Remueve caracteres especiales y puntuación
        - Normaliza espacios múltiples a uno solo
        
        Ejemplos:
            "José PÉREZ" - "Jose PEREZ"
            "SÁNCHEZ MUÑOZ" - "SANCHEZ MUÑOZ"
            "María Eugenia" - "Maria Eugenia"
        
        Args:
            str_texto: Texto a normalizar
            
        Returns:
            Texto normalizado sin acentos pero preservando mayúsculas/minúsculas y Ñ
        """
        if not str_texto:
            return ""
        
        # Limpiar espacios iniciales/finales
        str_texto = str_texto.strip()
        
        # Mapeo manual de caracteres acentuados PRESERVANDO mayúsculas/minúsculas
        reemplazos = {
            # Minúsculas
            'á': 'a', 'é': 'e', 'í': 'i', 'ó': 'o', 'ú': 'u', 'ü': 'u',
            'à': 'a', 'è': 'e', 'ì': 'i', 'ò': 'o', 'ù': 'u',
            'â': 'a', 'ê': 'e', 'î': 'i', 'ô': 'o', 'û': 'u',
            'ä': 'a', 'ë': 'e', 'ï': 'i', 'ö': 'o',
            # MAYÚSCULAS (mantener como mayúsculas)
            'Á': 'A', 'É': 'E', 'Í': 'I', 'Ó': 'O', 'Ú': 'U', 'Ü': 'U',
            'À': 'A', 'È': 'E', 'Ì': 'I', 'Ò': 'O', 'Ù': 'U',
            'Â': 'A', 'Ê': 'E', 'Î': 'I', 'Ô': 'O', 'Û': 'U',
            'Ä': 'A', 'Ë': 'E', 'Ï': 'I', 'Ö': 'O',
        }
        
        for acento, sin_acento in reemplazos.items():
            str_texto = str_texto.replace(acento, sin_acento)
        
        # Remover puntuación y caracteres especiales (preservando letras, números, espacios, guiones, newlines)
        # \w incluye a-z, A-Z, 0-9, _ y ñ/Ñ en regex Python con locale español
        str_texto = re.sub(r'[^\w\s-]', ' ', str_texto)
        
        # Normalizar espacios horizontales múltiples a uno solo, PRESERVANDO \n
        # para que la segmentación por líneas funcione en validación de región
        str_texto = re.sub(r'[^\S\n]+', ' ', str_texto)
        
        # Limpiar espacios al inicio/final de cada línea
        str_texto = '\n'.join(line.strip() for line in str_texto.split('\n'))
        
        # Colapsar 3+ saltos de línea consecutivos a máximo 2
        str_texto = re.sub(r'\n{3,}', '\n\n', str_texto)
        
        # Limpiar espacios finales
        str_texto = str_texto.strip()
        
        return str_texto
    
    # ========== VALIDACION DE CEDULA Y RUC ECUATORIANO ==========
    
    @staticmethod
    def validar_cedula_ecuatoriana(str_cedula: str) -> bool:
        """Valida cédula ecuatoriana (10 dígitos, módulo 10).
        
        Reglas:
        - Normalizar entrada: quitar espacios/guiones, dejar solo dígitos.
        - Debe tener 10 dígitos exactos.
        - Provincia: primeros 2 dígitos entre 01-24 o 30 (extranjeros).
        - Tercer dígito 0-5 (persona natural).
        - Dígito verificador (módulo 10).
        
        Args:
            str_cedula: Cédula a validar (puede contener espacios/guiones).
            
        Returns:
            True si la cédula es válida.
        """
        # Normalizar: solo dígitos
        str_digitos = re.sub(_REGEX_NON_DIGIT, '', str_cedula)
        
        if len(str_digitos) != 10:
            return False
        
        # Provincia: primeros 2 dígitos
        int_provincia = int(str_digitos[:2])
        if not ((1 <= int_provincia <= 24) or int_provincia == 30):
            return False
        
        # Tercer dígito: 0-5 (persona natural)
        int_tercer = int(str_digitos[2])
        if int_tercer > 5:
            return False
        
        # Dígito verificador: módulo 10
        lst_coef = [2, 1, 2, 1, 2, 1, 2, 1, 2]
        int_suma = 0
        for i in range(9):
            int_prod = int(str_digitos[i]) * lst_coef[i]
            if int_prod >= 10:
                int_prod -= 9
            int_suma += int_prod
        
        int_check = (10 - (int_suma % 10)) % 10
        return int_check == int(str_digitos[9])
    
    @staticmethod
    def validar_ruc_ecuatoriano(str_ruc: str) -> bool:
        """Valida RUC ecuatoriano (13 dígitos).
        
        Según tercer dígito:
        A) 0-5: Persona natural (primeros 10 = cédula válida, últimos 3 >= 001)
        B) 9: Sociedad privada (módulo 11, verificador en posición 10)
        C) 6: Entidad pública (módulo 11, verificador en posición 9)
        
        Args:
            str_ruc: RUC a validar.
            
        Returns:
            True si el RUC es válido.
        """
        str_digitos = re.sub(_REGEX_NON_DIGIT, '', str_ruc)
        
        if len(str_digitos) != 13:
            return False
        
        int_provincia = int(str_digitos[:2])
        if not ((1 <= int_provincia <= 24) or int_provincia == 30):
            return False
        
        int_tercer = int(str_digitos[2])
        
        if 0 <= int_tercer <= 5:
            return ServicioValidacion._validar_ruc_persona_natural(str_digitos)
        if int_tercer == 9:
            return ServicioValidacion._validar_ruc_sociedad_privada(str_digitos)
        if int_tercer == 6:
            return ServicioValidacion._validar_ruc_entidad_publica(str_digitos)
        
        return False
    
    @staticmethod
    def _validar_ruc_persona_natural(str_digitos: str) -> bool:
        """Valida RUC persona natural: primeros 10 = cédula válida, establecimiento >= 001."""
        if not ServicioValidacion.validar_cedula_ecuatoriana(str_digitos[:10]):
            return False
        return int(str_digitos[10:13]) >= 1
    
    @staticmethod
    def _validar_ruc_sociedad_privada(str_digitos: str) -> bool:
        """Valida RUC sociedad privada (tercer dígito=9, módulo 11, verificador posición 10)."""
        lst_coef = [4, 3, 2, 7, 6, 5, 4, 3, 2]
        int_check = ServicioValidacion._calcular_digito_verificador_mod11(
            str_digitos, lst_coef, len(lst_coef)
        )
        if int_check is None or int_check != int(str_digitos[9]):
            return False
        return int(str_digitos[10:13]) >= 1
    
    @staticmethod
    def _validar_ruc_entidad_publica(str_digitos: str) -> bool:
        """Valida RUC entidad pública (tercer dígito=6, módulo 11, verificador posición 9)."""
        lst_coef = [3, 2, 7, 6, 5, 4, 3, 2]
        int_check = ServicioValidacion._calcular_digito_verificador_mod11(
            str_digitos, lst_coef, len(lst_coef)
        )
        if int_check is None or int_check != int(str_digitos[8]):
            return False
        return int(str_digitos[9:13]) >= 1
    
    @staticmethod
    def _calcular_digito_verificador_mod11(
        str_digitos: str, lst_coef: list, int_num_digitos: int
    ) -> Optional[int]:
        """Calcula dígito verificador módulo 11.
        
        Returns:
            Dígito verificador (0-9) o None si el resultado es inválido (10).
        """
        int_suma = sum(int(str_digitos[i]) * lst_coef[i] for i in range(int_num_digitos))
        int_residuo = int_suma % 11
        int_check = 11 - int_residuo
        if int_check == 11:
            return 0
        if int_check == 10:
            return None  # inválido
        return int_check
    
    @staticmethod
    def es_cedula_o_ruc_valido(str_numero: str) -> bool:
        """Verifica si un número es una cédula o RUC ecuatoriano válido.
        
        Args:
            str_numero: Número a validar (solo dígitos).
            
        Returns:
            True si es cédula (10 dígitos) o RUC (13 dígitos) válido.
        """
        str_digitos = re.sub(_REGEX_NON_DIGIT, '', str_numero)
        if len(str_digitos) == 10:
            return ServicioValidacion.validar_cedula_ecuatoriana(str_digitos)
        elif len(str_digitos) == 13:
            return ServicioValidacion.validar_ruc_ecuatoriano(str_digitos)
        return False
