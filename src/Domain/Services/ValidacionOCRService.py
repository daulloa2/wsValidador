from __future__ import annotations
from typing import List, Dict, Any, Optional, Tuple
import logging
import time

from rapidfuzz import fuzz
from src.Domain.Entities.ResultadoOCR import (
    ResultadoOCR,
    CoincidenciaTitulo,
    CoincidenciaFraseClave,
    MetricasValidacion,
    ConfiguracionValidacion,
    EstadoValidacion,
    TipoCoincidencia
)
from src.Domain.Constants.DomainConstants import (
    ConstantesOCR,
    MensajesValidacionOCR,
    MensajesResultado
)
from src.Domain.Services.ValidacionService import ServicioValidacion

# Mapa de confusiones OCR comunes: caracteres que Tesseract confunde con dígitos.
# Usado como fallback cuando la extracción pura de dígitos no genera suficientes
# caracteres para coincidir con la longitud esperada de cédula/RUC.
_DICT_OCR_LETRA_A_DIGITO = {
    # Sustituciones conservadoras: solo grafías muy similares al dígito destino.
    # Se aplican únicamente cuando la ventana candidata ya tiene ≥40% dígitos
    # y al menos 3 dígitos reales (ver _filtrar_y_puntuar_candidato).
    'O': '0', 'o': '0', 'Q': '0',   # formas redondeadas → 0
    'I': '1', 'l': '1',               # trazos verticales  → 1
    'Z': '2', 'z': '2',               # zigzag             → 2
    'S': '5', 's': '5',               # curva S            → 5
    'G': '6',                          # curva G            → 6
    'B': '8',                          # doble bucle        → 8
    'g': '9', 'q': '9',               # cola inferior      → 9
    # REMOVIDOS por alto riesgo de falsos positivos:
    # 'D': '0'  — "D" aparece en nombres/palabras comunes (DAVID, DE, etc.)
    # 'T': '7'  — "T" aparece en artículos y nombres (THE, TOMAS, etc.)
}


