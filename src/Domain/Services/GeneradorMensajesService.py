"""
Servicio para generar mensajes de validación contextuales y consistentes.

Este servicio centraliza la lógica de generación de mensajes para los 3 endpoints:
- deteccion_firma_manuscrita
- validacion_ocr
- validacion_documento_completo_op1
"""

from typing import Optional, List
from src.Domain.Entities.ResultadoOCR import ResultadoOCR, EstadoOCR
from src.Domain.ValueObjects.TipoAlerta import TipoAlerta
from src.Domain.ValueObjects.AccionRecomendada import AccionRecomendada
from src.Domain.ValueObjects.MensajeValidacion import MensajeValidacion


# Constantes para mensajes reutilizables
MSG_SIN_FIRMAS = "Sin firmas manuscritas detectadas"
MSG_SIN_TEXTO = "Sin texto detectado"
MSG_REVISAR_CALIDAD = "Revisar calidad de imagen"
MSG_VERIFICADO_CON_OBSERVACIONES = "Documento verificado con observaciones"
MSG_VERIFICADO_CORRECTAMENTE = "Documento verificado correctamente"
MSG_DOCUMENTO_NO_CONFIRMADO = "No se pudo confirmar el documento"

# Constantes de etiquetas de validación (para lst_validaciones)
_LBL_FIRMAS = "Firmas manuscritas"
_LBL_CONTENIDO = "Contenido del documento"
_LBL_DATOS_SOCIO = "Datos del socio"
_LBL_TITULO = "Título del documento"
_LBL_EXTRACCION = "Extracción de texto"


