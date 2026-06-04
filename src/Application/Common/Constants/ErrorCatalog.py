from dataclasses import dataclass
from typing import Dict, Optional


@dataclass(frozen=True)
class ErrorDefinition:
    """
    Definicion inmutable de un error del sistema.

    Args:
        codigo (str): Codigo de error.
        mensaje (str): Mensaje de error.
        categoria (str): Categoria del error (VALIDACION, PROCESAMIENTO, NEGOCIO, SISTEMA).
        descripcion_tecnica (Optional[str]): Descripcion tecnica opcional.
    """
    codigo: str
    mensaje: str
    categoria: str  # "VALIDACION", "PROCESAMIENTO", "NEGOCIO", "SISTEMA"
    descripcion_tecnica: Optional[str] = None


class ErrorCatalog:
    """
    Catalogo centralizado de codigos de error.

    Gestiona codigos como VAL001, VAL002, etc. para evitar duplicidad y facilitar el mantenimiento.

    Categorias:
        VAL: Errores de validacion de entrada
        PROC: Errores de procesamiento ML
        NEG: Errores de logica de negocio
        SYS: Errores de sistema o infraestructura
    """
    
    # ========== ERRORES DE VALIDACIÓN (VAL) ==========
    
    DOCUMENTO_EXCEDE_PAGINAS = ErrorDefinition(
        codigo="VAL001",
        mensaje="El documento excede el número máximo de páginas permitidas",
        categoria="VALIDACION",
        descripcion_tecnica="Documento con más páginas que el límite configurado"
    )
    
    DOCUMENTO_BASE64_INVALIDO = ErrorDefinition(
        codigo="VAL002",
        mensaje="El documento Base64 proporcionado no es válido",
        categoria="VALIDACION",
        descripcion_tecnica="Error al decodificar Base64 o contenido corrupto"
    )
    
    TIPO_DOCUMENTO_NO_SOPORTADO = ErrorDefinition(
        codigo="VAL003",
        mensaje="El tipo de documento no está soportado",
        categoria="VALIDACION",
        descripcion_tecnica="Tipo MIME o extensión no permitida"
    )
    
    DOCUMENTO_VACIO = ErrorDefinition(
        codigo="VAL004",
        mensaje="El documento no contiene páginas válidas",
        categoria="VALIDACION",
        descripcion_tecnica="PDF sin páginas o imagen inválida"
    )
    
    UMBRAL_CONFIANZA_INVALIDO = ErrorDefinition(
        codigo="VAL005",
        mensaje="El umbral de confianza debe estar entre 0.0 y 1.0",
        categoria="VALIDACION",
        descripcion_tecnica="Valor fuera del rango permitido"
    )
    
    PAGINAS_INVALIDAS = ErrorDefinition(
        codigo="VAL006",
        mensaje="El rango de páginas especificado no es válido",
        categoria="VALIDACION",
        descripcion_tecnica="Formato incorrecto o páginas fuera de rango"
    )
    
    MAGIC_NUMBERS_NO_COINCIDEN = ErrorDefinition(
        codigo="VAL007",
        mensaje="Tipo de archivo no soportado",
        categoria="VALIDACION",
        descripcion_tecnica="Los magic numbers del archivo no corresponden al tipo especificado"
    )
    
    PARAMETROS_INVALIDOS_PARA_TIPO = ErrorDefinition(
        codigo="VAL008",
        mensaje="Los parámetros especificados no son válidos para este tipo de documento",
        categoria="VALIDACION",
        descripcion_tecnica="Parámetros como str_paginas o str_max_num_paginas solo aplican a PDFs"
    )
    
    FORMATO_NO_SOPORTADO = ErrorDefinition(
        codigo="VAL009",
        mensaje="El formato del documento no está soportado",
        categoria="VALIDACION",
        descripcion_tecnica="Solo se aceptan: PDF, JPEG, PNG, TIFF, BMP"
    )
    
    TAMANO_ARCHIVO_INVALIDO = ErrorDefinition(
        codigo="VAL010",
        mensaje="El tamaño del archivo no es válido",
        categoria="VALIDACION",
        descripcion_tecnica="El archivo supera el tamaño máximo permitido o está vacío"
    )
    
    BASE64_INVALIDO = ErrorDefinition(
        codigo="VAL011",
        mensaje="El contenido Base64 del documento no es válido",
        categoria="VALIDACION",
        descripcion_tecnica="No se pudo decodificar el string Base64 proporcionado"
    )
    
    ARCHIVO_CORRUPTO = ErrorDefinition(
        codigo="VAL012",
        mensaje="El archivo está corrupto o truncado",
        categoria="VALIDACION",
        descripcion_tecnica="El archivo no tiene la estructura completa esperada para su formato"
    )
    
    # ========== ERRORES DE PROCESAMIENTO (PROC) ==========
    
    ERROR_DECODIFICACION_IMAGEN = ErrorDefinition(
        codigo="PROC001",
        mensaje="Error al decodificar la imagen del documento",
        categoria="PROCESAMIENTO",
        descripcion_tecnica="Fallo en conversión Base64 a imagen"
    )
    
    ERROR_MODELO_ML = ErrorDefinition(
        codigo="PROC002",
        mensaje="Error en el modelo de detección de firmas",
        categoria="PROCESAMIENTO",
        descripcion_tecnica="Excepción durante inferencia YOLO"
    )
    
    ERROR_CONVERSION_PDF = ErrorDefinition(
        codigo="PROC003",
        mensaje="Error al convertir el PDF a imágenes",
        categoria="PROCESAMIENTO",
        descripcion_tecnica="Fallo en pdf2image o poppler"
    )
    
    TIMEOUT_PROCESAMIENTO = ErrorDefinition(
        codigo="PROC004",
        mensaje="El procesamiento del documento excedió el tiempo límite",
        categoria="PROCESAMIENTO",
        descripcion_tecnica="Timeout durante detección o procesamiento"
    )
    
    # ========== ERRORES DE NEGOCIO (NEG) ==========
    
    SIN_FIRMAS_DETECTADAS = ErrorDefinition(
        codigo="NEG001",
        mensaje="No se detectaron firmas en el documento",
        categoria="NEGOCIO",
        descripcion_tecnica="Confianza por debajo del umbral o sin detecciones"
    )
    
    # ========== ERRORES DE SISTEMA (SYS) ==========
    
    ERROR_CACHE = ErrorDefinition(
        codigo="SYS001",
        mensaje="Error al acceder al sistema de caché",
        categoria="SISTEMA",
        descripcion_tecnica="Fallo en Redis u otra capa de caché"
    )
    
    ERROR_TELEMETRIA = ErrorDefinition(
        codigo="SYS002",
        mensaje="Error en el sistema de telemetría",
        categoria="SISTEMA",
        descripcion_tecnica="Fallo en OpenTelemetry"
    )
    
    ERROR_DESCONOCIDO = ErrorDefinition(
        codigo="SYS999",
        mensaje="Error interno del servidor",
        categoria="SISTEMA",
        descripcion_tecnica="Error no categorizado"
    )
    
    # ========== MÉTODOS DE UTILIDAD ==========
    
    @classmethod
    def generar_info_adicional(
        cls, 
        error_def: ErrorDefinition, 
        **kwargs
    ) -> str:
        """
        Genera un mensaje de informacion adicional dinamico.

        Args:
            error_def (ErrorDefinition): Definicion del error.
            **kwargs: Variables para interpolar en el mensaje.

        Returns:
            str: Mensaje formateado con informacion adicional.

        Example:
            >>> ErrorCatalog.generar_info_adicional(
            ...     ErrorCatalog.DOCUMENTO_EXCEDE_PAGINAS,
            ...     int_paginas_reales=150,
            ...     max_paginas=100
            ... )
            "Documento tiene 150 paginas, maximo permitido: 100"
        """
        if not kwargs:
            return error_def.descripcion_tecnica or error_def.mensaje

        # Construir mensaje dinamico segun el error
        if error_def == cls.DOCUMENTO_EXCEDE_PAGINAS:
            return (f"Documento tiene {kwargs.get('int_paginas_reales', 'N/A')} páginas, "
                   f"máximo permitido: {kwargs.get('max_paginas', 'N/A')}")

        elif error_def == cls.PAGINAS_INVALIDAS:
            return (f"Páginas especificadas: {kwargs.get('str_paginas', 'N/A')}, "
                   f"páginas disponibles: {kwargs.get('int_total_paginas', 'N/A')}")

        elif error_def == cls.TIMEOUT_PROCESAMIENTO:
            return (f"Tiempo de procesamiento: {kwargs.get('tiempo_transcurrido', 'N/A')}s, "
                   f"limite: {kwargs.get('timeout_limite', 'N/A')}s")

        # Por defecto, concatenar los kwargs
        str_info = ", ".join([f"{k}={v}" for k, v in kwargs.items()])
        return f"{error_def.descripcion_tecnica}. Detalles: {str_info}"
