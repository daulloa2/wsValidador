"""
Servicio compartido de procesamiento OCR para handlers EP2 y EP3.

Este servicio es usado por ValidacionOCRHandler (EP2) y ValidacionCompletaOp1Handler (EP3).
"""

import logging
import uuid
from typing import Optional, Dict, Any, List

from src.Domain.Entities.ResultadoOCR import (
    ResultadoOCR,
    DeteccionTexto,
    EstadoOCR,
    ConfiguracionValidacion
)
from src.Domain.Ports.ProcesadorOCRPort import IProcesadorOCR
from src.Domain.Services.ValidacionOCRService import ValidacionOCRService
from src.Domain.Services.ValidacionService import ServicioValidacion


logger = logging.getLogger(__name__)


class ProcesamientoOCRService:
    """
    Servicio de Application que centraliza la logica OCR compartida entre EP2 y EP3.
    
    Responsabilidades:
    - Construir configuracion OCR desde .env
    - Convertir detecciones raw a entidades de dominio
    - Construir ResultadoOCR con metricas calculadas
    - Normalizar texto extraido
    - Calcular calidad de validacion (MUY ALTA/ALTA/MEDIA/BAJA)
    - Ejecutar validacion documental (titulo + frases clave)
    - Ejecutar validacion de datos del socio
    - Serializar resultados de validacion a diccionarios
    """
    
    def __init__(
        self,
        obj_procesador_ocr: IProcesadorOCR,
        obj_servicio_validacion: ValidacionOCRService,
        configuracion_sistema=None
    ):
        """
        Inicializa el servicio con dependencias inyectadas.
        
        Args:
            obj_procesador_ocr: Procesador Tesseract OCR
            obj_servicio_validacion: Servicio de validacion OCR (titulo + frases + socio)
            configuracion_sistema: Configuracion del sistema (.env)
        """
        self._procesador_ocr = obj_procesador_ocr
        self._servicio_validacion = obj_servicio_validacion
        self._config = configuracion_sistema
        self._logger = logging.getLogger(__name__)
    
    # ========== CONFIGURACION OCR ==========
    
    def construir_configuracion_ocr(self) -> Dict[str, Any]:
        """
        Construye dic_configuracion OCR desde variables .env.
        
        Returns:
            Dict con int_dpi y bln_preprocesar leidos de configuracion.
            
        Raises:
            ValueError: Si la configuracion OCR no esta disponible.
        """
        if not self._config or not hasattr(self._config, 'obj_ocr'):
            raise ValueError("Configuración OCR no disponible. Verifique .env")
        
        dic_configuracion = {
            'int_dpi': self._config.obj_ocr.int_ocr_pdf_dpi,
            'bln_preprocesar': self._config.obj_ocr.bln_ocr_preprocess_images
        }
        
        self._logger.info(
            f"[OCR] Configuración: DPI={dic_configuracion['int_dpi']} (desde .env OCR_PDF_DPI)"
        )
        
        return dic_configuracion
    
    def obtener_umbral_confianza(self, flt_umbral_request: Optional[float]) -> float:
        """
        Obtiene el umbral de confianza OCR con fallback a .env.
        
        Args:
            flt_umbral_request: Umbral enviado en el request (puede ser None).
            
        Returns:
            Umbral de confianza a usar.
        """
        if flt_umbral_request is not None:
            return flt_umbral_request
        if self._config and hasattr(self._config, 'obj_ocr'):
            return self._config.obj_ocr.flt_ocr_confidence_threshold
        from src.Domain.Constants.DomainConstants import ConstantesOCR
        return ConstantesOCR.FLT_CONFIANZA_OCR_PREDETERMINADA
    
    # ========== CONVERSION DE DETECCIONES ==========
    
    def convertir_detecciones_raw(
        self,
        lst_detecciones_raw: List[Dict[str, Any]]
    ) -> List[DeteccionTexto]:
        """
        Convierte lista de dicts crudos del procesador a entidades DeteccionTexto.
        
        Args:
            lst_detecciones_raw: Lista de dicts con str_texto, flt_confianza, lst_bbox, int_pagina.
            
        Returns:
            Lista de DeteccionTexto del dominio.
        """
        lst_detecciones = []
        for dic_det in lst_detecciones_raw:
            obj_deteccion = DeteccionTexto(
                str_texto=dic_det["str_texto"],
                flt_confianza=dic_det["flt_confianza"],
                lst_bbox=dic_det.get("lst_bbox", []),
                int_pagina=dic_det.get("int_pagina", 1)
            )
            lst_detecciones.append(obj_deteccion)
        return lst_detecciones
    
    # ========== CONSTRUCCION DE ResultadoOCR ==========
    
    def construir_resultado_ocr(
        self,
        str_id_documento: str,
        str_nombre_archivo: str,
        dic_resultado: Dict[str, Any],
        lst_detecciones: List[DeteccionTexto],
        flt_umbral_usado: float,
        dic_configuracion: Dict[str, Any]
    ) -> ResultadoOCR:
        """
        Construye un ResultadoOCR con metricas calculadas.
        
        Args:
            str_id_documento: ID unico del documento.
            str_nombre_archivo: Nombre del archivo procesado.
            dic_resultado: Resultado raw del procesador OCR.
            lst_detecciones: Lista de DeteccionTexto ya convertidas.
            flt_umbral_usado: Umbral de confianza aplicado.
            dic_configuracion: Configuracion OCR usada.
            
        Returns:
            ResultadoOCR con metricas calculadas y procesamiento finalizado.
        """
        bln_exito = dic_resultado.get('bln_exito', False)
        dic_metadatos = dic_resultado.get("dic_metadatos") or {}
        str_idioma = dic_metadatos.get("str_idioma", "es")
        
        obj_resultado_ocr = ResultadoOCR(
            str_id_documento=str_id_documento,
            str_nombre_archivo=str_nombre_archivo,
            str_estado=EstadoOCR.EXITOSO if bln_exito else EstadoOCR.ERROR,
            str_texto_completo=dic_resultado.get("str_texto_completo", ""),
            lst_texto_por_pagina=dic_resultado.get("lst_texto_por_pagina", []),
            lst_detecciones=lst_detecciones,
            flt_umbral_confianza_usado=flt_umbral_usado,
            bln_procesamiento_exitoso=bln_exito,
            dic_metadatos=dic_metadatos,
            dic_configuracion_usada=dic_configuracion,
            str_idioma_detectado=str_idioma,
            str_error=dic_resultado.get("str_error")
        )
        
        obj_resultado_ocr.add_calcular_metricas()
        
        # Log de modo de extracción para trazabilidad
        self._logger.debug(
            f"[OCR PIPELINE] Documento: {str_nombre_archivo} | "
            f"Modo: {obj_resultado_ocr.str_modo_extraccion} | "
            f"Páginas: {obj_resultado_ocr.int_total_paginas} "
            f"(nativo={obj_resultado_ocr.int_paginas_texto_nativo}, "
            f"OCR={obj_resultado_ocr.int_paginas_ocr}) | "
            f"Chars: {obj_resultado_ocr.int_total_caracteres}, "
            f"Detecciones: {obj_resultado_ocr.int_total_detecciones}, "
            f"Confianza: {obj_resultado_ocr.flt_confianza_promedio:.2%}, "
            f"Calidad: {obj_resultado_ocr.obj_calidad_ocr.value}"
        )
        
        obj_resultado_ocr.add_finalizar_procesamiento(
            bln_exitoso=bln_exito,
            str_mensaje="Procesamiento OCR completado"
        )
        
        return obj_resultado_ocr
    
    # ========== NORMALIZACION DE TEXTO ==========
    
    async def normalizar_texto(self, obj_resultado_ocr: ResultadoOCR) -> None:
        """
        Normaliza el texto completo y lst_texto_por_pagina del ResultadoOCR in-place.
        
        Normalización en dos pasos:
        1. Limpieza de espacios/tabs/newlines múltiples (clean_text).
        2. Normalización de acentos español (preserva Ñ/ñ, elimina tildes).
        
        Esto garantiza que TODA evaluación OCR posterior (título, frases clave,
        cédula, nombre del socio) trabaje sobre texto normalizado de forma
        consistente, usando normalizar_texto_espanol() que preserva Ñ/ñ.
        
        Args:
            obj_resultado_ocr: ResultadoOCR cuyo texto se normalizara.
        """
        if obj_resultado_ocr.str_texto_completo:
            obj_resultado_ocr.str_texto_completo = await self._procesador_ocr.add_normalizar_texto(
                obj_resultado_ocr.str_texto_completo
            )
            obj_resultado_ocr.str_texto_completo = ServicioValidacion.normalizar_texto_espanol(
                obj_resultado_ocr.str_texto_completo
            )
        
        if obj_resultado_ocr.lst_texto_por_pagina:
            lst_normalizado = []
            for str_texto_pagina in obj_resultado_ocr.lst_texto_por_pagina:
                if str_texto_pagina:
                    str_norm = await self._procesador_ocr.add_normalizar_texto(
                        str_texto_pagina
                    )
                    str_norm = ServicioValidacion.normalizar_texto_espanol(str_norm)
                    lst_normalizado.append(str_norm)
                else:
                    lst_normalizado.append(str_texto_pagina)
            obj_resultado_ocr.lst_texto_por_pagina = lst_normalizado
    
    # ========== CALIDAD DE VALIDACION ==========
    
    @staticmethod
    def calcular_calidad_validacion(flt_score: float) -> str:
        """
        Calcula la cadena de calidad basada en el score total de validacion.
        
        Args:
            flt_score: Score total de validacion (0.0 - 1.0).
            
        Returns:
            Cadena descriptiva: MUY ALTA, ALTA, MEDIA, BAJA o NO_EVALUADA.
        """
        if flt_score >= 0.95:
            return "MUY ALTA"
        elif flt_score >= 0.85:
            return "ALTA"
        elif flt_score >= 0.70:
            return "MEDIA"
        elif flt_score > 0.0:
            return "BAJA"
        return "NO_EVALUADA"
    
    # ========== VALIDACION DOCUMENTAL ==========
    
    def ejecutar_validacion_documental(
        self,
        obj_resultado_ocr: ResultadoOCR,
        str_titulo_esperado: str,
        lst_frases_clave: List[str],
        flt_umbral_titulo: float,
        flt_umbral_frases: float,
        flt_umbral_global: float,
        str_paginas_titulo: Optional[str] = None,
        int_min_frases_requeridas: int = 3,
        flt_peso_titulo: float = 0.4,
        flt_peso_frases: float = 0.6,
        int_max_contexto_chars: int = 100
    ):
        """
        Ejecuta validacion documental con titulo y frases clave.
        
        Args:
            obj_resultado_ocr: Resultado OCR con texto extraido.
            str_titulo_esperado: Titulo esperado del documento.
            lst_frases_clave: Lista de frases clave a buscar.
            flt_umbral_titulo: Umbral de similitud para titulo.
            flt_umbral_frases: Umbral de similitud para frases.
            flt_umbral_global: Umbral global de validacion.
            str_paginas_titulo: Paginas donde buscar titulo (opcional).
            int_min_frases_requeridas: Minimo de frases requeridas.
            flt_peso_titulo: Peso del titulo en score total.
            flt_peso_frases: Peso de frases en score total.
            int_max_contexto_chars: Maximo caracteres de contexto.
            
        Returns:
            ResultadoValidacion del servicio de dominio.
        """
        obj_config = ConfiguracionValidacion(
            flt_umbral_titulo=flt_umbral_titulo,
            flt_umbral_frases=flt_umbral_frases,
            flt_umbral_global=flt_umbral_global,
            int_min_frases_requeridas=int_min_frases_requeridas,
            flt_peso_titulo=flt_peso_titulo,
            flt_peso_frases=flt_peso_frases,
            str_paginas_titulo=str_paginas_titulo,
            int_max_contexto_chars=int_max_contexto_chars
        )
        
        return self._servicio_validacion.add_validar_documento(
            str_id_documento=obj_resultado_ocr.str_id_documento,
            str_texto_completo=obj_resultado_ocr.str_texto_completo,
            lst_texto_por_pagina=obj_resultado_ocr.lst_texto_por_pagina,
            obj_configuracion=obj_config,
            str_titulo_esperado=str_titulo_esperado,
            lst_frases_clave=lst_frases_clave
        )
    
    # ========== VALIDACION DE DATOS DEL SOCIO ==========
    
    def ejecutar_validacion_socio(
        self,
        obj_resultado_ocr: ResultadoOCR,
        str_cedula_socio: Optional[str],
        str_nombre_socio: Optional[str],
        flt_umbral: Optional[float] = None,
        int_pagina: Optional[int] = None,
        flt_porcentaje_superior: Optional[float] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Ejecuta validacion de datos del socio (cedula y nombre) con logging detallado.
        
        Args:
            obj_resultado_ocr: Resultado OCR con texto por pagina.
            str_cedula_socio: Cedula del socio a buscar.
            str_nombre_socio: Nombre del socio a buscar.
            flt_umbral: Umbral de similitud para datos del socio.
            int_pagina: Pagina especifica donde buscar.
            flt_porcentaje_superior: Porcentaje superior de la pagina.
            
        Returns:
            Diccionario con resultados de validacion del socio, o None si no hay datos.
        """
        if not str_cedula_socio and not str_nombre_socio:
            return None
        
        self._logger.debug(
            f"[VALIDACION SOCIO] Buscando datos del socio: cédula='{str_cedula_socio}', "
            f"nombre='{str_nombre_socio}'"
        )
        
        dic_datos_socio = self._servicio_validacion.add_buscar_datos_socio(
            str_cedula_socio=str_cedula_socio,
            str_nombre_socio=str_nombre_socio,
            lst_texto_por_pagina=obj_resultado_ocr.lst_texto_por_pagina,
            flt_umbral=flt_umbral,
            int_pagina=int_pagina,
            flt_porcentaje_superior=flt_porcentaje_superior
        )
        
        self._logger.debug(
            f"[VALIDACION SOCIO] Resultado: válido={dic_datos_socio['bln_datos_socio_validos']}, "
            f"Score combinado={dic_datos_socio['flt_score_combinado_socio']:.2%}, "
            f"Método={dic_datos_socio['str_metodo_validacion']}"
        )
        self._logger.debug(
            f"[VALIDACION SOCIO - CEDULA] "
            f"Esperada: '{dic_datos_socio['str_cedula_esperada']}' | "
            f"Detectada: '{dic_datos_socio['str_cedula_detectada']}' | "
            f"Similitud: {dic_datos_socio['flt_similitud_cedula']:.2%}"
        )
        self._logger.debug(
            f"[VALIDACION SOCIO - NOMBRE] "
            f"Esperado: '{dic_datos_socio['str_nombre_esperado']}' | "
            f"Detectado: '{dic_datos_socio['str_nombre_detectado']}' | "
            f"Similitud: {dic_datos_socio['flt_similitud_nombre']:.2%}"
        )
        
        if not dic_datos_socio['bln_datos_socio_validos']:
            self._logger.warning(
                "[VALIDACION SOCIO] Validación FALLIDA - datos del socio no coinciden"
            )
        
        return dic_datos_socio
    
    # ========== SERIALIZACION DE RESULTADOS ==========
    
    @staticmethod
    def convertir_resultado_validacion_a_dict(obj_resultado) -> Dict[str, Any]:
        """
        Convierte resultado de validacion documental a diccionario para response.
        
        Compatible con ResultadoOCR tanto del retorno de add_validar_documento
        (usa obj_metricas, flt_tiempo_procesamiento) como del ResultadoOCR principal
        del handler (usa obj_metricas_validacion, flt_tiempo_procesamiento_segundos).
        
        Args:
            obj_resultado: ResultadoOCR con datos de validacion documental.
            
        Returns:
            Diccionario con bln_documento_valido, metricas, titulo, frases, etc.
        """
        # Resolver obj_metricas (add_validar_documento) vs obj_metricas_validacion (handler principal)
        obj_metricas = getattr(obj_resultado, 'obj_metricas', None) or getattr(obj_resultado, 'obj_metricas_validacion', None)
        
        # Resolver flt_tiempo_procesamiento vs flt_tiempo_procesamiento_segundos
        flt_tiempo = getattr(obj_resultado, 'flt_tiempo_procesamiento', None)
        if flt_tiempo is None:
            flt_tiempo = getattr(obj_resultado, 'flt_tiempo_procesamiento_segundos', 0.0)
        
        # Calcular confianza de validacion (promedio ponderado: 40% titulo + 60% frases)
        flt_confianza_validacion = 0.0
        if obj_metricas:
            flt_sim_titulo = (
                obj_resultado.obj_coincidencia_titulo.flt_similitud
                if obj_resultado.obj_coincidencia_titulo and obj_resultado.obj_coincidencia_titulo.bln_encontrado
                else 0.0
            )
            flt_sim_frases = obj_metricas.flt_similitud_promedio_frases
            flt_confianza_validacion = (0.4 * flt_sim_titulo) + (0.6 * flt_sim_frases)
        
        dic_resultado = {
            "bln_documento_valido": obj_resultado.bln_documento_valido,
            "str_estado_validacion": obj_resultado.str_estado_validacion,
            "str_mensaje_validacion": getattr(obj_resultado, 'str_mensaje_validacion', None),
            "flt_tiempo_procesamiento": flt_tiempo,
            "flt_confianza_validacion": flt_confianza_validacion,
            "str_texto_completo": obj_resultado.str_texto_completo
        }
        
        # Metricas
        if obj_metricas:
            dic_resultado["dic_metricas"] = {
                "flt_score_total": obj_metricas.flt_score_total,
                "flt_score_titulo": obj_metricas.flt_score_titulo,
                "flt_score_frases": obj_metricas.flt_score_frases,
                "int_total_frases_buscadas": obj_metricas.int_total_frases_buscadas,
                "int_frases_encontradas": obj_metricas.int_frases_encontradas,
                "flt_porcentaje_frases_encontradas": obj_metricas.flt_porcentaje_frases_encontradas,
                "flt_similitud_promedio_frases": obj_metricas.flt_similitud_promedio_frases
            }
        
        # Titulo
        if obj_resultado.obj_coincidencia_titulo:
            titulo = obj_resultado.obj_coincidencia_titulo
            dic_resultado["dic_titulo"] = {
                "str_titulo_buscado": titulo.str_titulo_buscado,
                "bln_encontrado": titulo.bln_encontrado,
                "str_texto_encontrado": titulo.str_texto_encontrado or "",
                "flt_similitud": titulo.flt_similitud,
                "int_pagina": titulo.int_pagina or 1,
                "str_tipo_coincidencia": titulo.str_tipo_coincidencia
            }
        
        # Frases clave
        if obj_resultado.lst_coincidencias_frases:
            dic_resultado["lst_frases_clave"] = [
                {
                    "str_frase_buscada": frase.str_frase_buscada,
                    "bln_encontrada": frase.bln_encontrada,
                    "str_texto_encontrado": frase.str_texto_encontrado or "",
                    "flt_similitud": frase.flt_similitud,
                    "int_pagina": frase.int_pagina or 1,
                    "str_tipo_coincidencia": frase.str_tipo_coincidencia,
                    "str_contexto": frase.str_contexto or ""
                }
                for frase in obj_resultado.lst_coincidencias_frases
            ]
        
        return dic_resultado
    
    # ========== PIPELINE COMPLETO ==========
    
    async def procesar_documento_ocr(
        self,
        str_ruta_temporal: str,
        str_tipo_documento: str,
        str_id_documento: str,
        str_nombre_archivo: str,
        flt_umbral_request: Optional[float] = None
    ) -> ResultadoOCR:
        """
        Pipeline completo: configurar OCR -> procesar -> convertir -> construir -> normalizar.
        
        Args:
            str_ruta_temporal: Ruta al archivo temporal.
            str_tipo_documento: Tipo de documento (PDF, JPEG, etc.).
            str_id_documento: ID unico del documento.
            str_nombre_archivo: Nombre del archivo.
            flt_umbral_request: Umbral de confianza del request (opcional).
            
        Returns:
            ResultadoOCR completo con metricas calculadas y texto normalizado.
            
        Raises:
            ValueError: Si la configuracion OCR no esta disponible.
        """
        # 1. Configuracion
        dic_configuracion = self.construir_configuracion_ocr()
        flt_umbral = self.obtener_umbral_confianza(flt_umbral_request)
        
        # 2. Procesar documento
        self._logger.debug(f"OCR - Procesando documento: tipo={str_tipo_documento}")
        dic_resultado = await self._procesador_ocr.add_procesar_documento_completo(
            str_ruta_temporal,
            str_tipo_documento,
            flt_umbral_confianza_ocr=flt_umbral,
            dic_configuracion=dic_configuracion
        )
        
        bln_exito = dic_resultado.get('bln_exito', False)
        self._logger.debug(f"OCR - Procesamiento completado, exito={bln_exito}")
        
        # 3. Convertir detecciones
        lst_detecciones_raw = dic_resultado.get("lst_detecciones", [])
        self._logger.debug(f"OCR - Procesador retornó {len(lst_detecciones_raw)} detecciones")
        lst_detecciones = self.convertir_detecciones_raw(lst_detecciones_raw)
        
        # 4. Construir ResultadoOCR
        flt_umbral_usado = flt_umbral_request or flt_umbral
        obj_resultado_ocr = self.construir_resultado_ocr(
            str_id_documento=str_id_documento,
            str_nombre_archivo=str_nombre_archivo,
            dic_resultado=dic_resultado,
            lst_detecciones=lst_detecciones,
            flt_umbral_usado=flt_umbral_usado,
            dic_configuracion=dic_configuracion
        )
        
        # 5. Normalizar texto
        await self.normalizar_texto(obj_resultado_ocr)
        
        return obj_resultado_ocr
    
    def ejecutar_validacion_completa(
        self,
        obj_resultado_ocr: ResultadoOCR,
        vars_val,
        bln_transferir_a_resultado_ocr: bool = False
    ) -> Optional[Dict[str, Any]]:
        """
        Ejecuta validacion documental + socio y retorna dict unificado.
        
        Este metodo combina validacion documental y de socio en un solo flujo.
        
        Args:
            obj_resultado_ocr: Resultado OCR con texto extraido.
            vars_val: Variables de validacion con titulo, frases, umbrales, socio, etc.
            bln_transferir_a_resultado_ocr: Si True, copia metricas de validacion
                al obj_resultado_ocr (patron usado por EP3).
                
        Returns:
            Diccionario con resultados de validacion, o None si no hay datos suficientes.
        """
        if not vars_val.str_titulo_esperado or not vars_val.lst_frases_clave:
            return None
        
        # Ejecutar validacion documental
        obj_resultado_validado = self.ejecutar_validacion_documental(
            obj_resultado_ocr=obj_resultado_ocr,
            str_titulo_esperado=vars_val.str_titulo_esperado,
            lst_frases_clave=vars_val.lst_frases_clave,
            flt_umbral_titulo=vars_val.flt_umbral_titulo,
            flt_umbral_frases=vars_val.flt_umbral_frases,
            flt_umbral_global=vars_val.flt_umbral_validacion_promedio,
            str_paginas_titulo=vars_val.str_paginas_titulo
        )
        
        if not obj_resultado_validado.bln_documento_valido:
            self._logger.warning(
                f"[VALIDACION DOCUMENTAL] Documento NO válido: {obj_resultado_validado.str_mensaje_validacion}"
            )
        
        # Ejecutar validacion de datos del socio
        dic_datos_socio = self.ejecutar_validacion_socio(
            obj_resultado_ocr=obj_resultado_ocr,
            str_cedula_socio=vars_val.str_cedula_socio,
            str_nombre_socio=vars_val.str_nombre_socio,
            flt_umbral=vars_val.flt_umbral_datos_socio,
            int_pagina=vars_val.int_pagina_busqueda_socio,
            flt_porcentaje_superior=vars_val.flt_porcentaje_superior_socio
        )
        
        # Transferir metricas al ResultadoOCR si se solicita (patron EP3)
        if bln_transferir_a_resultado_ocr:
            # add_validar_documento retorna ResultadoOCR con obj_metricas, 
            # pero el handler principal usa obj_metricas_validacion
            obj_resultado_ocr.obj_metricas_validacion = obj_resultado_validado.obj_metricas
            obj_resultado_ocr.obj_coincidencia_titulo = obj_resultado_validado.obj_coincidencia_titulo
            obj_resultado_ocr.lst_coincidencias_frases = obj_resultado_validado.lst_coincidencias_frases
            obj_resultado_ocr.bln_documento_valido = obj_resultado_validado.bln_documento_valido
            obj_resultado_ocr.str_estado_validacion = obj_resultado_validado.str_estado_validacion
            obj_resultado_ocr.str_mensaje_validacion = obj_resultado_validado.str_mensaje_validacion
            obj_resultado_ocr.obj_configuracion_validacion = obj_resultado_validado.obj_configuracion_validacion
            if dic_datos_socio:
                obj_resultado_ocr.dic_datos_socio_validacion = dic_datos_socio
        
        # Serializar resultado
        dic_result = self.convertir_resultado_validacion_a_dict(obj_resultado_validado)
        
        if dic_datos_socio:
            dic_result["dic_datos_socio"] = dic_datos_socio
        
        return dic_result
