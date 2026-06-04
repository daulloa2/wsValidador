class ConstantesValidacion:
    """
    Constantes para validacion de reglas de negocio.
    """

    # Rangos de confianza
    FLT_CONFIANZA_MINIMA = 0.0
    FLT_CONFIANZA_MAXIMA = 1.0
    FLT_CONFIANZA_PREDETERMINADA = 0.5
    FLT_CONFIANZA_ALTA = 0.7

    # Rangos de porcentaje
    FLT_PORCENTAJE_MINIMO = 0.0
    FLT_PORCENTAJE_MAXIMO = 100.0

    # Umbrales de similitud
    FLT_UMBRAL_IOU_PREDETERMINADO = 0.5
    FLT_UMBRAL_SIMILITUD_FIRMAS = 0.8

    # Dimensiones de imagen
    INT_DIMENSION_MINIMA = 1
    INT_AREA_FIRMA_MINIMA = 100

    # Longitudes de cadena
    INT_LONGITUD_IDENTIFICADOR_MAXIMA = 255
    INT_LONGITUD_IDENTIFICADOR_CORTO = 8
    INT_LONGITUD_CADENA_MINIMA = 1

    # Valores de dimensiones
    INT_DIMENSION_CERO = 0

    # Timeout y configuracion HTTP
    INT_TIMEOUT_HTTP_PREDETERMINADO = 30  # segundos

class ConstantesModelo:
    """
    Constantes relacionadas con modelos de IA.
    """

    STR_VERSION_MODELO_PREDETERMINADA = "1.0.0"
    STR_NOMBRE_CLASE_PREDETERMINADO = "firma"
    INT_CLASE_FIRMA_PREDETERMINADA = 0

class ConstantesDocumento:
    """
    Constantes relacionadas con documentos.
    """

    INT_PAGINA_MINIMA = 1
    INT_PAGINA_PREDETERMINADA = 1
    INT_TAMANIO_BYTES_MINIMO = 0

class MensajesValidacion:
    """
    Mensajes de validacion estandarizados.
    """

    MSG_DOCUMENTO_NONE = "El documento no puede ser None"
    MSG_IDENTIFICADOR_VACIO = "El identificador no puede estar vacio"
    MSG_CADENA_VACIA = "no puede estar vacio"
    MSG_VALOR_NEGATIVO = "no puede ser negativo"
    MSG_FUERA_RANGO = "debe estar entre {min} y {max}"
    MSG_MODELO_VACIO = "El nombre del modelo no puede estar vacio"
    MSG_UMBRAL_INVALIDO = "El umbral de confianza debe estar entre 0.0 y 1.0"
    MSG_PORCENTAJE_INVALIDO = "El porcentaje debe estar entre 0.0 y 100.0"
    MSG_DIMENSIONES_INVALIDAS = "Dimensiones de imagen invalidas"
    MSG_COORDENADAS_INVALIDAS = "Coordenadas de bounding box invalidas: x1 <= x2 y y1 <= y2"
    MSG_AREA_INVALIDA = "El area de la deteccion debe ser positiva"
    MSG_MENSAJE_ERROR_VACIO = "El mensaje de error no puede estar vacio"
    MSG_LONGITUD_EXCEDIDA = "excede la longitud maxima de {max} caracteres"

class EstadosResultado:
    """
    Estados posibles para str_resultado_deteccion.
    """
    EXITOSO = "EXITOSO"
    ERROR = "ERROR"
    INVALIDO = "INVALIDO"

class MensajesResultado:
    """
    Mensajes estandarizados para str_mensaje_deteccion (breves, técnicos).
    
    NOTA: Estos mensajes son complementarios a dic_mensajes_validacion.
    - dic_resultados_*["str_mensaje_*"]: Mensaje breve técnico (estas constantes)
    - dic_mensajes_validacion: Estructura completa con recomendaciones (GeneradorMensajesService)
    """
    # Mensajes de exito
    MSG_SIN_FIRMAS_DETECTADAS = "No se detectaron firmas manuscritas en el documento"
    
    @staticmethod
    def obtener_mensaje_firmas_detectadas(int_firmas: int, int_paginas: int) -> str:
        """Genera mensaje con plural correcto para firmas y páginas"""
        str_firmas = "1 firma distinta" if int_firmas == 1 else f"{int_firmas} firmas distintas"
        str_paginas = "1 página" if int_paginas == 1 else f"{int_paginas} páginas"
        str_verbo = "detectó" if int_firmas == 1 else "detectaron"
        return f"Se {str_verbo} {str_firmas} en {str_paginas}"
    
    # Mensajes OCR y validacion documental (proceso unificado)
    MSG_SIN_TEXTO_DETECTADO = "No se detecto texto en el documento"
    MSG_TEXTO_EXTRAIDO_EXITOSAMENTE = "Texto extraido exitosamente de {paginas} paginas"
    MSG_TEXTO_VALIDADO_EXITOSAMENTE = "Documento validado correctamente: Titulo y referencias validadas en {paginas} paginas"
    MSG_DOCUMENTO_NO_CUMPLE_VALIDACION = "El documento no cumple con los criterios de validacion requeridos"
    MSG_CALIDAD_OCR_BAJA = "Advertencia: calidad OCR baja"


class ConstantesOCR:
    """
    Constantes relacionadas con procesamiento OCR.
    """
    
    # Umbrales de confianza OCR
    FLT_CONFIANZA_OCR_MINIMA = 0.0
    FLT_CONFIANZA_OCR_MAXIMA = 1.0
    FLT_CONFIANZA_OCR_PREDETERMINADA = 0.4
    FLT_CONFIANZA_OCR_ALTA = 0.8
    FLT_CONFIANZA_OCR_MEDIA = 0.6
    
    # Limites de procesamiento
    INT_MIN_CARACTERES_TEXTO = 10


class MensajesValidacionOCR:
    """
    Mensajes de validacion para OCR.
    """
    
    MSG_TEXTO_INSUFICIENTE = "Texto extraido insuficiente (minimo {min} caracteres)"
    MSG_CONFIANZA_BAJA = "Confianza promedio ({confianza:.2f}) por debajo del umbral ({umbral:.2f})"
    MSG_DOCUMENTO_SIN_TEXTO = "El documento no contiene texto detectable"


class ConstantesHashID:
    """
    Constantes para generacion de IDs de firmas.
    """

    STR_PREFIJO_FIRMA_ID = "firma_"
    INT_LONGITUD_HASH_MD5 = 8