class GeneradorMensajesService:
    """
    Servicio de dominio para generar mensajes de validación contextuales.
    
    Genera mensajes descriptivos y accionables basados en los resultados
    de detección de firmas, OCR y validaciones completas.
    """
    
    def __init__(self):
        """Inicializa el servicio generador de mensajes"""
        pass
    
    # ========== MÉTODOS PÚBLICOS ==========

    def generar_mensaje_firmas(
        self,
        int_firmas_detectadas: int,
        bln_deteccion_exitosa: bool,
        flt_confianza_promedio: Optional[float] = None,
        int_firmas_distintas: Optional[int] = None,
        str_error: Optional[str] = None,
        flt_umbral_confianza: Optional[float] = None
    ) -> MensajeValidacion:
        """Genera mensaje para el endpoint de detección de firmas manuscritas."""
        if not bln_deteccion_exitosa or str_error:
            return self._crear_mensaje_error_firmas(str_error)
        if int_firmas_detectadas == 0:
            return self._crear_mensaje_sin_firmas()
        return self._crear_mensaje_firmas_exitoso(
            int_firmas_detectadas, flt_confianza_promedio,
            int_firmas_distintas, flt_umbral_confianza
        )

    def generar_mensaje_ocr(
        self,
        obj_resultado_ocr: ResultadoOCR,
        str_titulo_documento: Optional[str] = None,
        str_error: Optional[str] = None,
        int_total_paginas: Optional[int] = None,
        dic_datos_socio: Optional[dict] = None
    ) -> MensajeValidacion:
        """Genera mensaje para el endpoint de validación OCR."""
        if str_error or obj_resultado_ocr.str_estado == EstadoOCR.ERROR:
            return self._crear_mensaje_error_ocr(str_error)

        bln_tiene_texto = bool(
            obj_resultado_ocr.str_texto_completo and
            obj_resultado_ocr.str_texto_completo.strip()
        )

        if not bln_tiene_texto:
            return self._crear_mensaje_ocr_sin_texto(dic_datos_socio)

        lst_validaciones = []
        bln_hay_advertencias = False
        bln_titulo_no_encontrado = False

        bln_titulo_no_ok = self._evaluar_titulo_ocr(obj_resultado_ocr, str_titulo_documento, lst_validaciones)
        bln_titulo_no_encontrado = bln_titulo_no_encontrado or bln_titulo_no_ok

        bln_frases_no_validadas = self._evaluar_frases_ocr(obj_resultado_ocr, lst_validaciones)

        bln_socio_advertencia = self._evaluar_datos_socio_ocr(dic_datos_socio, lst_validaciones)
        bln_hay_advertencias = bln_hay_advertencias or bln_socio_advertencia

        int_paginas = int_total_paginas or obj_resultado_ocr.int_total_paginas
        return self._construir_resultado_ocr(lst_validaciones, bln_titulo_no_encontrado, bln_frases_no_validadas, bln_hay_advertencias, int_paginas)

    def generar_mensaje_validacion_completa(
        self,
        int_firmas_detectadas: int,
        bln_firmas_exitosas: bool,
        obj_resultado_ocr: ResultadoOCR,
        str_titulo_documento: Optional[str] = None,
        str_error: Optional[str] = None,
        int_firmas_distintas: Optional[int] = None,
        flt_confianza_firmas: Optional[float] = None,
        int_total_paginas: Optional[int] = None,
        flt_score_validacion: Optional[float] = None,
        flt_umbral_confianza_firmas: Optional[float] = None,
        dic_datos_socio: Optional[dict] = None
    ) -> MensajeValidacion:
        """Genera mensaje para el endpoint de validación completa (firmas + OCR)."""
        if str_error:
            return self._crear_mensaje_error_validacion_completa(str_error)

        bln_tiene_firmas = int_firmas_detectadas > 0 and bln_firmas_exitosas
        bln_tiene_texto = bool(
            obj_resultado_ocr and
            obj_resultado_ocr.str_texto_completo and
            obj_resultado_ocr.str_texto_completo.strip()
        )

        lst_validaciones = []
        bln_hay_advertencias = False
        bln_titulo_no_encontrado = False

        # 1. Firmas
        bln_firmas_warn, bln_firmas_aprobadas = self._evaluar_firmas_completa(
            bln_tiene_firmas, int_firmas_detectadas, int_firmas_distintas,
            flt_confianza_firmas, flt_umbral_confianza_firmas, lst_validaciones
        )
        bln_hay_advertencias = bln_hay_advertencias or bln_firmas_warn

        # 2. Título (no bloqueante — continuar sin validación si no se encuentra)
        if bln_tiene_texto:
            bln_titulo_no_ok = self._evaluar_titulo_ocr(obj_resultado_ocr, str_titulo_documento, lst_validaciones)
            bln_titulo_no_encontrado = bln_titulo_no_encontrado or bln_titulo_no_ok
        else:
            lst_validaciones.append({
                "str_validacion": _LBL_CONTENIDO,
                "str_resultado": "No se logró leer el contenido del documento",
                "bln_aprobado": False
            })
            bln_hay_advertencias = True

        # 3. Frases clave
        bln_frases_no_validadas = False
        if bln_tiene_texto:
            bln_frases_no_validadas = self._evaluar_frases_ocr(obj_resultado_ocr, lst_validaciones)

        # 4. Datos del socio
        bln_socio_warn = self._evaluar_datos_socio_completa(dic_datos_socio, bln_tiene_texto, lst_validaciones)
        bln_hay_advertencias = bln_hay_advertencias or bln_socio_warn

        return self._construir_resultado_completa(
            lst_validaciones, bln_titulo_no_encontrado, bln_frases_no_validadas,
            bln_hay_advertencias, bln_firmas_aprobadas, flt_confianza_firmas,
            int_total_paginas, flt_score_validacion,
            bln_sin_texto_ocr=not bln_tiene_texto
        )

    def generar_mensaje_error_validacion_previa(
        self,
        str_tipo_error: str,
        str_mensaje_error: str,
        str_info_adicional: str = ""
    ) -> MensajeValidacion:
        """Genera mensaje para errores de validación previa (bloqueantes)."""
        dic_mensajes = {
            "EXCESO_PAGINAS": {
                "titulo": "Documento excede el límite de páginas",
                "accion": "Envíe un documento con menos páginas"
            },
            "TIPO_INVALIDO": {
                "titulo": "Tipo de documento no válido",
                "accion": "Envíe un documento en formato PDF o imagen"
            },
            "PESO_EXCESIVO": {
                "titulo": "Documento demasiado grande",
                "accion": "Envíe un documento más liviano"
            },
            "PESO_INSUFICIENTE": {
                "titulo": "Documento demasiado pequeño",
                "accion": "Verifique que el archivo esté completo y no esté dañado"
            },
            "FORMATO_INVALIDO": {
                "titulo": "Formato de archivo no compatible",
                "accion": "Verifique el formato del documento"
            },
            "DOCUMENTO_CORRUPTO": {
                "titulo": "Documento corrupto o dañado",
                "accion": "Envíe un documento válido"
            },
            "DEFAULT": {
                "titulo": "Error de validación",
                "accion": "Verifique los datos enviados"
            }
        }
        config_mensaje = dic_mensajes.get(str_tipo_error, dic_mensajes["DEFAULT"])

        str_resultado = str_mensaje_error
        if str_info_adicional:
            str_resultado += f". {str_info_adicional}"
        str_resultado += f". {config_mensaje['accion']}"

        return MensajeValidacion(
            str_tipo_alerta=TipoAlerta.ERROR,
            str_titulo_principal=config_mensaje["titulo"],
            lst_validaciones=[{
                "str_validacion": "Validación del documento",
                "str_resultado": str_resultado,
                "bln_aprobado": False
            }],
            bln_puede_continuar=False,
            str_accion_recomendada=AccionRecomendada.RECHAZAR,
            bln_firmas_aprobadas=False
        )

    # ========== MÉTODOS PRIVADOS - EVALUADORES (compartidos EP2 / EP3) ==========

    def _evaluar_titulo_ocr(self, obj_resultado_ocr: ResultadoOCR, str_titulo_documento: Optional[str], lst_validaciones: list) -> bool:
        """Evalúa validación de título. Retorna True si es bloqueante."""
        if not str_titulo_documento:
            return False
        bln_titulo_valido = True
        if hasattr(obj_resultado_ocr, 'obj_coincidencia_titulo') and obj_resultado_ocr.obj_coincidencia_titulo:
            bln_titulo_valido = obj_resultado_ocr.obj_coincidencia_titulo.bln_encontrado
        lst_validaciones.append({
            "str_validacion": _LBL_TITULO,
            "str_resultado": f"«{str_titulo_documento}» verificado correctamente" if bln_titulo_valido else f"No corresponde a «{str_titulo_documento}»",
            "bln_aprobado": bln_titulo_valido
        })
        return not bln_titulo_valido

    def _evaluar_frases_ocr(self, obj_resultado_ocr: ResultadoOCR, lst_validaciones: list) -> bool:
        """Evalúa coincidencias de frases clave. Retorna True si las frases NO pasaron validación."""
        if not obj_resultado_ocr.lst_coincidencias_frases:
            return False
        int_total = len(obj_resultado_ocr.lst_coincidencias_frases)
        int_encontradas = sum(1 for f in obj_resultado_ocr.lst_coincidencias_frases if f.bln_encontrada)
        bln_aprobado = int_encontradas == int_total
        lst_validaciones.append({
            "str_validacion": _LBL_CONTENIDO,
            "str_resultado": f"{int_encontradas} de {int_total} referencias verificadas",
            "bln_aprobado": bln_aprobado
        })
        return not bln_aprobado

    def _evaluar_datos_socio_ocr(self, dic_datos_socio: Optional[dict], lst_validaciones: list) -> bool:
        """Evalúa datos del socio. Retorna True si hay advertencias."""
        if not dic_datos_socio:
            return False
        if dic_datos_socio.get("bln_datos_socio_validos"):
            lst_validaciones.append({
                "str_validacion": _LBL_DATOS_SOCIO,
                "str_resultado": "Cédula y nombre confirmados en el documento",
                "bln_aprobado": True
            })
            return False
        # Datos no válidos
        flt_sim_ced = dic_datos_socio.get('flt_similitud_cedula', 0.0)
        flt_sim_nom = dic_datos_socio.get('flt_similitud_nombre', 0.0)
        str_ced = dic_datos_socio.get('str_cedula_esperada', '')
        str_nom = dic_datos_socio.get('str_nombre_esperado', '')
        arr_items = []
        if str_ced:
            arr_items.append(f"cédula ({flt_sim_ced:.0%})")
        if str_nom:
            arr_items.append(f"nombre ({flt_sim_nom:.0%})")
        str_resultado = (
            f"No se pudieron confirmar {', '.join(arr_items)}. "
            "Verificar que el documento pertenezca al socio"
        ) if arr_items else "No se pudieron verificar los datos del socio"
        lst_validaciones.append({
            "str_validacion": _LBL_DATOS_SOCIO,
            "str_resultado": str_resultado,
            "bln_aprobado": False
        })
        return True

    def _evaluar_firmas_completa(self, bln_tiene_firmas, int_firmas, int_distintas, flt_conf, flt_umbral, lst_validaciones) -> tuple:
        """Evalúa firmas para validación completa. Returns (bln_warning, bln_aprobadas)."""
        if not bln_tiene_firmas:
            lst_validaciones.append({
                "str_validacion": _LBL_FIRMAS,
                "str_resultado": "No se detectaron firmas en el documento",
                "bln_aprobado": False
            })
            return True, False

        str_plural = "firma" if int_firmas == 1 else "firmas"
        str_resultado = f"Se detectaron {int_firmas} {str_plural}"
        if int_distintas and int_distintas != int_firmas:
            str_resultado += f" ({int_distintas} únicas)"

        bln_aprobado = True
        if flt_umbral is not None and flt_conf is not None and flt_conf < flt_umbral:
            bln_aprobado = False

        lst_validaciones.append({
            "str_validacion": _LBL_FIRMAS,
            "str_resultado": str_resultado,
            "bln_aprobado": bln_aprobado
        })
        return (not bln_aprobado), bln_aprobado

    def _evaluar_datos_socio_completa(self, dic_datos_socio, bln_tiene_texto: bool, lst_validaciones: list) -> bool:
        """Evalúa datos del socio para validación completa. Returns bln_warning."""
        if dic_datos_socio:
            return self._evaluar_datos_socio_ocr(dic_datos_socio, lst_validaciones)
        if not bln_tiene_texto:
            lst_validaciones.append({
                "str_validacion": _LBL_DATOS_SOCIO,
                "str_resultado": "No se pudieron verificar (sin texto disponible)",
                "bln_aprobado": False
            })
        return False

    # ========== MÉTODOS PRIVADOS - CONSTRUCTORES DE RESULTADO ==========

    def _construir_resultado_ocr(self, lst_validaciones: list, bln_titulo_no_encontrado: bool, bln_frases_no_validadas: bool, bln_hay_advertencias: bool, int_paginas: int) -> MensajeValidacion:
        """Construye MensajeValidacion final para OCR según flags de resultado."""
        # BLOQUEANTE: Si título Y frases fallan, el documento no corresponde
        if bln_titulo_no_encontrado and bln_frases_no_validadas:
            return MensajeValidacion(
                str_tipo_alerta=TipoAlerta.ERROR,
                str_titulo_principal=MSG_DOCUMENTO_NO_CONFIRMADO,
                lst_validaciones=lst_validaciones,
                bln_puede_continuar=False,
                str_accion_recomendada=AccionRecomendada.RECHAZAR,
                int_total_paginas=int_paginas
            )
        if bln_titulo_no_encontrado:
            return MensajeValidacion(
                str_tipo_alerta=TipoAlerta.WARNING,
                str_titulo_principal=MSG_DOCUMENTO_NO_CONFIRMADO,
                lst_validaciones=lst_validaciones,
                bln_puede_continuar=True,
                str_accion_recomendada=AccionRecomendada.CONTINUAR_SIN_VALIDACION,
                int_total_paginas=int_paginas
            )
        if bln_hay_advertencias:
            return MensajeValidacion(
                str_tipo_alerta=TipoAlerta.WARNING,
                str_titulo_principal=MSG_VERIFICADO_CON_OBSERVACIONES,
                lst_validaciones=lst_validaciones,
                bln_puede_continuar=True,
                str_accion_recomendada=AccionRecomendada.CONTINUAR,
                int_total_paginas=int_paginas
            )
        return MensajeValidacion(
            str_tipo_alerta=TipoAlerta.SUCCESS,
            str_titulo_principal=MSG_VERIFICADO_CORRECTAMENTE,
            lst_validaciones=lst_validaciones,
            bln_puede_continuar=True,
            str_accion_recomendada=AccionRecomendada.CONTINUAR,
            int_total_paginas=int_paginas
        )

    def _construir_resultado_completa(
        self, lst_validaciones, bln_titulo_no_encontrado, bln_frases_no_validadas,
        bln_hay_advertencias, bln_firmas_aprobadas, flt_conf_firmas, int_total_pag, flt_score_val,
        bln_sin_texto_ocr: bool = False
    ) -> MensajeValidacion:
        """Construye MensajeValidacion final para validación completa."""
        # BLOQUEANTE: Si título Y frases fallan, el documento no corresponde
        if bln_titulo_no_encontrado and bln_frases_no_validadas:
            str_tipo = TipoAlerta.ERROR
            str_titulo = MSG_DOCUMENTO_NO_CONFIRMADO
            bln_continuar = False
            str_accion = AccionRecomendada.RECHAZAR
        elif bln_titulo_no_encontrado:
            str_tipo = TipoAlerta.WARNING
            str_titulo = MSG_DOCUMENTO_NO_CONFIRMADO
            bln_continuar = True
            str_accion = AccionRecomendada.CONTINUAR_SIN_VALIDACION
        elif bln_sin_texto_ocr:
            # No se pudo extraer texto: la validación OCR no se realizó
            str_tipo = TipoAlerta.WARNING
            str_titulo = MSG_VERIFICADO_CON_OBSERVACIONES
            bln_continuar = True
            str_accion = AccionRecomendada.CONTINUAR_SIN_VALIDACION
        elif bln_hay_advertencias:
            str_tipo = TipoAlerta.WARNING
            str_titulo = MSG_VERIFICADO_CON_OBSERVACIONES
            bln_continuar = True
            str_accion = AccionRecomendada.CONTINUAR
        else:
            str_tipo = TipoAlerta.SUCCESS
            str_titulo = MSG_VERIFICADO_CORRECTAMENTE
            bln_continuar = True
            str_accion = AccionRecomendada.CONTINUAR

        flt_score_global = self._calcular_score_global(flt_conf_firmas, flt_score_val)

        return MensajeValidacion(
            str_tipo_alerta=str_tipo,
            str_titulo_principal=str_titulo,
            lst_validaciones=lst_validaciones,
            bln_puede_continuar=bln_continuar,
            str_accion_recomendada=str_accion,
            bln_firmas_aprobadas=bln_firmas_aprobadas,
            int_total_paginas=int_total_pag,
            flt_score_validacion_combinada=flt_score_global
        )

    def _calcular_score_global(self, flt_conf_firmas: Optional[float], flt_score_val: Optional[float]) -> Optional[float]:
        """Calcula score global combinando firmas y OCR."""
        if flt_conf_firmas is not None and flt_score_val is not None:
            return (flt_conf_firmas + flt_score_val) / 2.0
        if flt_conf_firmas is not None:
            return flt_conf_firmas
        if flt_score_val is not None:
            return flt_score_val
        return None

    def _es_titulo_valido(self, obj_resultado_ocr, bln_tiene_texto: bool) -> bool:
        """Verifica si el título del documento es válido."""
        if not bln_tiene_texto:
            return True
        if not hasattr(obj_resultado_ocr, 'obj_coincidencia_titulo'):
            return True
        if obj_resultado_ocr.obj_coincidencia_titulo:
            return obj_resultado_ocr.obj_coincidencia_titulo.bln_encontrado
        return True

    # ========== MÉTODOS PRIVADOS - FIRMAS (EP1) ==========

    def _crear_mensaje_firmas_exitoso(
        self,
        int_cantidad: int,
        flt_confianza_promedio: Optional[float],
        int_firmas_distintas: Optional[int] = None,
        flt_umbral_confianza: Optional[float] = None
    ) -> MensajeValidacion:
        """Mensaje para detección exitosa de firmas."""
        str_plural = "firma" if int_cantidad == 1 else "firmas"
        str_resultado = f"Se detectaron {int_cantidad} {str_plural}"
        if int_firmas_distintas is not None and int_firmas_distintas != int_cantidad:
            str_plural_d = "única" if int_firmas_distintas == 1 else "únicas"
            str_resultado += f" ({int_firmas_distintas} {str_plural_d})"
        if flt_confianza_promedio is not None:
            str_resultado += f" con {int(flt_confianza_promedio * 100)}% de confianza"

        bln_aprobado = True
        str_tipo_alerta = TipoAlerta.SUCCESS
        str_accion = AccionRecomendada.CONTINUAR

        if flt_umbral_confianza is not None and flt_confianza_promedio is not None:
            if flt_confianza_promedio < flt_umbral_confianza:
                bln_aprobado = False
                str_tipo_alerta = TipoAlerta.WARNING
                str_accion = AccionRecomendada.REVISAR

        return MensajeValidacion(
            str_tipo_alerta=str_tipo_alerta,
            str_titulo_principal=MSG_VERIFICADO_CORRECTAMENTE if bln_aprobado else MSG_VERIFICADO_CON_OBSERVACIONES,
            lst_validaciones=[{
                "str_validacion": _LBL_FIRMAS,
                "str_resultado": str_resultado,
                "bln_aprobado": bln_aprobado
            }],
            bln_puede_continuar=True,
            str_accion_recomendada=str_accion,
            bln_firmas_aprobadas=bln_aprobado
        )

    def _crear_mensaje_sin_firmas(self) -> MensajeValidacion:
        """Mensaje cuando no se detectan firmas."""
        return MensajeValidacion(
            str_tipo_alerta=TipoAlerta.WARNING,
            str_titulo_principal="Documento sin firmas manuscritas",
            lst_validaciones=[{
                "str_validacion": _LBL_FIRMAS,
                "str_resultado": "No se detectaron firmas en el documento",
                "bln_aprobado": False
            }],
            bln_puede_continuar=False,
            str_accion_recomendada=AccionRecomendada.RECHAZAR
        )

    def _crear_mensaje_error_firmas(self, str_error: Optional[str]) -> MensajeValidacion:
        """Mensaje para errores técnicos en detección de firmas - INFORMATIVO."""
        if str_error:
            str_resultado = f"No se pudo analizar el documento ({str_error})"
        else:
            str_resultado = "No se pudo verificar la presencia de firmas"
        return MensajeValidacion(
            str_tipo_alerta=TipoAlerta.WARNING,
            str_titulo_principal="No se pudo validar el documento",
            lst_validaciones=[{
                "str_validacion": _LBL_FIRMAS,
                "str_resultado": str_resultado,
                "bln_aprobado": False
            }],
            bln_puede_continuar=True,
            str_accion_recomendada=AccionRecomendada.CONTINUAR_SIN_VALIDACION
        )

    # ========== MÉTODOS PRIVADOS - OCR (EP2) ==========

    def _crear_mensaje_error_ocr(self, str_error: Optional[str]) -> MensajeValidacion:
        """Mensaje para errores técnicos en OCR - INFORMATIVO (permite continuar)."""
        if str_error:
            str_resultado = f"No se pudo procesar el documento: {str_error}"
        else:
            str_resultado = "No se pudo leer el documento"
        return MensajeValidacion(
            str_tipo_alerta=TipoAlerta.WARNING,
            str_titulo_principal="No se pudo procesar el documento",
            lst_validaciones=[{
                "str_validacion": "Lectura del documento",
                "str_resultado": str_resultado,
                "bln_aprobado": False
            }],
            bln_puede_continuar=True,
            str_accion_recomendada=AccionRecomendada.CONTINUAR_SIN_VALIDACION
        )

    def _crear_mensaje_ocr_sin_texto(self, dic_datos_socio: Optional[dict]) -> MensajeValidacion:
        """Crea mensaje para documentos sin texto extraído."""
        lst_validaciones = [{
            "str_validacion": _LBL_CONTENIDO,
            "str_resultado": "No se logró extraer texto del documento",
            "bln_aprobado": False
        }]
        if dic_datos_socio:
            lst_validaciones.append({
                "str_validacion": _LBL_DATOS_SOCIO,
                "str_resultado": "No se pudieron verificar (sin texto disponible)",
                "bln_aprobado": False
            })
        return MensajeValidacion(
            str_tipo_alerta=TipoAlerta.WARNING,
            str_titulo_principal=MSG_VERIFICADO_CON_OBSERVACIONES,
            lst_validaciones=lst_validaciones,
            bln_puede_continuar=True,
            str_accion_recomendada=AccionRecomendada.CONTINUAR_SIN_VALIDACION
        )

    # ========== MÉTODOS PRIVADOS - VALIDACIÓN COMPLETA (EP3) ==========

    def _crear_mensaje_error_validacion_completa(self, _str_error: str) -> MensajeValidacion:
        """Mensaje para errores técnicos en validación completa - INFORMATIVO."""
        return MensajeValidacion(
            str_tipo_alerta=TipoAlerta.WARNING,
            str_titulo_principal="No se pudo validar el documento",
            lst_validaciones=[
                {"str_validacion": _LBL_FIRMAS, "str_resultado": "No se pudo analizar", "bln_aprobado": False},
                {"str_validacion": _LBL_CONTENIDO, "str_resultado": "No se pudo analizar", "bln_aprobado": False}
            ],
            bln_puede_continuar=True,
            str_accion_recomendada=AccionRecomendada.CONTINUAR_SIN_VALIDACION,
            flt_score_validacion_combinada=0.0
        )