class ValidacionOCRService:
    """
    Servicio de negocio unificado para validacion OCR y validacion documental.
    
    FUSIONA: ValidacionOCRService + ServicioValidacionDocumental (antes separados)
    
    Responsabilidades:
    - Validar calidad de texto extraido por OCR
    - Normalizar texto en español (delega a ValidacionService)
    - Calcular metricas de calidad OCR
    - Filtrar detecciones por umbral de confianza
    - Evaluar y clasificar calidad de resultados
    - Validacion documental fuzzy (titulo + frases clave) usando rapidfuzz
    - Busqueda difusa tolerante a errores OCR
    """
    
    def __init__(self, dic_configuracion_negocio: Optional[Dict[str, Any]] = None):
        """
        Inicializa servicio con configuracion de reglas de negocio.
        
        Args:
            dic_configuracion_negocio: Parametros de validacion y umbrales
        """
        self._logger = logging.getLogger(__name__)
        self.dic_configuracion = dic_configuracion_negocio or {}
        
        self.flt_umbral_confianza_min = self.dic_configuracion.get(
            "flt_umbral_confianza_minima",
            ConstantesOCR.FLT_CONFIANZA_OCR_PREDETERMINADA
        )
        
        self.int_min_caracteres = self.dic_configuracion.get(
            "int_min_caracteres",
            ConstantesOCR.INT_MIN_CARACTERES_TEXTO
        )
    
    def _parsear_paginas(self, str_paginas: str) -> List[int]:
        """
        Parsea string de páginas en formato '1', '1-3', '1,3,5' a lista de números.
        
        Args:
            str_paginas: String con formato de páginas
            
        Returns:
            Lista de números de página (1-indexed)
        """
        lst_paginas = []
        
        if str_paginas == "-1":
            return [1]  # Primera página por defecto
        
        for parte in str_paginas.split(','):
            parte = parte.strip()
            if '-' in parte:
                inicio, fin = map(int, parte.split('-'))
                lst_paginas.extend(range(inicio, fin + 1))
            else:
                lst_paginas.append(int(parte))
        
        return lst_paginas
    
    def add_validar_resultado_ocr(
        self,
        obj_resultado: ResultadoOCR,
        flt_umbral_confianza: Optional[float] = None
    ) -> Tuple[bool, str]:
        """
        Valida un resultado OCR completo.
        
        Args:
            obj_resultado: Resultado OCR a validar
            flt_umbral_confianza: Umbral de confianza (None usa el predeterminado)
            
        Returns:
            Tupla (bool valido, str mensaje)
        """
        try:
            flt_umbral = flt_umbral_confianza or self.flt_umbral_confianza_min
            
            if not obj_resultado.bln_procesamiento_exitoso:
                return False, f"Procesamiento OCR fallo: {obj_resultado.str_error or 'Error desconocido'}"
            
            if obj_resultado.int_total_caracteres < self.int_min_caracteres:
                return False, MensajesValidacionOCR.MSG_TEXTO_INSUFICIENTE.format(
                    min=self.int_min_caracteres
                )
            
            if obj_resultado.flt_confianza_promedio < flt_umbral:
                return False, MensajesValidacionOCR.MSG_CONFIANZA_BAJA.format(
                    confianza=obj_resultado.flt_confianza_promedio,
                    umbral=flt_umbral
                )
            
            if not obj_resultado.str_texto_completo or not obj_resultado.str_texto_completo.strip():
                return False, MensajesValidacionOCR.MSG_DOCUMENTO_SIN_TEXTO
            
            return True, "Validacion exitosa"
        
        except Exception as exc:
            self._logger.error(f"Error validando resultado OCR: {exc}", exc_info=True)
            return False, f"Error en validacion: {str(exc)}"
    
    # ========================================================================
    # SECCIÓN: VALIDACIÓN DOCUMENTAL FUZZY (título + frases clave)
    # FUSIONADO DE: ServicioValidacionDocumental (antes archivo separado)
    # ========================================================================
    
    def add_buscar_titulo(
        self,
        str_titulo_buscado: str,
        str_texto_documento: str,
        lst_texto_por_pagina: List[str],
        flt_umbral: float = 0.85,
        str_paginas: str = "-1"
    ) -> CoincidenciaTitulo:
        """
        Busca un título en el documento usando fuzzy matching con rapidfuzz.
        
        Args:
            str_titulo_buscado: Título esperado
            str_texto_documento: Texto completo del documento
            lst_texto_por_pagina: Lista de texto por página
            flt_umbral: Umbral mínimo de similitud (0.0-1.0)
            str_paginas: Páginas donde buscar: '-1' (primera), '1', '1-3', '1,3,5'
            
        Returns:
            CoincidenciaTitulo: Resultado de la búsqueda
        """
        str_titulo_normalizado = ServicioValidacion.normalizar_texto_espanol(
            str_titulo_buscado
        )
        
        str_texto_buscar = self._obtener_texto_busqueda_titulo(
            str_paginas, lst_texto_por_pagina, str_texto_documento
        )
        
        # Texto OCR ya viene normalizado desde el pipeline (ProcesamientoOCRService)
        str_texto_normalizado = str_texto_buscar
        
        int_ventana = len(str_titulo_buscado.split())
        resultado_busqueda = self._buscar_mejor_coincidencia_ventana(
            str_titulo_normalizado, str_texto_normalizado, int_ventana
        )
        
        if resultado_busqueda is None:
            return CoincidenciaTitulo(
                str_titulo_buscado=str_titulo_buscado,
                bln_encontrado=False
            )
        
        mejor_candidato, mejor_posicion, flt_similitud_candidato = resultado_busqueda
        bln_encontrado = flt_similitud_candidato >= flt_umbral
        flt_similitud = flt_similitud_candidato if bln_encontrado else 0.0
        str_tipo = self._get_determinar_tipo_coincidencia(flt_similitud)
        
        int_pagina = 1
        if bln_encontrado and lst_texto_por_pagina:
            int_pagina = self._get_encontrar_pagina(mejor_candidato, lst_texto_por_pagina)
        
        return CoincidenciaTitulo(
            str_titulo_buscado=str_titulo_buscado,
            bln_encontrado=bln_encontrado,
            str_texto_encontrado=mejor_candidato if bln_encontrado else None,
            flt_similitud=flt_similitud,
            int_pagina=int_pagina if bln_encontrado else None,
            int_posicion_inicio=mejor_posicion if bln_encontrado else None,
            str_tipo_coincidencia=str_tipo,
            str_metodo_busqueda="fuzzy_token_sort"
        )
    
    def _obtener_texto_busqueda_titulo(
        self,
        str_paginas: str,
        lst_texto_por_pagina: List[str],
        str_texto_documento: str
    ) -> str:
        """Determina el texto donde buscar el título según páginas configuradas."""
        if str_paginas != "-1" and lst_texto_por_pagina:
            lst_paginas = self._parsear_paginas(str_paginas)
            textos_buscar = [
                lst_texto_por_pagina[num_pag - 1]
                for num_pag in lst_paginas
                if 0 < num_pag <= len(lst_texto_por_pagina)
            ]
            if textos_buscar:
                return "\n".join(textos_buscar)
            if lst_texto_por_pagina:
                return lst_texto_por_pagina[0]
            return str_texto_documento
        if lst_texto_por_pagina:
            return lst_texto_por_pagina[0]
        return str_texto_documento
    
    def _buscar_mejor_coincidencia_ventana(
        self,
        str_titulo_normalizado: str,
        str_texto_normalizado: str,
        int_ventana: int
    ) -> Optional[Tuple[str, int, float]]:
        """
        Busca la mejor coincidencia con sliding window y token_sort_ratio.
        
        Returns:
            Tupla (mejor_candidato, posicion, similitud_0_1) o None si no hay candidatos.
        """
        int_ventana_min = max(int_ventana - 2, 1)
        int_ventana_max = int_ventana + 5
        
        lst_palabras = str_texto_normalizado.split()
        lst_candidatos = []
        
        for tamanio in range(int_ventana_min, min(int_ventana_max, len(lst_palabras) + 1)):
            for i in range(len(lst_palabras) - tamanio + 1):
                candidato = ' '.join(lst_palabras[i:i + tamanio])
                lst_candidatos.append((candidato, i))
        
        if not lst_candidatos:
            return None
        
        mejor_score = 0
        mejor_candidato = None
        mejor_posicion = 0
        
        for candidato, posicion in lst_candidatos:
            score = fuzz.token_sort_ratio(str_titulo_normalizado, candidato)
            if score > mejor_score:
                mejor_score = score
                mejor_candidato = candidato
                mejor_posicion = posicion
        
        return (mejor_candidato, mejor_posicion, mejor_score / 100.0)
    
    def add_buscar_frases_clave(
        self,
        lst_frases_buscadas: List[str],
        str_texto_documento: str,
        lst_texto_por_pagina: List[str],
        flt_umbral: float = 0.80,
        int_max_contexto: int = 100
    ) -> List[CoincidenciaFraseClave]:
        """
        Busca múltiples frases clave en el documento usando fuzzy matching.
        
        Args:
            lst_frases_buscadas: Lista de frases a buscar
            str_texto_documento: Texto completo del documento
            lst_texto_por_pagina: Lista de texto por página
            flt_umbral: Umbral mínimo de similitud
            int_max_contexto: Caracteres de contexto alrededor
            
        Returns:
            List[CoincidenciaFraseClave]: Resultados de búsqueda para cada frase
        """
        lst_resultados = []
        
        # Texto OCR ya viene normalizado desde el pipeline (ProcesamientoOCRService)
        str_texto_normalizado = str_texto_documento
        
        for str_frase in lst_frases_buscadas:
            resultado = self._buscar_frase_individual(
                str_frase,
                str_texto_documento,
                str_texto_normalizado,
                lst_texto_por_pagina,
                flt_umbral,
                int_max_contexto
            )
            lst_resultados.append(resultado)
        
        return lst_resultados
    
    def add_buscar_datos_socio(
        self,
        str_cedula_socio: Optional[str],
        str_nombre_socio: Optional[str],
        lst_texto_por_pagina: List[str],
        flt_umbral: float = 0.80,
        int_pagina: int = 1,
        flt_porcentaje_superior: float = 0.35
    ) -> Dict[str, Any]:
        """
        Busca y valida datos del socio (cédula y nombre) con lógica híbrida ponderada.
        
        Score combinado = (similitud_cedula * 0.6) + (similitud_nombre * 0.4).
        Validación exitosa si score_combinado >= umbral.
        """
        resultado = self._inicializar_resultado_socio(str_cedula_socio, str_nombre_socio)
        
        if not str_cedula_socio and not str_nombre_socio:
            return resultado
        
        region = self._obtener_region_busqueda_socio(
            lst_texto_por_pagina, int_pagina, flt_porcentaje_superior
        )
        if region is None:
            resultado["str_mensaje"] = f"Página {int_pagina} no existe en el documento"
            resultado["str_metodo_validacion"] = "ERROR_PAGINA_NO_EXISTE"
            return resultado
        
        texto_region_norm = region
        
        # Guardar preview de la región analizada para contexto
        resultado["str_contexto_region"] = (
            texto_region_norm[:200] + '...'
            if len(texto_region_norm) > 200 else texto_region_norm
        )
        
        if str_cedula_socio:
            flt_umbral_cedula = max(0.70, flt_umbral - 0.10)
            self._buscar_cedula_en_region(
                resultado, str_cedula_socio, texto_region_norm, flt_umbral_cedula
            )
        
        if str_nombre_socio:
            flt_umbral_nombre = max(0.65, flt_umbral - 0.15)
            self._buscar_nombre_en_region(
                resultado, str_nombre_socio, texto_region_norm, flt_umbral_nombre
            )
        
        self._calcular_resultado_socio_combinado(
            resultado, str_cedula_socio, str_nombre_socio, flt_umbral
        )
        
        return resultado
    
    @staticmethod
    def _inicializar_resultado_socio(
        str_cedula_socio: Optional[str],
        str_nombre_socio: Optional[str]
    ) -> Dict[str, Any]:
        """Crea el dict de resultado con valores por defecto."""
        return {
            "str_cedula_esperada": str_cedula_socio,
            "str_nombre_esperado": str_nombre_socio,
            "str_cedula_detectada": None,
            "str_nombre_detectado": None,
            "bln_cedula_encontrada": False,
            "bln_nombre_encontrado": False,
            "flt_similitud_cedula": 0.0,
            "flt_similitud_nombre": 0.0,
            "flt_score_combinado_socio": 0.0,
            "str_metodo_validacion": "NO_VALIDADO",
            "bln_datos_socio_validos": False,
            "str_contexto_region": None
        }
    
    def _obtener_region_busqueda_socio(
        self,
        lst_texto_por_pagina: List[str],
        int_pagina: int,
        flt_porcentaje_superior: float
    ) -> Optional[str]:
        """
        Extrae y normaliza la región superior de la página indicada.
        
        Returns:
            Texto normalizado de la región, o None si la página no existe.
        """
        if int_pagina > len(lst_texto_por_pagina) or int_pagina < 1:
            return None
        
        texto_pagina = lst_texto_por_pagina[int_pagina - 1]
        lineas = texto_pagina.split('\n')
        num_lineas_buscar = max(1, int(len(lineas) * flt_porcentaje_superior))
        texto_region = '\n'.join(lineas[:num_lineas_buscar])
        
        # Guard: cuando OCR produce pocas líneas (<=3), el porcentaje por líneas
        # es poco fiable y puede incluir todo el texto. Aplicar también límite
        # por porcentaje de caracteres para respetar flt_porcentaje_superior.
        if len(lineas) <= 3 and len(texto_pagina) > 0:
            int_max_chars = max(200, int(len(texto_pagina) * flt_porcentaje_superior))
            if len(texto_region) > int_max_chars:
                texto_region = texto_region[:int_max_chars]
                # Cortar en el último espacio para no partir palabras
                int_ultimo_espacio = texto_region.rfind(' ')
                if int_ultimo_espacio > int(int_max_chars * 0.7):
                    texto_region = texto_region[:int_ultimo_espacio]
                self._logger.info(
                    f"[VALIDACION SOCIO - REGION] Pocas líneas OCR ({len(lineas)}), "
                    f"aplicando límite por caracteres: {len(texto_region)}/{len(texto_pagina)} chars "
                    f"({flt_porcentaje_superior:.0%})"
                )
        
        self._logger.debug(
            f"Buscando datos del socio en página {int_pagina}, "
            f"región superior {flt_porcentaje_superior:.0%} "
            f"({num_lineas_buscar}/{len(lineas)} líneas, {len(texto_region)} caracteres)"
        )
        
        # Texto OCR ya viene normalizado desde el pipeline (ProcesamientoOCRService)
        texto_region_norm = texto_region
        
        self._logger.info(
            f"[VALIDACION SOCIO - REGION] Página {int_pagina}, superior {flt_porcentaje_superior:.0%}: "
            f"{len(texto_region)} caracteres originales, {len(texto_region_norm)} normalizados"
        )
        self._logger.debug(
            f"[TEXTO NORMALIZADO REGION] Primeros 200 chars: '{texto_region_norm[:200]}...'"
        )
        
        return texto_region_norm
    
    def _buscar_cedula_en_region(
        self,
        resultado: Dict[str, Any],
        str_cedula_socio: str,
        texto_region_norm: str,
        flt_umbral_cedula: float
    ) -> None:
        """Busca la cédula del socio en la región normalizada y actualiza resultado.
        
        Incluye validación de cédula/RUC ecuatoriana:
        - Solo considera candidatos con 10 dígitos (cédula) o 13 dígitos (RUC).
        - Prioriza candidatos que pasan la validación módulo 10/11.
        - Filtra números de teléfono y otros números no-cédula.
        """
        cedula_norm = ServicioValidacion.normalizar_texto_espanol(str_cedula_socio)
        
        cedula_limpia = ''.join(c for c in cedula_norm if c.isdigit())
        int_longitud_esperada = len(cedula_limpia)
        
        # Validar que la cédula esperada sea válida antes de buscarla
        bln_cedula_esperada_valida = ServicioValidacion.es_cedula_o_ruc_valido(cedula_limpia)
        if not bln_cedula_esperada_valida:
            self._logger.warning(
                f"[VALIDACION SOCIO - CEDULA] Cédula esperada '{str_cedula_socio}' "
                f"no pasa validación ecuatoriana (módulo 10/11)"
            )
        
        palabras = texto_region_norm.split()
        
        # Buscar mejor candidato usando ventana deslizante
        mejor_score_cedula, mejor_candidato_cedula, mejor_candidato_original, \
            mejor_ventana_size, int_mejor_posicion, bln_mejor_valido_ec = self._buscar_mejor_candidato_cedula(
                palabras, cedula_limpia, int_longitud_esperada
            )
        
        flt_similitud_cedula = mejor_score_cedula / 100.0
        resultado["flt_similitud_cedula"] = flt_similitud_cedula
        resultado["bln_cedula_encontrada"] = flt_similitud_cedula >= flt_umbral_cedula
        
        # Corrección de visualización: cuando OCR difiere por 1 dígito,
        # tiene score alto y NO pasa validación ecuatoriana, mostrar la cédula esperada
        # para evitar exponer un número OCR incorrecto en el resultado final.
        if (
            mejor_candidato_cedula
            and not bln_mejor_valido_ec
            and bln_cedula_esperada_valida
            and mejor_score_cedula >= 90
            and len(mejor_candidato_cedula) == int_longitud_esperada
        ):
            int_diferencias = sum(
                1 for a, b in zip(cedula_limpia, mejor_candidato_cedula) if a != b
            )
            if int_diferencias == 1:
                self._logger.warning(
                    f"[VALIDACION SOCIO - CEDULA] Ajuste conservador de visualización: "
                    f"OCR='{mejor_candidato_cedula}' -> esperada='{cedula_limpia}' "
                    f"(score={mejor_score_cedula}, candidato no válido EC)"
                )
                mejor_candidato_cedula = cedula_limpia

        # Almacenar cédula detectada con contexto circundante (formato: "1106037201 [... Con identificacion Nro 1106037201 AUTORIZO ...]")
        if mejor_candidato_cedula and int_mejor_posicion >= 0:
            str_contexto = self._extraer_contexto_palabras(
                palabras, int_mejor_posicion, mejor_ventana_size, int_contexto=5
            )
            # Limpiar guiones bajos (artefactos de formularios escaneados)
            str_cedula_limpia = mejor_candidato_cedula.strip('_')
            str_contexto_limpio = ' '.join(p.strip('_') for p in str_contexto.split() if p.strip('_'))
            resultado["str_cedula_detectada"] = f"{str_cedula_limpia} [... {str_contexto_limpio} ...]"
        else:
            resultado["str_cedula_detectada"] = None
        
        self._log_resultado_cedula(
            str_cedula_socio, cedula_limpia, int_longitud_esperada,
            mejor_candidato_original, mejor_candidato_cedula,
            flt_similitud_cedula, flt_umbral_cedula
        )
    
    def _buscar_mejor_candidato_cedula(
        self,
        palabras: List[str],
        cedula_limpia: str,
        int_longitud_esperada: int
    ) -> Tuple[int, Optional[str], Optional[str], int, int, bool]:
        """Ventana deslizante sobre las palabras buscando la mejor coincidencia con la cédula.
        
        Returns:
            Tupla (score, candidato_digitos, candidato_original, ventana_size, posicion, es_valido_ec).
        """
        mejor_score = 0
        mejor_candidato = None
        mejor_original = None
        mejor_ventana = 0
        mejor_pos = -1
        mejor_valido_ec = False
        
        for i in range(len(palabras)):
            for j in range(1, 4):
                resultado = self._filtrar_y_puntuar_candidato(
                    palabras, i, j, cedula_limpia, int_longitud_esperada
                )
                if not resultado:
                    continue
                score, candidato, original, valido_ec = resultado
                if self._es_mejor_candidato_cedula(
                    valido_ec, mejor_valido_ec, score, mejor_score, j, mejor_ventana
                ):
                    mejor_score = score
                    mejor_candidato = candidato
                    mejor_original = original
                    mejor_ventana = j
                    mejor_pos = i
                    mejor_valido_ec = valido_ec
        
        return mejor_score, mejor_candidato, mejor_original, mejor_ventana, mejor_pos, mejor_valido_ec
    
    def _filtrar_y_puntuar_candidato(
        self,
        palabras: List[str],
        i: int,
        j: int,
        cedula_limpia: str,
        int_longitud_esperada: int
    ) -> Optional[Tuple[int, str, str, bool]]:
        """Filtra y puntúa una ventana de candidato a cédula.
        
        Returns:
            Tupla (score, candidato_digitos, candidato_original, bln_valido_ec) o None si no pasa filtros.
        """
        if i + j > len(palabras):
            return None
        candidato_norm = ''.join(palabras[i:i+j]).replace('-', '').replace(' ', '').replace('_', '')
        candidato_digitos = ''.join(c for c in candidato_norm if c.isdigit())
        
        # Fallback OCR: si la extracción pura de dígitos no tiene suficientes
        # caracteres, aplicar sustitución de confusiones OCR comunes
        # (O→0, I→1, S→5, etc.) para recuperar dígitos "ocultos" como letras.
        # Ejemplo: "_Q9IOS15887" → dígitos puros "915887" (6) → con OCR "0910515887" (10)
        # GUARD: solo aplicar si el candidato ya contiene al menos 40% de dígitos reales.
        # Esto evita falsos positivos con palabras normales (ej: "sociosiclientes" → 0% dígitos).
        bln_uso_sustitucion_ocr = False
        if abs(len(candidato_digitos) - int_longitud_esperada) > 1:
            int_chars_no_punct = sum(1 for c in candidato_norm if c.isalnum())
            flt_ratio_digitos = len(candidato_digitos) / int_chars_no_punct if int_chars_no_punct > 0 else 0
            if flt_ratio_digitos >= 0.4 and len(candidato_digitos) >= 3:
                candidato_ocr = self._aplicar_sustitucion_ocr_digitos(candidato_norm)
                if candidato_ocr and abs(len(candidato_ocr) - int_longitud_esperada) <= 1:
                    candidato_digitos = candidato_ocr
                    bln_uso_sustitucion_ocr = True
        
        if not candidato_digitos:
            return None
        
        # Filtro de longitud: solo 10 dígitos (cédula) o 13 dígitos (RUC)
        # con tolerancia ±1 por errores OCR
        if abs(len(candidato_digitos) - int_longitud_esperada) > 1:
            return None
        
        score = self._evaluar_candidato_cedula(
            cedula_limpia, candidato_digitos, int_longitud_esperada
        )
        if score == 0:
            return None
        
        if bln_uso_sustitucion_ocr:
            self._logger.debug(
                f"[CEDULA OCR-SUSTITUCION] '{candidato_norm}' → '{candidato_digitos}' "
                f"(score: {score})"
            )
        
        bln_valido_ec = ServicioValidacion.es_cedula_o_ruc_valido(candidato_digitos)
        return score, candidato_digitos, ' '.join(palabras[i:i+j]), bln_valido_ec
    
    @staticmethod
    def _es_mejor_candidato_cedula(
        bln_candidato_valido_ec: bool,
        bln_mejor_valido_ec: bool,
        score: int,
        mejor_score: int,
        j: int,
        mejor_ventana: int
    ) -> bool:
        """Determina si un candidato supera al mejor actual.
        
        Prioriza candidatos con validación ecuatoriana (módulo 10/11).
        A igualdad de categoría, compara por score y tamaño de ventana.
        """
        if bln_candidato_valido_ec and not bln_mejor_valido_ec:
            return True
        if not bln_candidato_valido_ec and bln_mejor_valido_ec:
            return False
        # Misma categoría: comparar por score, desempatar por ventana más pequeña
        return score > mejor_score or (
            score == mejor_score and score > 0 and j < mejor_ventana
        )
    
    @staticmethod
    def _aplicar_sustitucion_ocr_digitos(str_texto: str) -> str:
        """Aplica sustitución de confusiones OCR comunes para recuperar dígitos.
        
        Tesseract puede confundir dígitos con letras visualmente similares:
        O→0, I→1, S→5, B→8, etc. Este método convierte TODOS los caracteres
        a su equivalente numérico (dígitos se preservan, letras se mapean,
        otros caracteres se ignoran).
        
        Ejemplo: "_Q9IOS15887" → "0910515887"
        
        Returns:
            String con solo dígitos (resultado de la sustitución).
        """
        lst_resultado = []
        for c in str_texto:
            if c.isdigit():
                lst_resultado.append(c)
            elif c in _DICT_OCR_LETRA_A_DIGITO:
                lst_resultado.append(_DICT_OCR_LETRA_A_DIGITO[c])
            # Caracteres sin mapeo (_,-,espacios,etc.) se ignoran
        return ''.join(lst_resultado)
    
    @staticmethod
    def _extraer_contexto_palabras(
        palabras: List[str],
        int_posicion: int,
        int_tam_ventana: int,
        int_contexto: int = 3
    ) -> str:
        """
        Extrae palabras de contexto alrededor de la posición encontrada.
        Muestra N palabras antes ... CANDIDATO ... N palabras después.
        """
        int_inicio_ctx = max(0, int_posicion - int_contexto)
        int_fin_candidato = int_posicion + int_tam_ventana
        int_fin_ctx = min(len(palabras), int_fin_candidato + int_contexto)
        
        lst_partes = []
        if int_inicio_ctx > 0:
            lst_partes.append('...')
        lst_partes.extend(palabras[int_inicio_ctx:int_fin_ctx])
        if int_fin_ctx < len(palabras):
            lst_partes.append('...')
        
        return ' '.join(lst_partes)
    
    @staticmethod
    def _encontrar_posicion_nombre_en_doc(
        palabras_doc: List[str],
        lst_palabras_encontradas: List[str]
    ) -> int:
        """Encuentra la posición en palabras_doc donde comienza la secuencia de palabras encontradas.
        
        Busca la primera palabra encontrada en el documento y retorna su posición.
        Usa fuzzy matching para tolerar errores OCR menores.
        
        Returns:
            Índice de la posición en palabras_doc, o -1 si no se encuentra.
        """
        if not lst_palabras_encontradas or not palabras_doc:
            return -1
        
        str_primera = lst_palabras_encontradas[0].upper()
        for i, palabra in enumerate(palabras_doc):
            if palabra.upper() == str_primera:
                return i
        
        # Fallback: búsqueda fuzzy
        for i, palabra in enumerate(palabras_doc):
            if fuzz.ratio(str_primera, palabra.upper()) >= 85:
                return i
        
        return -1
    
    @staticmethod
    def _evaluar_candidato_cedula(
        cedula_limpia: str,
        candidato_digitos: str,
        int_longitud_esperada: int
    ) -> int:
        """
        Evalúa un candidato de cédula y retorna score (0-100).
        
        Usa comparación POSICIONAL dígito a dígito para evitar falsos positivos.
        fuzz.ratio inflaba scores (~50%) para números completamente diferentes.
        
        Valida longitud (±1 tolerancia OCR), prioriza exacta, penaliza substring.
        """
        int_longitud_candidato = len(candidato_digitos)
        
        if abs(int_longitud_candidato - int_longitud_esperada) > 1:
            return 0
        
        if candidato_digitos == cedula_limpia:
            return 100
        
        # Misma longitud: comparación posicional dígito a dígito
        if int_longitud_candidato == int_longitud_esperada:
            int_coincidencias = sum(
                1 for a, b in zip(cedula_limpia, candidato_digitos) if a == b
            )
            return int(100.0 * int_coincidencias / int_longitud_esperada)
        
        # +1 dígito (OCR agregó un dígito extra)
        if int_longitud_candidato == int_longitud_esperada + 1:
            if cedula_limpia in candidato_digitos:
                return 60  # Substring exacto pero longitud incorrecta
            # Probar mejor alineación removiendo primer o último dígito
            mejor = 0
            for sub in (candidato_digitos[1:], candidato_digitos[:-1]):
                coincidencias = sum(1 for a, b in zip(cedula_limpia, sub) if a == b)
                mejor = max(mejor, int(100.0 * coincidencias / int_longitud_esperada))
            return mejor
        
        # -1 dígito (OCR perdió un dígito)
        if int_longitud_candidato == int_longitud_esperada - 1:
            int_coincidencias = sum(
                1 for a, b in zip(cedula_limpia, candidato_digitos) if a == b
            )
            return int(100.0 * int_coincidencias / int_longitud_candidato)
        
        return 0
    
    def _log_resultado_cedula(
        self,
        str_cedula_socio: str,
        cedula_limpia: str,
        int_longitud_esperada: int,
        mejor_candidato_original: Optional[str],
        mejor_candidato_cedula: Optional[str],
        flt_similitud: float,
        flt_umbral: float
    ) -> None:
        """Registra log detallado del resultado de búsqueda de cédula."""
        int_longitud_detectada = len(mejor_candidato_cedula) if mejor_candidato_cedula else 0
        bln_substring = (
            mejor_candidato_cedula is not None
            and cedula_limpia in mejor_candidato_cedula
            and len(cedula_limpia) < len(mejor_candidato_cedula)
        )
        
        self._logger.info(
            f"[VALIDACION SOCIO - CEDULA DETALLE] "
            f"Esperada: '{str_cedula_socio}' - Normalizada: '{cedula_limpia}' ({int_longitud_esperada} dígitos) | "
            f"Detectada: '{mejor_candidato_original}' - Normalizada: '{mejor_candidato_cedula}' ({int_longitud_detectada} dígitos) | "
            f"Similitud: {flt_similitud:.2%} (umbral: {flt_umbral:.2%}){'  SUBSTRING' if bln_substring else ''}"
        )
    
    # Umbral mínimo por palabra: debajo de este valor, la palabra se considera
    # "no encontrada" y contribuye 0 al score. Evita que coincidencias aleatorias
    # entre palabras sin relación (ej: "SALAZAR" vs "LA" = 44%) inflen el score.
    INT_UMBRAL_MINIMO_PALABRA = 60
    
    @staticmethod
    def _calcular_score_nombre_por_partes(
        palabras_nombre: List[str],
        palabras_doc: List[str]
    ) -> Tuple[float, List[str], str]:
        """
        Compara cada palabra del nombre individualmente contra las palabras del documento.
        
        Aplica umbral mínimo por palabra: si la mejor coincidencia es < 60%, se
        considera ruido y la palabra contribuye 0 al promedio. Esto evita que
        nombres completamente diferentes reporten 40-50% de similitud.
        
        Retorna (score_promedio, detalle_partes, candidato_reconstruido).
        """
        umbral_min = ValidacionOCRService.INT_UMBRAL_MINIMO_PALABRA
        lst_scores: List[float] = []
        lst_detalle: List[str] = []
        lst_mejores: List[str] = []
        
        for palabra_nombre in palabras_nombre:
            mejor_score = 0
            mejor_match = ""
            for palabra_doc in palabras_doc:
                score = fuzz.ratio(palabra_nombre, palabra_doc)
                if score > mejor_score:
                    mejor_score = score
                    mejor_match = palabra_doc
            
            bln_encontrada = mejor_score >= umbral_min
            flt_score_efectivo = mejor_score / 100.0 if bln_encontrada else 0.0
            
            lst_scores.append(flt_score_efectivo)
            str_marca = '' if bln_encontrada else '*'
            lst_detalle.append(f"'{palabra_nombre}'->'{mejor_match}'({mejor_score}%{str_marca})")
            lst_mejores.append(mejor_match if bln_encontrada else '?')
        
        flt_score = sum(lst_scores) / len(lst_scores) if lst_scores else 0.0
        return flt_score, lst_detalle, ' '.join(lst_mejores)
    
    @staticmethod
    def _calcular_score_nombre_ventana(
        nombre_norm: str,
        palabras_nombre: List[str],
        palabras_doc: List[str]
    ) -> Tuple[float, Optional[str]]:
        """
        Busca secuencias consecutivas de palabras en el documento similares al nombre completo.
        Usa token_set_ratio. Retorna (score, mejor_candidato).
        """
        int_ventana = len(palabras_nombre)
        int_ventana_min = max(int_ventana, 1)
        int_ventana_max = int_ventana + 2
        
        mejor_score = 0
        mejor_candidato = None
        
        for tamanio in range(int_ventana_min, min(int_ventana_max + 1, len(palabras_doc) + 1)):
            for i in range(len(palabras_doc) - tamanio + 1):
                candidato = ' '.join(palabras_doc[i:i + tamanio])
                score = fuzz.token_set_ratio(nombre_norm, candidato)
                if score > mejor_score:
                    mejor_score = score
                    mejor_candidato = candidato
        
        return mejor_score / 100.0, mejor_candidato
    
    def _buscar_nombre_en_region(
        self,
        resultado: Dict[str, Any],
        str_nombre_socio: str,
        texto_region_norm: str,
        flt_umbral_nombre: float
    ) -> None:
        """
        Busca el nombre del socio en la región normalizada y actualiza resultado.
        
        Usa estrategia HÍBRIDA:
        1. Comparación POR PARTES: cada palabra del nombre se busca individualmente
           en el texto del documento con fuzzy matching (promedio de mejores coincidencias).
        2. Ventana deslizante con token_set_ratio: busca secuencias consecutivas similares.
        3. Se toma el MEJOR score de ambas estrategias.
        """
        nombre_norm = ServicioValidacion.normalizar_texto_espanol(str_nombre_socio)
        palabras_nombre = nombre_norm.split()
        palabras_doc = texto_region_norm.split()
        
        flt_score_partes, lst_detalle, str_candidato_partes = \
            self._calcular_score_nombre_por_partes(palabras_nombre, palabras_doc)
        
        # Contar cuántas palabras del nombre se encontraron realmente
        int_palabras_encontradas = sum(
            1 for d in lst_detalle if not d.endswith('*)')
        )
        
        flt_score_ventana, str_candidato_ventana = \
            self._calcular_score_nombre_ventana(nombre_norm, palabras_nombre, palabras_doc)
        
        # Si NINGUNA palabra individual fue encontrada, la ventana también es ruido
        if int_palabras_encontradas == 0:
            flt_score_ventana = 0.0
            str_candidato_ventana = None
        
        flt_similitud_nombre, str_metodo_usado, mejor_candidato_nombre = \
            self._seleccionar_mejor_estrategia_nombre(
                flt_score_partes, str_candidato_partes,
                flt_score_ventana, str_candidato_ventana
            )
        
        str_nombre_para_resultado = self._formatear_nombre_resultado(
            int_palabras_encontradas, mejor_candidato_nombre, palabras_doc
        )
        
        resultado["flt_similitud_nombre"] = flt_similitud_nombre
        resultado["bln_nombre_encontrado"] = flt_similitud_nombre >= flt_umbral_nombre
        resultado["str_nombre_detectado"] = str_nombre_para_resultado
        
        self._logger.info(
            f"[VALIDACION SOCIO - NOMBRE DETALLE] "
            f"Esperado: '{str_nombre_socio}' - Normalizado: '{nombre_norm}' ({len(palabras_nombre)} palabras) | "
            f"Detectado: '{mejor_candidato_nombre}' | "
            f"Similitud: {flt_similitud_nombre:.2%} (umbral: {flt_umbral_nombre:.2%}) | "
            f"Metodo: {str_metodo_usado} | "
            f"Scores: partes={flt_score_partes:.2%} ventana={flt_score_ventana:.2%}"
        )
        
        self._logger.debug(
            f"[NOMBRE POR PARTES] {' | '.join(lst_detalle)}"
        )

    @staticmethod
    def _seleccionar_mejor_estrategia_nombre(
        flt_score_partes: float, str_candidato_partes: str,
        flt_score_ventana: float, str_candidato_ventana: Optional[str]
    ) -> tuple:
        """Selecciona la mejor estrategia entre POR_PARTES y VENTANA."""
        if flt_score_partes >= flt_score_ventana:
            return flt_score_partes, "POR_PARTES", str_candidato_partes
        return flt_score_ventana, "VENTANA", str_candidato_ventana

    def _formatear_nombre_resultado(
        self, int_palabras_encontradas: int, mejor_candidato_nombre: Optional[str],
        palabras_doc: list
    ) -> str:
        """Formatea el nombre detectado para el resultado, incluyendo contexto."""
        if int_palabras_encontradas == 0:
            return "No encontrado en la region analizada"

        lst_encontradas = [
            p.strip('_') for p in mejor_candidato_nombre.split()
            if p != '?' and p.strip('_')
        ]
        if not lst_encontradas:
            return "No encontrado en la region analizada"

        str_nombre_base = ' '.join(lst_encontradas)

        if mejor_candidato_nombre:
            int_pos_nombre = self._encontrar_posicion_nombre_en_doc(palabras_doc, lst_encontradas)
            if int_pos_nombre >= 0:
                str_contexto = self._extraer_contexto_palabras(
                    palabras_doc, int_pos_nombre, len(lst_encontradas), int_contexto=4
                )
                str_contexto = ' '.join(p.strip('_') for p in str_contexto.split() if p.strip('_'))
                return f"{str_nombre_base} [... {str_contexto} ...]"

        return str_nombre_base
    
    @staticmethod
    def _calcular_resultado_socio_combinado(
        resultado: Dict[str, Any],
        str_cedula_socio: Optional[str],
        str_nombre_socio: Optional[str],
        flt_umbral: float
    ) -> None:
        """Calcula score combinado ponderado y determina método/validez."""
        score_cedula = resultado["flt_similitud_cedula"] if str_cedula_socio else 0.0
        score_nombre = resultado["flt_similitud_nombre"] if str_nombre_socio else 0.0
        
        if str_cedula_socio and str_nombre_socio:
            flt_score_combinado = (score_cedula * 0.6) + (score_nombre * 0.4)
        elif str_cedula_socio:
            flt_score_combinado = score_cedula
        elif str_nombre_socio:
            flt_score_combinado = score_nombre
        else:
            flt_score_combinado = 0.0
        
        resultado["flt_score_combinado_socio"] = flt_score_combinado
        
        if flt_score_combinado >= flt_umbral:
            resultado["bln_datos_socio_validos"] = True
            resultado["str_metodo_validacion"] = ValidacionOCRService._determinar_metodo_exitoso(
                str_cedula_socio, str_nombre_socio, score_cedula, score_nombre
            )
        else:
            resultado["bln_datos_socio_validos"] = False
            resultado["str_metodo_validacion"] = "SCORE_INSUFICIENTE"
    
    @staticmethod
    def _determinar_metodo_exitoso(
        str_cedula_socio: Optional[str],
        str_nombre_socio: Optional[str],
        score_cedula: float,
        score_nombre: float
    ) -> str:
        """Determina el método de validación cuando el score combinado supera el umbral."""
        if str_cedula_socio and str_nombre_socio:
            if score_cedula >= 0.85 and score_nombre >= 0.85:
                return "AMBOS_ALTA_PRECISION"
            if score_cedula >= 0.80:
                return "CEDULA_COMPENSA"
            if score_nombre >= 0.85:
                return "NOMBRE_COMPENSA"
            return "SCORE_COMBINADO_APROBADO"
        if str_cedula_socio:
            return "SOLO_CEDULA_APROBADA"
        if str_nombre_socio:
            return "SOLO_NOMBRE_APROBADO"
        return "NO_VALIDADO"

    
    def add_validar_documento(
        self,
        str_id_documento: str,
        str_texto_completo: str,
        lst_texto_por_pagina: List[str],
        obj_configuracion: ConfiguracionValidacion,
        str_titulo_esperado: Optional[str] = None,
        lst_frases_clave: Optional[List[str]] = None
    ) -> ResultadoOCR:
        """
        Valida un documento completo con título y frases clave (fuzzy matching).
        
        Args:
            str_id_documento: ID del documento
            str_texto_completo: Texto extraído por OCR
            lst_texto_por_pagina: Texto separado por páginas
            obj_configuracion: Configuración de validación
            str_titulo_esperado: Título a buscar (opcional)
            lst_frases_clave: Frases a buscar (opcional)
            
        Returns:
            ResultadoOCR: Resultado completo de validación
        """
        import time
        tiempo_inicio = time.time()
        
        obj_resultado = ResultadoOCR(
            str_id_documento=str_id_documento,
            str_texto_completo=str_texto_completo,
            int_total_paginas=len(lst_texto_por_pagina),
            int_total_caracteres=len(str_texto_completo),
            obj_configuracion_validacion=obj_configuracion
        )
        
        if str_titulo_esperado:
            obj_resultado.obj_coincidencia_titulo = self.add_buscar_titulo(
                str_titulo_esperado,
                str_texto_completo,
                lst_texto_por_pagina,
                obj_configuracion.flt_umbral_titulo,
                obj_configuracion.str_paginas_titulo
            )
        
        if lst_frases_clave:
            obj_resultado.lst_coincidencias_frases = self.add_buscar_frases_clave(
                lst_frases_clave,
                str_texto_completo,
                lst_texto_por_pagina,
                obj_configuracion.flt_umbral_frases,
                obj_configuracion.int_max_contexto_chars
            )
        
        obj_resultado.obj_metricas = self._calcular_metricas_validacion(
            obj_resultado,
            obj_configuracion
        )
        
        self._determinar_validez_documento(obj_resultado, obj_configuracion)
        
        obj_resultado.flt_tiempo_procesamiento = time.time() - tiempo_inicio
        
        return obj_resultado
    
    # ========== MÉTODOS PRIVADOS VALIDACIÓN DOCUMENTAL ==========
    
    def _buscar_frase_individual(
        self,
        str_frase_buscada: str,
        str_texto_original: str,
        str_texto_normalizado: str,
        lst_texto_por_pagina: List[str],
        flt_umbral: float,
        int_max_contexto: int
    ) -> CoincidenciaFraseClave:
        """Busca una frase individual en el documento"""
        str_frase_normalizada = ServicioValidacion.normalizar_texto_espanol(
            str_frase_buscada
        )
        
        lst_palabras_frase = str_frase_normalizada.split()
        int_ventana = len(lst_palabras_frase)
        # Ventana: desde misma longitud hasta +3 palabras (tolerancia OCR)
        int_ventana_min = int_ventana
        int_ventana_max = int_ventana + 3
        
        lst_palabras_doc = str_texto_normalizado.split()
        lst_candidatos = []
        
        for tamanio in range(int_ventana_min, min(int_ventana_max + 1, len(lst_palabras_doc) + 1)):
            for i in range(len(lst_palabras_doc) - tamanio + 1):
                candidato = ' '.join(lst_palabras_doc[i:i + tamanio])
                lst_candidatos.append((candidato, i))
        
        if not lst_candidatos:
            return CoincidenciaFraseClave(
                str_frase_buscada=str_frase_buscada,
                bln_encontrada=False,
                flt_similitud=0.0
            )
        
        mejor_score = 0
        mejor_candidato = None
        mejor_posicion = 0
        
        # Usar token_sort_ratio para coincidencia completa con orden flexible
        for candidato, posicion in lst_candidatos:
            score = fuzz.token_sort_ratio(str_frase_normalizada, candidato)
            if score > mejor_score:
                mejor_score = score
                mejor_candidato = candidato
                mejor_posicion = posicion
        
        flt_similitud_candidato = mejor_score / 100.0
        bln_encontrada = flt_similitud_candidato >= flt_umbral
        
        # Si NO se encontró (no supera umbral), similitud = 0.0 para evitar confusión
        flt_similitud = flt_similitud_candidato if bln_encontrada else 0.0
        
        str_tipo = self._get_determinar_tipo_coincidencia(flt_similitud)
        
        int_pagina = 1
        if bln_encontrada and lst_texto_por_pagina:
            int_pagina = self._get_encontrar_pagina(mejor_candidato, lst_texto_por_pagina)
        
        str_contexto = None
        if bln_encontrada:
            str_contexto = self._get_extraer_contexto(
                str_texto_original,
                mejor_candidato,
                int_max_contexto
            )
        
        return CoincidenciaFraseClave(
            str_frase_buscada=str_frase_buscada,
            bln_encontrada=bln_encontrada,
            str_texto_encontrado=mejor_candidato if bln_encontrada else None,
            flt_similitud=flt_similitud,
            int_pagina=int_pagina if bln_encontrada else None,
            int_posicion_inicio=mejor_posicion if bln_encontrada else None,
            str_tipo_coincidencia=str_tipo,
            str_contexto=str_contexto
        )
    
    def _calcular_metricas_validacion(
        self,
        obj_resultado: ResultadoOCR,
        obj_configuracion: ConfiguracionValidacion
    ) -> MetricasValidacion:
        """Calcula métricas de validación documental"""
        
        flt_score_titulo = 0.0
        if obj_resultado.obj_coincidencia_titulo:
            flt_score_titulo = obj_resultado.obj_coincidencia_titulo.flt_similitud
        
        flt_score_frases = 0.0
        int_frases_encontradas = 0
        flt_suma_similitudes = 0.0
        
        if obj_resultado.lst_coincidencias_frases:
            int_total_frases = len(obj_resultado.lst_coincidencias_frases)
            
            for frase in obj_resultado.lst_coincidencias_frases:
                if frase.bln_encontrada:
                    int_frases_encontradas += 1
                    flt_suma_similitudes += frase.flt_similitud
            
            flt_porcentaje_frases = int_frases_encontradas / int_total_frases
            flt_similitud_promedio = (flt_suma_similitudes / int_frases_encontradas 
                                     if int_frases_encontradas > 0 else 0.0)
            
            flt_score_frases = (flt_porcentaje_frases * 0.7 + flt_similitud_promedio * 0.3)
        else:
            int_total_frases = 0
            flt_porcentaje_frases = 0.0
            flt_similitud_promedio = 0.0
        
        obj_metricas = MetricasValidacion(
            flt_score_total=0.0,
            flt_score_titulo=flt_score_titulo,
            flt_score_frases=flt_score_frases,
            int_total_frases_buscadas=int_total_frases,
            int_frases_encontradas=int_frases_encontradas,
            flt_porcentaje_frases_encontradas=flt_porcentaje_frases,
            flt_similitud_promedio_frases=flt_similitud_promedio,
            flt_peso_titulo=obj_configuracion.flt_peso_titulo,
            flt_peso_frases=obj_configuracion.flt_peso_frases
        )
        
        obj_metricas.flt_score_total = obj_metricas.calcular_score_total()
        
        return obj_metricas
    
    def _determinar_validez_documento(
        self,
        obj_resultado: ResultadoOCR,
        obj_config: ConfiguracionValidacion
    ):
        """Determina si el documento es válido"""
        
        bln_titulo_valido = True
        bln_frases_validas = True
        lst_mensajes = []
        
        if obj_resultado.obj_coincidencia_titulo:
            if not obj_resultado.obj_coincidencia_titulo.bln_encontrado:
                bln_titulo_valido = False
                lst_mensajes.append("Título no encontrado o similitud insuficiente")
        
        if obj_resultado.lst_coincidencias_frases:
            int_encontradas = obj_resultado.obj_metricas.int_frases_encontradas
            if int_encontradas < obj_config.int_min_frases_requeridas:
                bln_frases_validas = False
                lst_mensajes.append(
                    f"Solo {int_encontradas}/{obj_config.int_min_frases_requeridas} frases requeridas encontradas"
                )
        
        bln_score_valido = (obj_resultado.obj_metricas.flt_score_total >= 
                           obj_config.flt_umbral_global)
        
        if not bln_score_valido:
            lst_mensajes.append(
                f"Score global insuficiente: {obj_resultado.obj_metricas.flt_score_total:.2f} < {obj_config.flt_umbral_global}"
            )
        
        if bln_titulo_valido and bln_frases_validas and bln_score_valido:
            obj_resultado.str_estado_validacion = EstadoValidacion.VALIDO.value
            obj_resultado.bln_documento_valido = True
            obj_resultado.str_mensaje_validacion = MensajesResultado.MSG_TEXTO_VALIDADO_EXITOSAMENTE.format(
                paginas=obj_resultado.int_total_paginas
            )
        else:
            obj_resultado.str_estado_validacion = EstadoValidacion.INVALIDO.value
            obj_resultado.bln_documento_valido = False
            obj_resultado.str_mensaje_validacion = MensajesResultado.MSG_DOCUMENTO_NO_CUMPLE_VALIDACION
    
    def _get_determinar_tipo_coincidencia(self, flt_similitud: float) -> str:
        """Determina el tipo de coincidencia según similitud"""
        if flt_similitud >= 1.0:
            return TipoCoincidencia.EXACTA.value
        elif flt_similitud >= 0.90:
            return TipoCoincidencia.ALTA.value
        elif flt_similitud >= 0.75:
            return TipoCoincidencia.MEDIA.value
        elif flt_similitud >= 0.60:
            return TipoCoincidencia.BAJA.value
        else:
            return TipoCoincidencia.NO_ENCONTRADA.value
    
    def _get_encontrar_pagina(
        self,
        str_texto_buscar: str,
        lst_texto_por_pagina: List[str]
    ) -> int:
        """Encuentra en qué página está un texto.
        
        Texto OCR y páginas ya vienen normalizados desde el pipeline,
        por lo que no se requiere re-normalizar aquí.
        """
        for idx, str_pagina in enumerate(lst_texto_por_pagina, start=1):
            if str_texto_buscar in str_pagina:
                return idx
        
        return 1
    
    def _get_extraer_contexto(
        self,
        str_texto_completo: str,
        str_fragmento: str,
        int_max_chars: int
    ) -> str:
        """Extrae contexto alrededor de un fragmento.
        
        Texto OCR ya viene normalizado desde el pipeline,
        por lo que no se requiere re-normalizar aquí.
        """
        try:
            int_pos = str_texto_completo.find(str_fragmento)
            if int_pos == -1:
                return str_fragmento
            
            int_inicio = max(0, int_pos - int_max_chars // 2)
            int_fin = min(len(str_texto_completo), int_pos + len(str_fragmento) + int_max_chars // 2)
            
            contexto = str_texto_completo[int_inicio:int_fin]
            
            if int_inicio > 0:
                contexto = "..." + contexto
            if int_fin < len(str_texto_completo):
                contexto = contexto + "..."
            
            return contexto
        except Exception:
            return str_fragmento
