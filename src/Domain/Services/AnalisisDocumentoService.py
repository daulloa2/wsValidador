from __future__ import annotations
from typing import List, Optional, Dict, Any, Tuple
from datetime import datetime
from pathlib import Path
import logging

from src.Domain.Entities.DocumentoIA import DocumentoIA, EstadoDocumentoIA, TipoDocumento
from src.Domain.Entities.DeteccionFirma import DeteccionFirma
from src.Domain.Entities.ResultadoAnalisis import ResultadoAnalisis
from src.Domain.Services.DeteccionFirmasService import ServicioDeteccionFirmas
from src.Domain.Exceptions import ErrorAnalisisDocumento, ErrorDocumentoInvalido, ErrorValidacion
from src.Domain.Constants import ConstantesValidacion, ConstantesModelo, MensajesValidacion
from src.Domain.Ports.IConfigService import IConfigService
from src.Domain.Ports.IFileManager import IFileManager
from src.Domain.Ports.CryptographyPort import ICryptographyService
from src.Domain.Ports.IFontProvider import IFontProvider


class ServicioAnalisisDocumento:
    """Servicio orquestador del flujo completo de analisis de documentos.

    Responsabilidades:
    - Coordinar pipeline completo: validacion -> deteccion -> procesamiento
    - Gestionar estados del documento durante el analisis
    - Agregar metadatos y metricas de calidad
    - Finalizar analisis y generar resultado consolidado
    """

    def __init__(
        self, 
        deteccion_firmas_service: ServicioDeteccionFirmas,
        config_service: IConfigService,
        file_manager: Optional[IFileManager] = None,
        crypto_service: Optional[ICryptographyService] = None,
        font_provider: Optional[IFontProvider] = None
    ):
        """Inicializa servicio con dependencias necesarias.

        Args:
            deteccion_firmas_service: Servicio de deteccion de firmas
            config_service: Puerto de configuración del sistema
            file_manager: Puerto de gestión de archivos (context managers para PDFs)
            crypto_service: Puerto de cifrado/descifrado (AES)
            font_provider: Puerto de fuentes tipográficas cacheadas
        """
        if not deteccion_firmas_service:
            raise ErrorValidacion("El servicio de deteccion de firmas no puede ser None")
        
        if not config_service:
            raise ErrorValidacion("El servicio de configuración no puede ser None")

        self.deteccion_firmas_service = deteccion_firmas_service
        self._config_service = config_service
        self._file_manager = file_manager
        self._crypto_service = crypto_service
        self._font_provider = font_provider
        self._logger = logging.getLogger(__name__)
        self.obj_configuracion = None  # Se inyectará en DIContainer si es necesario

    def add_inicializar_analisis(
        self,
        documento: DocumentoIA,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> DocumentoIA:
        """Inicializa el proceso de analisis de un documento.

        Args:
            documento (DocumentoIA): Documento a analizar.
            dic_configuracion (Dict[str, Any], opcional): Configuracion especifica para el analisis.

        Returns:
            DocumentoIA: Documento con analisis inicializado.
        """
        if not documento:
            raise ErrorValidacion("El documento no puede ser None")

        self._validar_documento_para_analisis(documento)

        if dic_configuracion:
            self._aplicar_configuracion_analisis(documento, dic_configuracion)

        documento.add_iniciar_analisis()

        self._logger.debug(
            f"Analisis inicializado para documento {documento.str_nombre_archivo}",
            extra={
                "str_id_documento": documento.str_id,
                "str_nombre_archivo": documento.str_nombre_archivo,
                "str_tipo_documento": documento.str_tipo_documento.value,
                "flt_umbral_confianza": documento.flt_umbral_confianza
            }
        )

        return documento

    def add_procesar_resultados_deteccion(
        self,
        documento: DocumentoIA,
        lst_detecciones_raw: List[Dict[str, Any]],
        str_modelo_usado: str,
        str_version_modelo: str = ConstantesModelo.STR_VERSION_MODELO_PREDETERMINADA,
        dic_metadatos_imagen: Optional[Dict[str, Any]] = None
    ) -> ResultadoAnalisis:
        """Procesa los resultados de deteccion del modelo de IA.

        Args:
            documento (DocumentoIA): Documento analizado.
            lst_detecciones_raw (List[Dict[str, Any]]): Detecciones crudas del modelo.
            str_modelo_usado (str): Nombre del modelo utilizado.
            str_version_modelo (str, opcional): Version del modelo.
            dic_metadatos_imagen (Dict[str, Any], opcional): Metadatos de la imagen procesada.

        Returns:
            ResultadoAnalisis: Resultado completo del analisis.
        """
        if not documento:
            raise ErrorValidacion(MensajesValidacion.MSG_DOCUMENTO_NONE)

        if not str_modelo_usado or not str_modelo_usado.strip():
            raise ErrorValidacion(MensajesValidacion.MSG_MODELO_VACIO)

        # Crear resultado de análisis
        resultado = self.deteccion_firmas_service.add_crear_resultado_analisis(
            documento, str_modelo_usado, str_version_modelo
        )

        # Aplicar metadatos de imagen si están disponibles
        if dic_metadatos_imagen:
            self._aplicar_metadatos_imagen(resultado, dic_metadatos_imagen)

        # Procesar detecciones
        lst_detecciones_procesadas = self.deteccion_firmas_service.add_procesar_detecciones_raw(
            lst_detecciones_raw or [], documento, str_modelo_usado, str_version_modelo
        )

        # Aplicar pipeline de filtrado
        lst_detecciones_filtradas = self._aplicar_pipeline_filtrado(
            lst_detecciones_procesadas, documento
        )

        # Agregar detecciones al resultado
        resultado.add_detecciones_lote(lst_detecciones_filtradas)
        resultado.add_finalizar_analisis(bln_exitoso=True)

        self._logger.info(
            f"Análisis completado para {documento.str_nombre_archivo}",
            extra={
                "str_id_documento": documento.str_id,
                "int_detecciones_raw": len(lst_detecciones_raw) if lst_detecciones_raw else 0,
                "int_detecciones_procesadas": len(lst_detecciones_procesadas),
                "int_detecciones_finales": len(lst_detecciones_filtradas),
                "flt_tiempo_procesamiento": resultado.flt_tiempo_procesamiento_segundos
            }
        )

        return resultado

    def add_finalizar_analisis_documento(
        self,
        documento: DocumentoIA,
        resultado: ResultadoAnalisis,
        str_ruta_imagen_resultado: str = ""
    ) -> DocumentoIA:
        """Finaliza el análisis del documento actualizando su estado.

        Args:
            documento (DocumentoIA): Documento analizado.
            resultado (ResultadoAnalisis): Resultado del análisis.
            str_ruta_imagen_resultado (str, opcional): Ruta de la imagen con detecciones.

        Returns:
            DocumentoIA: Documento con análisis completado.
        """
        if not documento or not resultado:
            raise ErrorValidacion(MensajesValidacion.MSG_DOCUMENTO_NONE)

        documento.add_completar_analisis(
            int_firmas_detectadas=resultado.int_detecciones_validas,
            flt_tiempo_procesamiento=resultado.flt_tiempo_procesamiento_segundos,
            str_ruta_resultado=str_ruta_imagen_resultado.strip() if str_ruta_imagen_resultado else ""
        )

        self._logger.info(
            f"Documento {documento.str_nombre_archivo} finalizado con {resultado.int_detecciones_validas} firmas",
            extra={
                "str_id_documento": documento.str_id,
                "int_firmas_detectadas": resultado.int_detecciones_validas,
                "flt_tiempo_total": documento.get_duracion_analisis_segundos()
            }
        )

        return documento

    def add_manejar_error_analisis(
        self,
        documento: DocumentoIA,
        str_mensaje_error: str,
        exc_exception: Optional[Exception] = None
    ) -> DocumentoIA:
        """Maneja errores durante el análisis del documento.

        Args:
            documento (DocumentoIA): Documento con error.
            str_mensaje_error (str): Descripción del error.
            exc_exception (Exception, opcional): Excepción original si está disponible.

        Returns:
            DocumentoIA: Documento marcado con error.
        """
        if not documento:
            raise ErrorValidacion(MensajesValidacion.MSG_DOCUMENTO_NONE)

        if not str_mensaje_error or not str_mensaje_error.strip():
            raise ErrorValidacion(MensajesValidacion.MSG_MENSAJE_ERROR_VACIO)

        documento.add_marcar_error(str_mensaje_error.strip())

        self._logger.error(
            f"Error en análisis de {documento.str_nombre_archivo}: {str_mensaje_error}",
            extra={
                "str_id_documento": documento.str_id,
                "str_mensaje_error": str_mensaje_error,
                "str_exception": str(exc_exception) if exc_exception else None
            },
            exc_info=exc_exception is not None
        )

        return documento

    def get_validar_requisitos_analisis(
        self,
        documento: DocumentoIA
    ) -> Tuple[bool, List[str]]:
        """Valida si un documento cumple los requisitos para análisis.

        Args:
            documento (DocumentoIA): Documento a validar.

        Returns:
            Tuple[bool, List[str]]: Tupla con resultado de validación y lista de problemas encontrados.
        """
        if not documento:
            return False, ["El documento no puede ser None"]

        lst_problemas = []

        if documento.str_estado == EstadoDocumentoIA.ERROR:
            lst_problemas.append("El documento tiene errores previos")

        if documento.str_estado == EstadoDocumentoIA.EN_PROCESO:
            lst_problemas.append("El documento ya está siendo procesado")

        if not documento.str_ruta_archivo or not documento.str_ruta_archivo.strip():
            lst_problemas.append("Ruta del archivo no especificada")

        if documento.int_tamanio_bytes <= 0:
            lst_problemas.append("Tamaño del archivo inválido")

        if documento.str_tipo_documento not in [TipoDocumento.PDF, TipoDocumento.IMAGEN]:
            lst_problemas.append(f"Tipo de documento no soportado: {documento.str_tipo_documento}")

        if not (ConstantesValidacion.FLT_CONFIANZA_MINIMA <= documento.flt_umbral_confianza <= ConstantesValidacion.FLT_CONFIANZA_MAXIMA):
            lst_problemas.append(MensajesValidacion.MSG_UMBRAL_INVALIDO)

        bln_es_valido = len(lst_problemas) == 0

        self._logger.debug(
            f"Validación de requisitos: {'VÁLIDO' if bln_es_valido else 'INVÁLIDO'}",
            extra={
                "str_id_documento": documento.str_id,
                "bln_es_valido": bln_es_valido,
                "int_problemas": len(lst_problemas),
                "lst_problemas": lst_problemas
            }
        )

        return bln_es_valido, lst_problemas

    def _validar_documento_para_analisis(self, documento: DocumentoIA) -> None:
        """Valida que el documento sea apto para análisis.

        Args:
            documento (DocumentoIA): Documento a validar.
        """
        bln_es_valido, lst_problemas = self.get_validar_requisitos_analisis(documento)

        if not bln_es_valido:
            str_mensaje_error = f"Documento no válido para análisis: {'; '.join(lst_problemas)}"
            raise ErrorDocumentoInvalido(str_mensaje_error)

    def _aplicar_configuracion_analisis(
        self,
        documento: DocumentoIA,
        dic_configuracion: Dict[str, Any]
    ) -> None:
        """Aplica configuración adicional al documento.

        Args:
            documento (DocumentoIA): Documento a configurar.
            dic_configuracion (Dict[str, Any]): Configuración a aplicar.
        """
        if 'flt_umbral_confianza' in dic_configuracion:
            flt_umbral = dic_configuracion['flt_umbral_confianza']
            if ConstantesValidacion.FLT_CONFIANZA_MINIMA <= flt_umbral <= ConstantesValidacion.FLT_CONFIANZA_MAXIMA:
                documento.flt_umbral_confianza = flt_umbral

        if 'bln_detectar_firmas' in dic_configuracion:
            documento.bln_detectar_firmas = bool(dic_configuracion['bln_detectar_firmas'])

        if 'bln_extraer_texto' in dic_configuracion:
            documento.bln_extraer_texto = bool(dic_configuracion['bln_extraer_texto'])

        if 'bln_detectar_sellos' in dic_configuracion:
            documento.bln_detectar_sellos = bool(dic_configuracion['bln_detectar_sellos'])

    def _aplicar_metadatos_imagen(
        self,
        resultado: ResultadoAnalisis,
        dic_metadatos: Dict[str, Any]
    ) -> None:
        """Aplica metadatos de imagen al resultado del análisis.

        Args:
            resultado (ResultadoAnalisis): Resultado a actualizar.
            dic_metadatos (Dict[str, Any]): Metadatos de la imagen.
        """
        resultado.int_ancho_imagen = dic_metadatos.get('int_ancho', 0)
        resultado.int_alto_imagen = dic_metadatos.get('int_alto', 0)
        resultado.int_total_paginas = dic_metadatos.get('int_total_paginas', 1)
        resultado.int_pagina_analizada = dic_metadatos.get('int_pagina_analizada', 1)
        resultado.dic_metadatos = dic_metadatos.copy()

    def _aplicar_pipeline_filtrado(
        self,
        lst_detecciones: List[DeteccionFirma],
        documento: DocumentoIA
    ) -> List[DeteccionFirma]:
        """Aplica el pipeline completo de filtrado a las detecciones.

        Args:
            lst_detecciones (List[DeteccionFirma]): Detecciones a filtrar.
            documento (DocumentoIA): Documento de referencia.

        Returns:
            List[DeteccionFirma]: Lista de detecciones filtradas y validadas.
        """
        if not lst_detecciones:
            return []

        # Filtrar por confianza
        self._logger.debug(f"Filtrando {len(lst_detecciones)} detecciones con umbral: {documento.flt_umbral_confianza}")
        lst_detecciones_filtradas = self.deteccion_firmas_service.add_filtrar_detecciones_por_confianza(
            lst_detecciones, documento.flt_umbral_confianza
        )
        self._logger.debug(f"Después del filtro: {len(lst_detecciones_filtradas)} detecciones")

        # Eliminar superposiciones
        lst_detecciones_sin_superposicion = self.deteccion_firmas_service.add_eliminar_detecciones_superpuestas(
            lst_detecciones_filtradas, flt_umbral_iou=ConstantesValidacion.FLT_UMBRAL_IOU_PREDETERMINADO
        )

        # Validar calidad
        lst_detecciones_validadas, lst_advertencias = self.deteccion_firmas_service.add_validar_calidad_detecciones(
            lst_detecciones_sin_superposicion
        )

        if lst_advertencias:
            self._logger.debug(
                f"Advertencias en validación de calidad: {len(lst_advertencias)}",
                extra={
                    "str_id_documento": documento.str_id,
                    "lst_advertencias": lst_advertencias
                }
            )

        return lst_detecciones_validadas

    def _parse_page_range(self, parte: str, int_total_paginas: int) -> set:
        """Parsea un rango de páginas (ej: '1-3')."""
        lst_paginas = set()
        try:
            inicio, fin = parte.split('-')
            inicio = int(inicio.strip())
            fin = int(fin.strip())

            if inicio < 1 or fin > int_total_paginas or inicio > fin:
                self._logger.debug(f"Rango inválido ignorado: {parte}")
            else:
                lst_paginas.update(range(inicio, fin + 1))
        except ValueError:
            self._logger.debug(f"Formato de rango inválido ignorado: {parte}")
        return lst_paginas

    def _parse_single_page(self, parte: str, int_total_paginas: int) -> set:
        """Parsea un número de página individual."""
        lst_paginas = set()
        try:
            num_pagina = int(parte)
            if 1 <= num_pagina <= int_total_paginas:
                lst_paginas.add(num_pagina)
            else:
                self._logger.debug(f"Número de página fuera de rango ignorado: {num_pagina}")
        except ValueError:
            self._logger.debug(f"Formato de página inválido ignorado: {parte}")
        return lst_paginas

    def _parsear_paginas_solicitadas(self, str_paginas: str, int_total_paginas: int) -> List[int]:
        """
        Parsea el string de páginas solicitadas y retorna una lista de números de página.

        Args:
            str_paginas (str): String con formato '-1' (todas), '1' (una), '1-3' (rango), '1,3,5' (lista)
            int_total_paginas (int): Total de páginas disponibles

        Returns:
            List[int]: Lista de números de página (1-indexed) a procesar

        Examples:
            '-1' con 5 páginas -> [1, 2, 3, 4, 5]
            '1' -> [1]
            '1-3' -> [1, 2, 3]
            '1,3,5' -> [1, 3, 5]
            '1-2,5' -> [1, 2, 5]
        """
        if not str_paginas or str_paginas.strip() == '-1':
            return list(range(1, int_total_paginas + 1))

        lst_paginas = set()

        for parte in str_paginas.strip().split(','):
            parte = parte.strip()

            if '-' in parte and parte != '-1':
                lst_paginas.update(self._parse_page_range(parte, int_total_paginas))
            else:
                lst_paginas.update(self._parse_single_page(parte, int_total_paginas))

        lst_resultado = sorted(lst_paginas)

        if not lst_resultado:
            self._logger.debug("No se pudo parsear páginas, procesando todas")
            return list(range(1, int_total_paginas + 1))

        return lst_resultado

    def _generar_color_desde_firma_id(self, str_firma_id: str) -> tuple:
        """
        Genera un color RGB único y consistente basado en el firma_id.
        Sistema de asignación secuencial para evitar repeticiones.
        
        Args:
            str_firma_id: Identificador único de la firma
            
        Returns:
            Tuple (R, G, B) con valores 0-255
        """
        # Paleta de 20 colores TOTALMENTE OPUESTOS y fácilmente distinguibles
        # Colores primarios, secundarios y complementarios con máximo contraste
        colores_rgb = [
            (255, 0, 0),      # 1. ROJO puro
            (0, 255, 0),      # 2. VERDE puro (opuesto a rojo)
            (0, 0, 255),      # 3. AZUL puro
            (255, 255, 0),    # 4. AMARILLO puro (opuesto a azul)
            (255, 0, 255),    # 5. MAGENTA puro (opuesto a verde)
            (0, 255, 255),    # 6. CYAN puro (opuesto a rojo)
            (255, 128, 0),    # 7. NARANJA intenso
            (128, 0, 255),    # 8. VIOLETA intenso (opuesto a naranja)
            (0, 128, 255),    # 9. AZUL CIELO intenso
            (255, 0, 128),    # 10. ROSA FUCSIA intenso
            (128, 255, 0),    # 11. VERDE LIMA intenso
            (255, 165, 0),    # 12. NARANJA FUEGO
            (75, 0, 130),     # 13. ÍNDIGO oscuro
            (220, 20, 60),    # 14. CARMESÍ
            (34, 139, 34),    # 15. VERDE BOSQUE
            (30, 144, 255),   # 16. AZUL DODGER
            (255, 20, 147),   # 17. ROSA PROFUNDO
            (0, 206, 209),    # 18. TURQUESA OSCURO
            (255, 140, 0),    # 19. NARANJA OSCURO
            (148, 0, 211),    # 20. VIOLETA OSCURO
        ]
        
        # Sistema de seguimiento de colores asignados (persistente en la instancia)
        if not hasattr(self, '_color_map'):
            self._color_map = {}
            self._color_index = 0
        
        # Si ya asignamos color a este firma_id, retornar el mismo
        if str_firma_id in self._color_map:
            return self._color_map[str_firma_id]
        
        # Limitar tamaño del mapa para evitar crecimiento ilimitado
        if len(self._color_map) >= len(colores_rgb) * 5:
            self._color_map.clear()
            self._color_index = 0
        
        # Asignar nuevo color secuencialmente sin repetir
        color_asignado = colores_rgb[self._color_index % len(colores_rgb)]
        self._color_map[str_firma_id] = color_asignado
        self._color_index += 1
        
        return color_asignado

    def _cargar_fuente_cross_platform(self, font_size: int):
        """
        Carga una fuente TrueType de forma cross-platform.
        
        Args:
            font_size: Tamaño de la fuente en puntos
            
        Returns:
            ImageFont.FreeTypeFont: Fuente cargada o fuente por defecto si falla
        """
        from PIL import ImageFont
        import platform
        import os
        
        # Lista de fuentes a intentar según el sistema operativo
        fuentes_windows = [
            "arial.ttf",
            "C:\\Windows\\Fonts\\arial.ttf",
            "C:\\Windows\\Fonts\\calibri.ttf",
            "C:\\Windows\\Fonts\\tahoma.ttf",
            "C:\\Windows\\Fonts\\verdana.ttf",
            "C:\\Windows\\Fonts\\segoeui.ttf",
            os.path.join(os.environ.get('WINDIR', 'C:\\Windows'), 'Fonts', 'arial.ttf'),
            "arialbd.ttf"
        ]
        
        fuentes_linux = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
            "/usr/share/fonts/dejavu/DejaVuSans.ttf"
        ]
        
        fuentes_macos = [
            "/System/Library/Fonts/Helvetica.ttc",
            "/Library/Fonts/Arial.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf"
        ]
        
        # Detectar sistema operativo
        sistema = platform.system()
        if sistema == "Windows":
            lista_fuentes = fuentes_windows
        elif sistema == "Linux":
            lista_fuentes = fuentes_linux
        elif sistema == "Darwin":  # macOS
            lista_fuentes = fuentes_macos
        else:
            lista_fuentes = ["arial.ttf"] + fuentes_linux + fuentes_windows
        
        # Intentar cargar cada fuente en orden
        for ruta_fuente in lista_fuentes:
            try:
                fuente = ImageFont.truetype(ruta_fuente, font_size)
                self._logger.debug(
                    f"FUENTE TRUETYPE CARGADA: {ruta_fuente} | Tamaño={font_size}pt | Sistema={sistema}"
                )
                return fuente
            except Exception as e:
                self._logger.debug(f"Falló cargar {ruta_fuente}: {str(e)}")
                continue
        
        # Si ninguna funciona, usar fuente por defecto (tamaño ignorado en PIL < 10)
        self._logger.error(
            f"CRÍTICO: No se pudo cargar NINGUNA fuente TrueType en {sistema}. "
            f"Usando load_default() - EL TAMAÑO {font_size}pt SERÁ IGNORADO. "
            f"Intentadas: {lista_fuentes}"
        )
        return ImageFont.load_default()

    def _dibujar_deteccion_individual(
        self,
        draw: Any,
        deteccion: DeteccionFirma,
        int_grosor_bbox: int,
        int_tamanio_fuente: int,
        font: Any
    ) -> None:
        """Dibuja una detección individual con bbox y etiqueta."""
        # Generar color único por firma agrupada (firmas iguales = mismo color)
        # CRÍTICO: Usar str_firma_id si existe (después del agrupamiento), sino usar str_id
        str_id_para_color = getattr(deteccion, 'str_firma_id', deteccion.str_id)
        
        # DEBUG: Verificar valores de str_firma_id
        tiene_firma_id = hasattr(deteccion, 'str_firma_id')
        valor_firma_id = deteccion.str_firma_id if tiene_firma_id else "NO EXISTE"
        self._logger.debug(
            f"DIBUJANDO DETECCIÓN - Página: {deteccion.int_pagina} | "
            f"str_id: {deteccion.str_id[:12]}... | "
            f"tiene_str_firma_id: {tiene_firma_id} | "
            f"str_firma_id: {valor_firma_id[:12] if valor_firma_id != 'NO EXISTE' and valor_firma_id else valor_firma_id} | "
            f"str_id_para_color: {str_id_para_color[:12]}..."
        )
        
        color_bbox = self._generar_color_desde_firma_id(str_id_para_color)
        color_fondo_texto = (0, 0, 0)  # Negro para el fondo del texto (legibilidad)
        color_texto = (255, 215, 0)  # Dorado para el texto (máximo contraste sobre negro)
        
        # Dibujar rectángulo con color dinámico y grosor desde .env
        draw.rectangle(
            [deteccion.flt_x1, deteccion.flt_y1, deteccion.flt_x2, deteccion.flt_y2],
            outline=color_bbox,
            width=int_grosor_bbox
        )
        str_id_display = str_id_para_color if hasattr(deteccion, 'str_firma_id') and deteccion.str_firma_id else deteccion.str_id
        str_texto = f"ID:{str_id_display} | {deteccion.flt_confianza:.0%}"
        
        self._logger.debug(
            f"TEXTO GENERADO: '{str_texto}' | Color: {color_bbox} | Grosor: {int_grosor_bbox}px | Fuente: {int_tamanio_fuente}pt"
        )

        # Calcular posición del texto (arriba del bbox)
        flt_texto_x = deteccion.flt_x1
        int_offset_y = int_tamanio_fuente + 10
        flt_texto_y = max(0, deteccion.flt_y1 - int_offset_y)
        padding = 5
        
        if hasattr(font, 'getbbox'):
            # PIL >= 8.0.0: getbbox() retorna (left, top, right, bottom) relativo a (0, 0)
            bbox_fuente = font.getbbox(str_texto)
            ancho_texto_real = bbox_fuente[2] - bbox_fuente[0]
            alto_texto_real = bbox_fuente[3] - bbox_fuente[1]
            
            # Crear bbox ajustado al tamaño REAL del texto
            bbox_texto_extendido = [
                flt_texto_x - padding,
                flt_texto_y - padding,
                flt_texto_x + ancho_texto_real + padding,
                flt_texto_y + alto_texto_real + padding
            ]
            
            self._logger.debug(
                f"BBOX TEXTO (font.getbbox): Ancho={ancho_texto_real}px | Alto={alto_texto_real}px | "
                f"Texto='{str_texto}' | Fuente={int_tamanio_fuente}pt"
            )
        else:
            # Fallback para load_default() o PIL antiguo: estimación manual
            ancho_estimado = int(len(str_texto) * (int_tamanio_fuente * 0.6))
            alto_estimado = int(int_tamanio_fuente * 1.5)
            
            bbox_texto_extendido = [
                flt_texto_x - padding,
                flt_texto_y - padding,
                flt_texto_x + ancho_estimado + padding,
                flt_texto_y + alto_estimado + padding
            ]
            
            self._logger.debug(
                f"BBOX TEXTO (estimado): Ancho={ancho_estimado}px | Alto={alto_estimado}px | "
                f"Texto='{str_texto}' | Fuente={int_tamanio_fuente}pt (sin getbbox)"
            )
        # Fondo negro para la etiqueta (mejor legibilidad independiente del color del bbox)
        draw.rectangle(bbox_texto_extendido, fill=color_fondo_texto)

        # Dibujar texto con fuente configurada
        if font:
            draw.text((flt_texto_x, flt_texto_y), str_texto, fill=color_texto, font=font)
        else:
            draw.text((flt_texto_x, flt_texto_y), str_texto, fill=color_texto)

    def _dibujar_detecciones_en_imagen(
        self,
        imagen,
        lst_detecciones: List[DeteccionFirma],
        int_calidad: int = None
    ) -> str:
        """
        Dibuja las detecciones en una imagen y la retorna en base64 con configuracion del .env.
        
        CAMBIOS IMPLEMENTADOS:
        - Usa IMAGEN_MAX_WIDTH del .env (antes hardcodeado a 800)
        - Usa IMAGEN_OUTPUT_FORMAT del .env (antes hardcodeado a JPEG)
        - Usa IMAGEN_OPTIMIZE del .env (antes hardcodeado a True)
        - Usa IMAGEN_JPEG_QUALITY del .env como default
        - Aplica cifrado AES si IMAGEN_ENCRYPT_ENABLED=true
        - Usa FontCacheService para cachear fuentes (evita recargar en cada request)

        Args:
            imagen: Imagen PIL donde dibujar
            lst_detecciones: Lista de detecciones a dibujar
            int_calidad: Calidad JPEG (1-100). Si es None, usa IMAGEN_JPEG_QUALITY del .env

        Returns:
            String base64 de la imagen con detecciones dibujadas (cifrado si esta habilitado)
        """
        from PIL import Image, ImageDraw, ImageFont
        import base64
        from io import BytesIO

        # OBTENER CONFIGURACIÓN DEL .ENV
        int_calidad = int_calidad or self.obj_configuracion.obj_infraestructura.int_imagen_jpeg_quality
        int_max_width = self.obj_configuracion.obj_infraestructura.int_imagen_max_width
        str_formato = self.obj_configuracion.obj_infraestructura.str_imagen_output_format.upper()
        bln_cifrado_habilitado = self.obj_configuracion.obj_infraestructura.bln_imagen_encrypt_enabled
        
        # Configuración de visualización desde .env
        int_grosor_bbox = self.obj_configuracion.obj_ia.int_grosor_bbox
        int_tamanio_fuente = self.obj_configuracion.obj_ia.int_tamanio_fuente
        
        # Crear copia para no modificar original
        imagen_con_detecciones = imagen.copy()
        
        # ========================================================================
        # PASO 1: REDIMENSIONAR PRIMERO (antes de dibujar)
        # Así el texto de 24pt será visible en la imagen final de 800px
        # ========================================================================
        flt_ratio = 1.0  # Por defecto sin escala
        if imagen_con_detecciones.width > int_max_width:
            flt_ratio = int_max_width / imagen_con_detecciones.width
            int_new_width = int_max_width
            int_new_height = int(imagen_con_detecciones.height * flt_ratio)
            
            imagen_con_detecciones = imagen_con_detecciones.resize(
                (int_new_width, int_new_height),
                resample=Image.BILINEAR
            )
        
        # ========================================================================
        # PASO 2: DIBUJAR DESPUÉS DEL REDIMENSIONAMIENTO
        # El texto mantendrá su tamaño de 24pt en la imagen redimensionada
        # ========================================================================
        draw = ImageDraw.Draw(imagen_con_detecciones)
        
        # Cargar fuente desde caché
        font = self._font_provider.get_font(int_tamanio_fuente)

        # Dibujar cada detección con coordenadas escaladas
        for deteccion in lst_detecciones:
            # CRÍTICO: Escalar coordenadas según el ratio de redimensionamiento
            # Copiar TODOS los campos para evitar error de validación
            deteccion_escalada = DeteccionFirma(
                str_id=deteccion.str_id,
                str_id_documento=deteccion.str_id_documento,
                flt_x1=deteccion.flt_x1 * flt_ratio,
                flt_y1=deteccion.flt_y1 * flt_ratio,
                flt_x2=deteccion.flt_x2 * flt_ratio,
                flt_y2=deteccion.flt_y2 * flt_ratio,
                flt_confianza=deteccion.flt_confianza,
                int_pagina=deteccion.int_pagina,
                int_clase_detectada=deteccion.int_clase_detectada,
                str_nombre_clase=deteccion.str_nombre_clase,
                str_modelo_usado=deteccion.str_modelo_usado,
                str_version_modelo=deteccion.str_version_modelo
            )
            
            # Propagar str_firma_id si existe (para agrupación de firmas)
            if hasattr(deteccion, 'str_firma_id') and deteccion.str_firma_id:
                deteccion_escalada.str_firma_id = deteccion.str_firma_id
            
            self._dibujar_deteccion_individual(
                draw, deteccion_escalada, int_grosor_bbox, int_tamanio_fuente, font
            )

        # CONVERTIR A BASE64 usando configuración del .env
        buffer = BytesIO()
        
        # Convertir formato si es necesario
        if str_formato == 'JPEG' and imagen_con_detecciones.mode not in ('RGB', 'L'):
            img_original = imagen_con_detecciones
            imagen_con_detecciones = imagen_con_detecciones.convert('RGB')
            img_original.close()
        
        # OPTIMIZACIÓN: Reducir calidad para preview y eliminar optimize costoso
        int_calidad_optimizada = min(int_calidad, 75)  # Max 75% para preview
        try:
            imagen_con_detecciones.save(
                buffer, 
                format=str_formato,
                quality=int_calidad_optimizada,
                optimize=False  # optimize=True es muy costoso
            )
            buffer.seek(0)

            str_base64_resultado = base64.b64encode(buffer.getvalue()).decode('utf-8')
        finally:
            buffer.close()
            imagen_con_detecciones.close()
        
        # CIFRAR SI ESTÁ HABILITADO EN EL .ENV
        if bln_cifrado_habilitado:
            try:
                str_encryption_key = self.obj_configuracion.obj_infraestructura.str_imagen_encryption_key
                
                str_base64_resultado = self._crypto_service.encrypt(
                    str_base64_resultado, 
                    str_encryption_key
                )
                
                self._logger.debug(
                    "Imagen cifrada: %d chars -> %d chars",
                    len(str_base64_resultado), len(str_base64_resultado)
                )
            except Exception as e:
                self._logger.warning(
                    "Error cifrando imagen base64: %s. Retornando sin cifrar.", e
                )
                # Continuar sin cifrado en caso de error
        
        return str_base64_resultado

    def _validate_input_params(
        self,
        str_documento_base64: str,
        str_tipo_documento: str
    ) -> None:
        """Valida los parámetros de entrada."""
        if not str_documento_base64 or not str_documento_base64.strip():
            raise ErrorDocumentoInvalido("El documento base64 no puede estar vacío")

        if not str_tipo_documento or not str_tipo_documento.strip():
            raise ErrorDocumentoInvalido("El tipo de documento no puede estar vacío")

    def _get_validated_confidence_threshold(self, flt_umbral_confianza: float) -> float:
        """Obtiene y valida el umbral de confianza."""
        from src.Domain.Services.ValidacionService import ServicioValidacion
        flt_umbral = ServicioValidacion.validar_umbral_confianza(
            flt_umbral_confianza, "umbral de confianza"
        )
        return flt_umbral if flt_umbral is not None else 0.25

    def _create_temp_document_entity(
        self,
        str_documento_base64: str,
        str_tipo_documento: str,
        flt_umbral_confianza: float
    ) -> DocumentoIA:
        """Crea la entidad de documento temporal."""
        from src.Domain.ValueObjects.IdentificadorDocumento import IdentificadorDocumento
        str_id_documento = str(IdentificadorDocumento.add_generar_nuevo())

        return DocumentoIA(
            str_id=str_id_documento,
            str_nombre_archivo=f"documento_{str_id_documento[:8]}.{str_tipo_documento.lower()}",
            str_ruta_archivo="temp_base64",
            str_tipo_documento=TipoDocumento.IMAGEN if str_tipo_documento.upper() in ['JPEG', 'JPG', 'PNG'] else TipoDocumento.PDF,
            int_tamanio_bytes=len(str_documento_base64.encode()),
            flt_umbral_confianza=flt_umbral_confianza,
            bln_detectar_firmas=True
        )

    def _decode_and_validate_document(self, str_documento_base64: str) -> bytes:
        """Decodifica y valida el documento base64."""
        import base64
        bytes_documento = base64.b64decode(str_documento_base64)

        if not bytes_documento or len(bytes_documento) == 0:
            raise ErrorDocumentoInvalido("El documento base64 decodificado está vacío")

        self._logger.debug(f"Documento decodificado: {len(bytes_documento)} bytes")
        return bytes_documento

    def _save_pdf_to_temp_file(self, bytes_documento: bytes):
        """Guarda PDF en archivo temporal con context manager (limpieza automática).
        
        IMPORTANTE: Este método ahora retorna un context manager.
        Uso: with self._save_pdf_to_temp_file(bytes) as pdf_path: ...
        """
        return self._file_manager.create_temp_pdf(bytes_documento, prefix="analisis_")

    def _convert_pdf_to_images(self, str_ruta_temp: str) -> Tuple[List[Tuple[Any, int]], int]:
        """Convierte PDF a imágenes usando PyMuPDF (optimizado con cierre garantizado)."""
        from PIL import Image
        self._logger.debug("Convirtiendo PDF a imágenes con PyMuPDF...")

        try:
            import fitz  # PyMuPDF
            
            with self._file_manager.managed_fitz_document(str_ruta_temp) as doc:
                if len(doc) == 0:
                    raise ErrorDocumentoInvalido("El PDF no contiene páginas")

                int_total_paginas = len(doc)
                self._logger.debug(f"PDF tiene {int_total_paginas} página(s)")

                if not self.obj_configuracion or not hasattr(self.obj_configuracion, 'obj_ia'):
                    raise ValueError("Configuración IA no disponible. Verifique PDF_DPI en .env")
                
                pdf_dpi = self.obj_configuracion.obj_ia.int_pdf_dpi
                if pdf_dpi is None or pdf_dpi < 72:
                    raise ValueError(f"PDF_DPI inválido ({pdf_dpi}). Configure PDF_DPI en .env (ejemplo: PDF_DPI=300)")
                
                scale_factor = pdf_dpi / 72.0  # 72 es el DPI base de PDF
                mat = fitz.Matrix(scale_factor, scale_factor)
                
                self._logger.debug("PDF DPI: %d (PDF_DPI .env), scale: %.2fx", pdf_dpi, scale_factor)

                lst_imagenes_con_pagina = []
                for int_num_pagina in range(int_total_paginas):
                    page = doc[int_num_pagina]
                    pix = page.get_pixmap(matrix=mat, alpha=False)  # alpha=False ahorra memoria

                    # OPTIMIZACIÓN: Image.frombytes es más rápido sin .convert() redundante
                    imagen = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    lst_imagenes_con_pagina.append((imagen, int_num_pagina + 1))

                    self._logger.debug(f"PDF página {int_num_pagina + 1}: {imagen.size[0]}x{imagen.size[1]}px @ {pdf_dpi} DPI")

                # doc.close() se llama automáticamente al salir del context manager
                return lst_imagenes_con_pagina, int_total_paginas

        except ImportError:
            raise ErrorDocumentoInvalido("PyMuPDF no está instalado. Instale con: pip install pymupdf")
        except Exception as e:
            raise ErrorDocumentoInvalido(f"Error al convertir PDF: {str(e)}")

    def _load_image_from_bytes(self, bytes_documento: bytes, _str_tipo_documento: str) -> Tuple[List[Tuple[Any, int]], int]:
        """Carga imagen desde bytes directamente en memoria (sin archivos temporales)."""
        from PIL import Image
        import io

        self._logger.debug("Cargando imagen desde memoria...")

        try:
            bytes_buffer = io.BytesIO(bytes_documento)
            imagen_raw = Image.open(bytes_buffer)
            imagen = imagen_raw.convert('RGB')
            if imagen_raw is not imagen:
                imagen_raw.close()
            bytes_buffer.close()
            self._logger.debug(
                f"Imagen cargada desde memoria: {imagen.size[0]}x{imagen.size[1]} "
                f"({len(bytes_documento) / 1024:.1f} KB)"
            )
            return [(imagen, 1)], 1
            
        except Exception as ex:
            self._logger.error(f"Error cargando imagen desde bytes: {str(ex)}")
            raise ErrorDocumentoInvalido(f"Error al cargar imagen: {str(ex)}")

    def _convert_document_to_images(
        self,
        bytes_documento: bytes,
        str_tipo_documento: str
    ) -> Tuple[List[Tuple[Any, int]], int]:
        """Convierte documento a imágenes según el tipo.
        """
        if str_tipo_documento.upper() in ['PDF']:
            # Usar context manager para PDF temporal con limpieza automática
            with self._save_pdf_to_temp_file(bytes_documento) as pdf_path:
                lst_imgs, total = self._convert_pdf_to_images(str(pdf_path))
                return lst_imgs, total
            # Archivo PDF eliminado automáticamente aquí
        else:
            return self._load_image_from_bytes(bytes_documento, str_tipo_documento)

    async def _process_page_detections(
        self,
        imagen: Any,
        int_num_pagina: int,
        documento: DocumentoIA,
        detector: Any
    ) -> Tuple[List[Any], int, int]:
        """Procesa las detecciones de una página usando PIL directo (sin I/O de disco)."""
        
        # OPTIMIZACIÓN CRÍTICA: Usar PIL directo en lugar de archivos temporales
        # Elimina el cuello de botella de I/O de disco (~1500ms ahorrados)
        lst_detecciones_raw = await detector.add_detectar_firmas_pil(
            pil_imagen=imagen,
            flt_umbral_confianza=documento.flt_umbral_confianza
        )

        self._logger.debug(f"Página {int_num_pagina}: {len(lst_detecciones_raw)} detecciones (PIL directo)")

        # Procesar detecciones
        lst_detecciones_pagina = self.deteccion_firmas_service.add_procesar_detecciones_raw(
            lst_detecciones_raw,
            documento,
            str_modelo_usado='detector_yolo_1cls',
            str_version_modelo=ConstantesModelo.STR_VERSION_MODELO_PREDETERMINADA
        )

        # Asignar número de página
        for deteccion in lst_detecciones_pagina:
            deteccion.int_pagina = int_num_pagina

        return lst_detecciones_pagina, imagen.size[0], imagen.size[1]

    def _create_temp_files_for_pages(
        self, 
        lst_imagenes_filtradas: List[Tuple[Any, int]], 
        lst_archivos_temporales: List[str]
    ) -> List[Tuple[Path, int, Tuple[int, int]]]:
        """
        Crea archivos temporales para todas las páginas de forma eficiente.
        GARANTIZA limpieza automática de memoria y archivos temporales.
        
        Args:
            lst_imagenes_filtradas: Lista de tuplas (imagen, numero_pagina)
            lst_archivos_temporales: Lista para rastrear archivos temporales creados
            
        Returns:
            Lista de tuplas (ruta_archivo, numero_pagina, dimensiones)
        """
        lst_rutas_y_paginas = []
        
        try:
            for imagen, int_num_pagina in lst_imagenes_filtradas:
                resultado = self._create_single_temp_file(
                    imagen, int_num_pagina, lst_archivos_temporales
                )
                lst_rutas_y_paginas.append(resultado)
                    
        except Exception as e:
            # Si hay cualquier error, limpiar todos los archivos creados hasta ahora
            self._cleanup_temp_files_emergency(lst_archivos_temporales)
            raise RuntimeError(f"Error crítico creando archivos temporales: {e}") from e
        
        return lst_rutas_y_paginas

    def _create_single_temp_file(
        self, 
        imagen: Any, 
        int_num_pagina: int, 
        lst_archivos_temporales: List[str]
    ) -> Tuple[Path, int, Tuple[int, int]]:
        """
        Crea un único archivo temporal para una página.
        
        Args:
            imagen: Imagen PIL a guardar
            int_num_pagina: Número de página
            lst_archivos_temporales: Lista para rastrear archivos temporales
            
        Returns:
            Tupla con (ruta_archivo, numero_pagina, dimensiones)
        """
        import tempfile
        import os
        from pathlib import Path
        
        temp_fd = None
        str_ruta_imagen_temp = None
        
        try:
            # Usar mkstemp para mayor control sobre la limpieza
            temp_fd, str_ruta_imagen_temp = tempfile.mkstemp(
                suffix=f"_page{int_num_pagina}.jpg",
                prefix="yolo_batch_detection_"
            )
            
            # Cerrar el file descriptor inmediatamente ya que PIL manejará el archivo
            os.close(temp_fd)
            temp_fd = None
            
            # Guardar imagen y registrar
            dimensiones = self._save_temp_image(
                imagen, str_ruta_imagen_temp, int_num_pagina, lst_archivos_temporales
            )
            
            return (Path(str_ruta_imagen_temp), int_num_pagina, dimensiones)
            
        except Exception as e:
            # Limpiar file descriptor si aún está abierto
            self._close_temp_file_descriptor(temp_fd)
            self._logger.error(f"Error creando archivo temporal para página {int_num_pagina}: {e}")
            raise

    def _save_temp_image(
        self, 
        imagen: Any, 
        str_ruta_imagen_temp: str, 
        int_num_pagina: int, 
        lst_archivos_temporales: List[str]
    ) -> Tuple[int, int]:
        """
        Guarda imagen en archivo temporal y registra la ruta.
        
        Args:
            imagen: Imagen PIL a guardar
            str_ruta_imagen_temp: Ruta del archivo temporal
            int_num_pagina: Número de página
            lst_archivos_temporales: Lista para rastrear archivos temporales
            
        Returns:
            Dimensiones de la imagen (ancho, alto)
        """
        import os
        
        try:
            imagen.save(str_ruta_imagen_temp, 'JPEG', quality=95, optimize=True)
            lst_archivos_temporales.append(str_ruta_imagen_temp)
            
            # Obtener dimensiones de la imagen
            dimensiones = imagen.size
            
            self._logger.debug(
                f"Imagen temporal página {int_num_pagina}: {str_ruta_imagen_temp} "
                f"({dimensiones[0]}x{dimensiones[1]}) - memoria gestionada"
            )
            
            return dimensiones
            
        except Exception as e:
            # Si falla al guardar, limpiar inmediatamente
            if os.path.exists(str_ruta_imagen_temp):
                try:
                    os.unlink(str_ruta_imagen_temp)
                except OSError:
                    pass
            raise e

    def _close_temp_file_descriptor(self, temp_fd: int) -> None:
        """
        Cierra un file descriptor de forma segura.
        
        Args:
            temp_fd: File descriptor a cerrar
        """
        import os
        
        if temp_fd is not None:
            try:
                os.close(temp_fd)
            except OSError:
                pass

    def _cleanup_temp_files_emergency(self, lst_archivos_temporales: List[str]) -> None:
        """
        Limpieza de emergencia de archivos temporales en caso de error.
        
        Args:
            lst_archivos_temporales: Lista de rutas de archivos a eliminar
        """
        import os
        
        for archivo_temp in lst_archivos_temporales:
            try:
                if os.path.exists(archivo_temp):
                    os.unlink(archivo_temp)
                    self._logger.debug(f"Archivo temporal eliminado en limpieza de emergencia: {archivo_temp}")
            except OSError as e:
                self._logger.debug(f"No se pudo eliminar archivo temporal en emergencia {archivo_temp}: {e}")

    def _cleanup_temp_files_safe(self, lst_archivos_temporales: List[str]) -> None:
        """
        Limpieza segura y completa de archivos temporales.
        
        Args:
            lst_archivos_temporales: Lista de rutas de archivos a eliminar
        """
        archivos_eliminados = 0
        archivos_fallidos = 0
        
        for archivo_temp in lst_archivos_temporales:
            resultado = self._delete_single_temp_file(archivo_temp)
            
            if resultado == "eliminado":
                archivos_eliminados += 1
            elif resultado == "fallido":
                archivos_fallidos += 1
        
        self._logger.debug(
            f"Limpieza de archivos temporales completada: "
            f"{archivos_eliminados} eliminados, {archivos_fallidos} fallos"
        )

    def _delete_single_temp_file(self, archivo_temp: str) -> str:
        """
        Intenta eliminar un único archivo temporal con reintentos.
        
        Args:
            archivo_temp: Ruta del archivo a eliminar
            
        Returns:
            Estado: "eliminado", "no_existe", o "fallido"
        """
        import os
        import time
        
        try:
            if not os.path.exists(archivo_temp):
                self._logger.debug(f"Archivo temporal ya no existe: {archivo_temp}")
                return "no_existe"
            
            # Intentar eliminar con retry simple
            max_intentos = 3
            for intento in range(max_intentos):
                try:
                    os.unlink(archivo_temp)
                    self._logger.debug(f"Archivo temporal eliminado: {archivo_temp}")
                    return "eliminado"
                except OSError as e:
                    if intento < max_intentos - 1:
                        time.sleep(0.1)  # Pequeña pausa antes de reintentar
                        continue
                    else:
                        self._logger.debug(f"No se pudo eliminar archivo temporal {archivo_temp}: {e}")
                        return "fallido"
                    
        except Exception as e:
            self._logger.error(f"Error inesperado limpiando archivo temporal {archivo_temp}: {e}")
            return "fallido"

    def _calculate_optimal_batch_size(self, num_paginas: int) -> int:
        """
        Calcula el tamaño de lote óptimo basado en número de páginas.
        Prioriza precisión sobre velocidad extrema.
        
        Args:
            num_paginas: Número total de páginas a procesar
            
        Returns:
            Tamaño de lote óptimo
        """
        if num_paginas == 1:
            return 1  # Una sola página, no necesita lotes
        elif num_paginas <= 3:
            return 2  # Lotes pequeños para PDFs cortos
        elif num_paginas <= 8:
            return 3  # Lotes medianos para PDFs normales
        else:
            return 4  # Lotes más grandes para PDFs extensos, pero controlados

    def _generate_detection_images(
        self,
        dic_detecciones_por_pagina: dict,
        lst_detecciones_validadas: list
    ) -> list:
        """Genera imágenes por cada página procesada.
        
        - Páginas CON detecciones: imagen con bounding boxes dibujados.
        - Páginas SIN detecciones: imagen original sin modificar.
        
        Esto permite contrastar visualmente si la IA validó correctamente.
        """
        lst_imagenes_con_detecciones = []

        # Lookup O(1) de detecciones por página
        from collections import defaultdict
        dic_detecciones_por_pag = defaultdict(list)
        for det in lst_detecciones_validadas:
            dic_detecciones_por_pag[det.int_pagina].append(det)

        int_calidad_deteccion = self.obj_configuracion.obj_infraestructura.int_deteccion_imagen_calidad

        for int_num_pagina in sorted(dic_detecciones_por_pagina.keys()):
            dic_pagina = dic_detecciones_por_pagina[int_num_pagina]
            imagen_original = dic_pagina['imagen']
            lst_detecciones_pagina_validadas = dic_detecciones_por_pag.get(int_num_pagina, [])

            if lst_detecciones_pagina_validadas:
                # Página con detecciones: dibujar bounding boxes
                str_imagen_base64 = self._dibujar_detecciones_en_imagen(
                    imagen_original,
                    lst_detecciones_pagina_validadas,
                    int_calidad=int_calidad_deteccion
                )
            else:
                # Página sin detecciones: imagen original sin modificar
                str_imagen_base64 = self._imagen_a_base64(
                    imagen_original,
                    int_calidad=int_calidad_deteccion
                )

            lst_imagenes_con_detecciones.append({
                'int_pagina': int_num_pagina,
                'int_num_detecciones': len(lst_detecciones_pagina_validadas),
                'str_imagen_base64': str_imagen_base64
            })

        self._logger.debug(
            "Imágenes generadas: %d páginas (%d con detecciones, %d sin detecciones)",
            len(lst_imagenes_con_detecciones),
            sum(1 for img in lst_imagenes_con_detecciones if img['int_num_detecciones'] > 0),
            sum(1 for img in lst_imagenes_con_detecciones if img['int_num_detecciones'] == 0)
        )
        return lst_imagenes_con_detecciones

    def _imagen_a_base64(
        self,
        imagen,
        int_calidad: int = None
    ) -> str:
        """Convierte imagen PIL a base64 sin dibujar detecciones.
        
        Aplica el mismo redimensionamiento, formato y cifrado que
        _dibujar_detecciones_en_imagen para consistencia visual.
        """
        from PIL import Image
        import base64
        from io import BytesIO

        int_calidad = int_calidad or self.obj_configuracion.obj_infraestructura.int_imagen_jpeg_quality
        int_max_width = self.obj_configuracion.obj_infraestructura.int_imagen_max_width
        str_formato = self.obj_configuracion.obj_infraestructura.str_imagen_output_format.upper()
        bln_cifrado_habilitado = self.obj_configuracion.obj_infraestructura.bln_imagen_encrypt_enabled

        imagen_copia = imagen.copy()

        # Redimensionar si excede ancho máximo (consistente con _dibujar_detecciones_en_imagen)
        if imagen_copia.width > int_max_width:
            flt_ratio = int_max_width / imagen_copia.width
            int_new_height = int(imagen_copia.height * flt_ratio)
            imagen_copia = imagen_copia.resize(
                (int_max_width, int_new_height),
                resample=Image.BILINEAR
            )

        buffer = BytesIO()
        if str_formato == 'JPEG' and imagen_copia.mode not in ('RGB', 'L'):
            imagen_copia = imagen_copia.convert('RGB')

        int_calidad_optimizada = min(int_calidad, 75)
        try:
            imagen_copia.save(
                buffer,
                format=str_formato,
                quality=int_calidad_optimizada,
                optimize=False
            )
            buffer.seek(0)
            str_base64_resultado = base64.b64encode(buffer.getvalue()).decode('utf-8')
        finally:
            buffer.close()
            imagen_copia.close()

        # Cifrar si está habilitado
        if bln_cifrado_habilitado:
            try:
                str_encryption_key = self.obj_configuracion.obj_infraestructura.str_imagen_encryption_key
                str_base64_resultado = self._crypto_service.encrypt(
                    str_base64_resultado,
                    str_encryption_key
                )
            except Exception as e:
                self._logger.warning("Error cifrando imagen sin detecciones: %s", e)

        return str_base64_resultado

    def _get_detector(self) -> Any:
        """Obtiene el detector de firmas inyectado vía constructor (fail-fast si es None)."""
        detector = self.deteccion_firmas_service.detector_firmas
        
        if detector is None:
            raise ErrorValidacion(
                "DetectorFirmas no está inyectado en ServicioDeteccionFirmas. "
                "Verifique la configuración de Dependency Injection en el Container."
            )
        
        return detector

    async def _process_all_pages(
        self,
        lst_imagenes_filtradas: list,
        documento: DocumentoIA,
        detector: Any
    ) -> Tuple[list, dict, int, int]:
        """
        Procesa todas las páginas usando batch processing optimizado.
        Mantiene la misma precisión pero mejora significativamente el rendimiento para PDFs multi-página.
        """
        import time
        
        num_paginas = len(lst_imagenes_filtradas)
        start_time = time.time()
        
        self._logger.debug(f"Iniciando procesamiento de {num_paginas} páginas con batch processing optimizado")
        
        # Si es solo una página, usar el método individual para máxima eficiencia
        if num_paginas == 1:
            return await self._process_single_page(
                lst_imagenes_filtradas, documento, detector, start_time
            )
        
        # Para múltiples páginas, usar batch processing optimizado
        return await self._process_multiple_pages_batch(
            lst_imagenes_filtradas, documento, detector, start_time
        )

    async def _process_single_page(
        self,
        lst_imagenes_filtradas: list,
        documento: DocumentoIA,
        detector: Any,
        start_time: float
    ) -> Tuple[list, dict, int, int]:
        """Procesa una única página con máxima eficiencia."""
        import time
        
        imagen, int_num_pagina = lst_imagenes_filtradas[0]
        lst_detecciones_pagina, ancho, alto = await self._process_page_detections(
            imagen, int_num_pagina, documento, detector
        )
        
        dic_detecciones_por_pagina = {
            int_num_pagina: {
                'imagen': imagen,
                'detecciones': lst_detecciones_pagina  # Sin .copy() para mejor performance
            }
        }
        
        self._logger.debug(f"Página única procesada en {time.time() - start_time:.2f}s")
        return lst_detecciones_pagina, dic_detecciones_por_pagina, ancho, alto

    async def _process_multiple_pages_batch(
        self,
        lst_imagenes_filtradas: list,
        documento: DocumentoIA,
        detector: Any,
        start_time: float
    ) -> Tuple[list, dict, int, int]:
        """Procesa múltiples páginas usando PIL directo (sin archivos temporales)."""
        import time
        
        num_paginas = len(lst_imagenes_filtradas)
        lst_todas_detecciones = []
        dic_detecciones_por_pagina = {}
        int_max_ancho = 0
        int_max_alto = 0
        
        # OPTIMIZACIÓN: Procesar secuencialmente con PIL directo (más rápido que archivos + batch)
        for imagen, int_num_pagina in lst_imagenes_filtradas:
            lst_detecciones_pagina, ancho, alto = await self._process_page_detections(
                imagen, int_num_pagina, documento, detector
            )
            
            dic_detecciones_por_pagina[int_num_pagina] = {
                'imagen': imagen,
                'detecciones': lst_detecciones_pagina  # Sin .copy() para mejor performance
            }
            lst_todas_detecciones.extend(lst_detecciones_pagina)
            
            int_max_ancho = max(int_max_ancho, ancho)
            int_max_alto = max(int_max_alto, alto)
        
        total_time = time.time() - start_time
        
        self._logger.debug(
            f"Procesamiento completado: {num_paginas} páginas en {total_time:.2f}s - "
            f"Promedio: {total_time/num_paginas:.2f}s/página"
        )
        
        return lst_todas_detecciones, dic_detecciones_por_pagina, int_max_ancho, int_max_alto

    async def _process_batch(
        self,
        batch: list,
        lst_imagenes_filtradas: list,
        documento: DocumentoIA,
        detector: Any
    ) -> list:
        """Procesa un batch de páginas y retorna los resultados."""
        batch_rutas = [ruta for ruta, _, _ in batch]
        
        # Usar el método de batch existente que ya tiene asyncio.gather()
        lst_resultados_batch = await detector.add_procesar_lote_imagenes(
            batch_rutas,
            documento.flt_umbral_confianza,
            {'preserve_precision': True}  # Flag para máxima precisión
        )
        
        # Procesar resultados del batch
        resultados = []
        for j, (ruta, int_num_pagina, dimensiones) in enumerate(batch):
            lst_detecciones_raw = lst_resultados_batch[j] if j < len(lst_resultados_batch) else []
            
            self._logger.debug(f"Página {int_num_pagina}: {len(lst_detecciones_raw)} detecciones raw (batch)")
            
            # Procesar detecciones manteniendo la misma lógica que antes
            lst_detecciones_pagina = self.deteccion_firmas_service.add_procesar_detecciones_raw(
                lst_detecciones_raw,
                documento,
                str_modelo_usado='detector_yolo_1cls',
                str_version_modelo=ConstantesModelo.STR_VERSION_MODELO_PREDETERMINADA
            )
            
            # Asignar número de página
            for deteccion in lst_detecciones_pagina:
                deteccion.int_pagina = int_num_pagina
            
            # Obtener imagen original para mantener compatibilidad
            imagen_original = None
            for img, num_pag in lst_imagenes_filtradas:
                if num_pag == int_num_pagina:
                    imagen_original = img
                    break
            
            resultados.append((lst_detecciones_pagina, int_num_pagina, imagen_original, dimensiones))
        
        return resultados

    def _update_analysis_result(
        self,
        resultado: ResultadoAnalisis,
        int_max_ancho: int,
        int_max_alto: int,
        int_total_paginas: int,
        lst_detecciones_validadas: list
    ) -> None:
        """Actualiza el resultado del análisis con las detecciones y dimensiones."""
        resultado.int_ancho_imagen = int_max_ancho
        resultado.int_alto_imagen = int_max_alto
        resultado.int_total_paginas = int_total_paginas
        resultado.lst_detecciones = lst_detecciones_validadas
        resultado.add_finalizar_analisis(bln_exitoso=True)

    def _process_signature_grouping(
        self,
        resultado: ResultadoAnalisis,
        lst_detecciones_validadas: List[DeteccionFirma],
        bln_contar_firmas_distintas: bool,
        flt_umbral_similitud_firmas: float
    ) -> None:
        """
        Agrupa las firmas detectadas por similitud si está habilitado.

        Args:
            resultado (ResultadoAnalisis): Resultado del análisis a actualizar
            lst_detecciones_validadas (List[DeteccionFirma]): Lista de detecciones validadas
            bln_contar_firmas_distintas (bool): Si se debe agrupar firmas
            flt_umbral_similitud_firmas (float): Umbral de similitud para agrupar
        """
        if not bln_contar_firmas_distintas:
            self._logger.debug("Agrupación de firmas deshabilitada por configuración")
            return

        if not lst_detecciones_validadas:
            self._logger.debug("No hay detecciones para agrupar")
            return

        try:
            self._logger.debug(
                f"Agrupando {len(lst_detecciones_validadas)} detecciones con umbral {flt_umbral_similitud_firmas}"
            )

            dic_firmas_distintas = self.deteccion_firmas_service.add_agrupar_firmas_distintas(
                lst_detecciones=lst_detecciones_validadas,
                flt_umbral_similitud=flt_umbral_similitud_firmas
            )

            resultado.add_firmas_agrupadas(dic_firmas_distintas)

            self._logger.debug(
                f"Firmas agrupadas: {len(lst_detecciones_validadas)} detecciones - "
                f"{resultado.int_total_firmas_distintas} firmas distintas "
                f"(ratio: {len(lst_detecciones_validadas) / max(resultado.int_total_firmas_distintas, 1):.2f}x)"
            )

        except Exception as exc:
            self._logger.error(
                f"Error al agrupar firmas: {str(exc)}",
                exc_info=True
            )
            # No interrumpir el flujo si falla la agrupación
            resultado.int_total_firmas_distintas = 0
            resultado.dic_firmas_agrupadas = {}

    def _log_analysis_success(
        self,
        documento: DocumentoIA,
        str_tipo_documento: str,
        flt_umbral_confianza: float,
        lst_paginas_a_procesar: list,
        bln_generar_imagenes: bool
    ) -> None:
        """Registra el éxito del análisis."""
        self._logger.debug(
            f"Documento base64 analizado exitosamente: {documento.str_id}",
            extra={
                "str_id_documento": documento.str_id,
                "str_tipo_documento": str_tipo_documento,
                "flt_umbral_confianza": flt_umbral_confianza,
                "int_paginas_procesadas": len(lst_paginas_a_procesar),
                "bln_imagenes_generadas": bln_generar_imagenes
            }
        )

    def _prepare_and_convert_document(
        self,
        str_documento_base64: str,
        str_tipo_documento: str
    ) -> Tuple[List[Tuple[Any, int]], int]:
        """Prepara y convierte el documento a imágenes.
        Los context managers garantizan limpieza automática.
        """
        bytes_documento = self._decode_and_validate_document(str_documento_base64)
        return self._convert_document_to_images(bytes_documento, str_tipo_documento)

    def _create_analysis_result(
        self,
        documento: DocumentoIA,
        dic_configuracion: Optional[Dict[str, Any]]
    ) -> ResultadoAnalisis:
        """Crea el resultado de análisis inicial."""
        modelo_usado = dic_configuracion.get('str_modelo', 'detector_yolo_1cls') if dic_configuracion else 'detector_yolo_1cls'
        return self.deteccion_firmas_service.add_crear_resultado_analisis(
            documento,
            str_modelo_usado=modelo_usado,
            str_version_modelo=ConstantesModelo.STR_VERSION_MODELO_PREDETERMINADA
        )

    def _filter_pages_to_process(
        self,
        lst_imagenes_con_pagina: list,
        str_paginas: str,
        int_total_paginas: int
    ) -> Tuple[list, list]:
        """Filtra las páginas a procesar según la especificación."""
        lst_paginas_a_procesar = self._parsear_paginas_solicitadas(str_paginas, int_total_paginas)
        self._logger.debug(f"Páginas a procesar: {lst_paginas_a_procesar} de {int_total_paginas} disponibles")

        lst_imagenes_filtradas = [
            (img, num_pag) for img, num_pag in lst_imagenes_con_pagina
            if num_pag in lst_paginas_a_procesar
        ]

        return lst_imagenes_filtradas, lst_paginas_a_procesar

    async def _execute_detection_pipeline(
        self,
        lst_imagenes_filtradas: list,
        documento: DocumentoIA
    ) -> Tuple[list, dict, int, int]:
        """Ejecuta el pipeline completo de detección."""
        detector = self._get_detector()
        return await self._process_all_pages(
            lst_imagenes_filtradas, documento, detector
        )

    def _finalize_results(
        self,
        resultado: ResultadoAnalisis,
        documento: DocumentoIA,
        lst_detecciones_validadas: list,
        dic_detecciones_por_pagina: dict,
        int_max_ancho: int,
        int_max_alto: int,
        int_total_paginas: int,
        bln_generar_imagenes: bool,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> Optional[List[Dict[str, Any]]]:
        """Finaliza el resultado y genera imágenes si es necesario."""
        self._update_analysis_result(
            resultado, int_max_ancho, int_max_alto, int_total_paginas, lst_detecciones_validadas
        )

        # Agrupar firmas si está configurado
        bln_contar_firmas_distintas = (
            dic_configuracion.get('bln_contar_firmas_distintas', True)
            if dic_configuracion else True
        )
        flt_umbral_similitud_firmas = (
            dic_configuracion.get('flt_umbral_similitud_firmas', 0.8)
            if dic_configuracion else 0.8
        )

        self._process_signature_grouping(
            resultado,
            lst_detecciones_validadas,
            bln_contar_firmas_distintas,
            flt_umbral_similitud_firmas
        )

        lst_imagenes_con_detecciones = None
        if bln_generar_imagenes:
            lst_imagenes_con_detecciones = self._generate_detection_images(
                dic_detecciones_por_pagina, lst_detecciones_validadas
            )

        self.add_finalizar_analisis_documento(documento, resultado, str_ruta_imagen_resultado="")
        return lst_imagenes_con_detecciones

    def _initialize_document_for_analysis(
        self,
        str_documento_base64: str,
        str_tipo_documento: str,
        flt_umbral_confianza: float,
        dic_configuracion: Optional[Dict[str, Any]]
    ) -> DocumentoIA:
        """Inicializa el documento para análisis."""
        self._validate_input_params(str_documento_base64, str_tipo_documento)
        flt_umbral_confianza = self._get_validated_confidence_threshold(flt_umbral_confianza)

        documento = self._create_temp_document_entity(
            str_documento_base64, str_tipo_documento, flt_umbral_confianza
        )

        self._logger.debug("Documento creado con umbral: %s", flt_umbral_confianza)
        self.add_inicializar_analisis(documento, dic_configuracion)

        return documento

    async def _execute_analysis_workflow(
        self,
        str_documento_base64: str,
        str_tipo_documento: str,
        str_paginas: str,
        documento: DocumentoIA,
        dic_configuracion: Optional[Dict[str, Any]]
    ) -> Tuple[ResultadoAnalisis, list, dict, int, int]:
        """Ejecuta el flujo completo de análisis.
        
        Returns:
            Tupla con: resultado, detecciones, dic_detecciones_por_pagina,
            max_ancho, max_alto, total_paginas, paginas_procesadas, lst_imagenes_con_pagina
            (lst_imagenes_con_pagina se retorna para que el caller pueda cerrar las PIL images)
        """
        import asyncio
        # Convertir documento en thread pool para NO bloquear el event loop.
        loop = asyncio.get_event_loop()
        lst_imagenes_con_pagina, int_total_paginas = await loop.run_in_executor(
            None, self._prepare_and_convert_document, str_documento_base64, str_tipo_documento
        )

        # Crear resultado y filtrar
        resultado = self._create_analysis_result(documento, dic_configuracion)
        lst_imagenes_filtradas, lst_paginas_a_procesar = self._filter_pages_to_process(
            lst_imagenes_con_pagina, str_paginas, int_total_paginas
        )

        # Ejecutar detección
        lst_todas_detecciones, dic_detecciones_por_pagina, int_max_ancho, int_max_alto = await self._execute_detection_pipeline(
            lst_imagenes_filtradas, documento
        )

        self._logger.debug(f"Total detecciones en {len(lst_paginas_a_procesar)} página(s) procesadas: {len(lst_todas_detecciones)}")

        return resultado, lst_todas_detecciones, dic_detecciones_por_pagina, int_max_ancho, int_max_alto, int_total_paginas, lst_paginas_a_procesar, lst_imagenes_con_pagina

    def _secure_delete_file(self, ruta: str, es_sensible: bool = False) -> bool:
        """Elimina archivo con sobrescritura opcional (OWASP Security)."""
        import os

        if not os.path.exists(ruta):
            return True

        try:
            if es_sensible:
                tamanio = os.path.getsize(ruta)
                with open(ruta, 'r+b') as f:
                    f.write(b'\x00' * tamanio)
                    f.flush()
                    os.fsync(f.fileno())
                self._logger.debug(f"Sobrescritura segura: {os.path.basename(ruta)}")

            os.unlink(ruta)
            return True

        except Exception as ex:
            self._logger.debug(f"Error en eliminación segura: {ex}, intentando eliminación normal...")
            try:
                os.unlink(ruta)
                return True
            except OSError as e:
                self._logger.debug(f"No se pudo eliminar archivo {ruta}: {e}")
                return False

    def _delete_main_temp_file(
        self,
        str_ruta_temp: Optional[str]
    ) -> Tuple[int, int, list]:
        """Elimina el archivo temporal principal y retorna estadísticas."""
        import os

        int_archivos_eliminados = 0
        int_archivos_fallidos = 0
        lst_errores_cleanup = []

        if str_ruta_temp and os.path.exists(str_ruta_temp):
            try:
                tamanio_bytes = os.path.getsize(str_ruta_temp)
                es_pdf_sensible = str_ruta_temp.endswith('.pdf')

                if self._secure_delete_file(str_ruta_temp, es_sensible=es_pdf_sensible):
                    int_archivos_eliminados += 1
                    tipo_eliminacion = "segura (sobrescrito)" if es_pdf_sensible else "normal"
                    self._logger.debug(
                        f"Archivo principal eliminado ({tipo_eliminacion}): "
                        f"{os.path.basename(str_ruta_temp)} ({tamanio_bytes / 1024:.1f} KB)"
                    )
                else:
                    int_archivos_fallidos += 1
                    lst_errores_cleanup.append(os.path.basename(str_ruta_temp))
            except Exception as ex_cleanup:
                int_archivos_fallidos += 1
                lst_errores_cleanup.append(f"{os.path.basename(str_ruta_temp)}: {str(ex_cleanup)}")
                self._logger.debug(f"No se pudo eliminar archivo principal: {str_ruta_temp} - {str(ex_cleanup)}")

        return int_archivos_eliminados, int_archivos_fallidos, lst_errores_cleanup

    def _delete_page_temp_files(
        self,
        lst_archivos_temporales: list
    ) -> Tuple[int, int, list]:
        """Elimina los archivos temporales de páginas y retorna estadísticas."""
        import os

        int_archivos_eliminados = 0
        int_archivos_fallidos = 0
        lst_errores_cleanup = []

        for str_archivo_temp in lst_archivos_temporales:
            if os.path.exists(str_archivo_temp):
                try:
                    tamanio_bytes = os.path.getsize(str_archivo_temp)

                    if self._secure_delete_file(str_archivo_temp, es_sensible=False):
                        int_archivos_eliminados += 1
                        self._logger.debug(
                            f"Página temporal eliminada: "
                            f"{os.path.basename(str_archivo_temp)} ({tamanio_bytes / 1024:.1f} KB)"
                        )
                    else:
                        int_archivos_fallidos += 1
                        lst_errores_cleanup.append(os.path.basename(str_archivo_temp))
                except Exception as ex_cleanup:
                    int_archivos_fallidos += 1
                    lst_errores_cleanup.append(f"{os.path.basename(str_archivo_temp)}: {str(ex_cleanup)}")
                    self._logger.debug(f"No se pudo eliminar página temporal: {str_archivo_temp} - {str(ex_cleanup)}")

        return int_archivos_eliminados, int_archivos_fallidos, lst_errores_cleanup

    def _log_cleanup_results(
        self,
        int_archivos_eliminados: int,
        int_archivos_fallidos: int,
        lst_errores_cleanup: list
    ) -> None:
        """Registra los resultados del cleanup."""
        if int_archivos_eliminados > 0 or int_archivos_fallidos > 0:
            self._logger.debug(
                f"Cleanup completado - "
                f"Eliminados: {int_archivos_eliminados}, "
                f"Fallidos: {int_archivos_fallidos}"
            )

            if int_archivos_fallidos > 0:
                self._logger.error(
                    f"ALERTA SEGURIDAD (OWASP A02): {int_archivos_fallidos} archivos temporales "
                    f"NO pudieron ser eliminados - posible fuga de datos sensibles",
                    extra={
                        "archivos_fallidos": lst_errores_cleanup,
                        "severidad": "HIGH",
                        "categoria": "DATA_LEAK_RISK",
                        "owasp": "A02:2021-Cryptographic-Failures"
                    }
                )

    def _cleanup_temporary_files(
        self,
        str_ruta_temp: Optional[str],
        lst_archivos_temporales: list
    ) -> None:
        """
        Elimina archivos temporales de forma segura.
        Cumple OWASP A02:2021 - Previene fugas de datos sensibles.
        """
        self._logger.debug(
            f"Iniciando cleanup - Archivos a eliminar: "
            f"PDF principal: {str_ruta_temp is not None}, "
            f"Páginas temporales: {len(lst_archivos_temporales)}"
        )

        # Eliminar archivo principal
        eliminados_main, fallidos_main, errores_main = self._delete_main_temp_file(str_ruta_temp)

        # Eliminar archivos de páginas
        eliminados_pages, fallidos_pages, errores_pages = self._delete_page_temp_files(lst_archivos_temporales)

        # Consolidar resultados
        total_eliminados = eliminados_main + eliminados_pages
        total_fallidos = fallidos_main + fallidos_pages
        todos_errores = errores_main + errores_pages

        # Registrar resultados
        self._log_cleanup_results(total_eliminados, total_fallidos, todos_errores)

    async def add_analizar_documento_desde_base64(
        self,
        str_documento_base64: str,
        str_tipo_documento: str,
        flt_umbral_confianza: float = ConstantesValidacion.FLT_CONFIANZA_PREDETERMINADA,
        str_paginas: str = "-1",
        bln_generar_imagenes: bool = True,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> Tuple[ResultadoAnalisis, Optional[List[Dict[str, Any]]]]:
        """
        Analiza un documento codificado en base64 y retorna el resultado completo.

        Este es el método principal de entrada para análisis de documentos desde
        la capa de Application. Coordina todo el flujo de análisis de firmas.

        Args:
            str_documento_base64 (str): Documento codificado en base64
            str_tipo_documento (str): Tipo de documento (PDF, JPEG, PNG)
            flt_umbral_confianza (float, opcional): Umbral de confianza para detecciones
            str_paginas (str, opcional): Páginas a procesar ('-1' todas, '1', '1-3', '1,3,5')
            bln_generar_imagenes (bool, opcional): Si genera imágenes con detecciones dibujadas
            dic_configuracion (Optional[Dict[str, Any]], opcional): Configuración adicional del análisis

        Returns:
            Tuple[ResultadoAnalisis, Optional[List[Dict[str, Any]]]]: Tupla con (ResultadoAnalisis, Lista de imágenes con detecciones o None)

        Raises:
            ErrorDocumentoInvalido: Si el documento no es válido
            ErrorAnalisisDocumento: Si falla el análisis
        """
        documento = self._initialize_document_for_analysis(
            str_documento_base64, str_tipo_documento, flt_umbral_confianza, dic_configuracion
        )

        lst_archivos_temporales = []
        str_ruta_temp = None
        lst_imagenes_pil = []  # Para cerrar PIL images después del procesamiento

        try:
            resultado, lst_todas_detecciones, dic_detecciones_por_pagina, int_max_ancho, int_max_alto, int_total_paginas, lst_paginas_a_procesar, lst_imagenes_con_pagina = await self._execute_analysis_workflow(
                str_documento_base64, str_tipo_documento, str_paginas,
                documento, dic_configuracion
            )
            
            # Guardar referencia a las PIL images para cerrarlas en finally
            lst_imagenes_pil = lst_imagenes_con_pagina

            lst_detecciones_validadas = self._aplicar_pipeline_filtrado(lst_todas_detecciones, documento)
            lst_imagenes_con_detecciones = self._finalize_results(
                resultado, documento, lst_detecciones_validadas, dic_detecciones_por_pagina,
                int_max_ancho, int_max_alto, int_total_paginas, bln_generar_imagenes, dic_configuracion
            )

            self._log_analysis_success(
                documento, str_tipo_documento, flt_umbral_confianza,
                lst_paginas_a_procesar, bln_generar_imagenes
            )

            return resultado, lst_imagenes_con_detecciones

        except Exception as exc:
            self.add_manejar_error_analisis(
                documento,
                f"Error al analizar documento base64: {str(exc)}",
                exc
            )
            raise

        finally:
            # Cerrar PIL images de rasterización (evita fuga de memoria)
            for img_tuple in lst_imagenes_pil:
                try:
                    img, _ = img_tuple
                    if hasattr(img, 'close'):
                        img.close()
                except Exception:
                    pass
            self._cleanup_temporary_files(str_ruta_temp, lst_archivos_temporales)

    async def add_analizar_documento_desde_archivo(
        self,
        str_ruta_archivo: str,
        str_tipo_documento: str,
        flt_umbral_confianza: float = ConstantesValidacion.FLT_CONFIANZA_PREDETERMINADA,
        str_paginas: str = "-1",
        bln_generar_imagenes: bool = True,
        dic_configuracion: Optional[Dict[str, Any]] = None
    ) -> Tuple[ResultadoAnalisis, Optional[List[Dict[str, Any]]]]:
        """
        Analiza un documento desde un archivo ya existente en disco.

        Args:
            str_ruta_archivo: Ruta del archivo temporal ya existente
            str_tipo_documento: Tipo de documento (PDF, JPEG, PNG)
            flt_umbral_confianza: Umbral de confianza para detecciones
            str_paginas: Páginas a procesar ('-1' todas, '1', '1-3', '1,3,5')
            bln_generar_imagenes: Si genera imágenes con detecciones dibujadas
            dic_configuracion: Configuración adicional del análisis

        Returns:
            Tuple[ResultadoAnalisis, Optional[List[Dict[str, Any]]]]: Tupla con resultado y lista de imágenes
        """
        import base64
        import asyncio
        
        # Leer archivo para crear la entidad (necesita base64 para el tamaño)
        # Usar API asíncrona para no bloquear el event loop
        bytes_documento = await asyncio.to_thread(Path(str_ruta_archivo).read_bytes)
        str_documento_base64_size = len(bytes_documento)  # Aproximación para entity
        
        self._validate_input_params_file(str_ruta_archivo, str_tipo_documento)
        flt_umbral_confianza = self._get_validated_confidence_threshold(flt_umbral_confianza)
        
        documento = self._create_temp_document_entity_from_file(
            str_ruta_archivo, str_tipo_documento, flt_umbral_confianza, str_documento_base64_size
        )
        
        self._logger.debug("Documento creado desde archivo con umbral: %s", flt_umbral_confianza)
        self.add_inicializar_analisis(documento, dic_configuracion)

        lst_imagenes_pil = []

        try:
            # Convertir directamente desde archivo (sin re-decode base64 ni temp file)
            loop = asyncio.get_event_loop()
            lst_imagenes_con_pagina, int_total_paginas = await loop.run_in_executor(
                None, self._convert_document_from_file, str_ruta_archivo, bytes_documento, str_tipo_documento
            )
            lst_imagenes_pil = lst_imagenes_con_pagina
            
            # Liberar bytes ya que no los necesitamos más
            del bytes_documento

            resultado = self._create_analysis_result(documento, dic_configuracion)
            lst_imagenes_filtradas, lst_paginas_a_procesar = self._filter_pages_to_process(
                lst_imagenes_con_pagina, str_paginas, int_total_paginas
            )

            lst_todas_detecciones, dic_detecciones_por_pagina, int_max_ancho, int_max_alto = await self._execute_detection_pipeline(
                lst_imagenes_filtradas, documento
            )

            self._logger.debug(f"Total detecciones en {len(lst_paginas_a_procesar)} página(s) procesadas: {len(lst_todas_detecciones)}")

            lst_detecciones_validadas = self._aplicar_pipeline_filtrado(lst_todas_detecciones, documento)
            lst_imagenes_con_detecciones = self._finalize_results(
                resultado, documento, lst_detecciones_validadas, dic_detecciones_por_pagina,
                int_max_ancho, int_max_alto, int_total_paginas, bln_generar_imagenes, dic_configuracion
            )

            self._log_analysis_success(
                documento, str_tipo_documento, flt_umbral_confianza,
                lst_paginas_a_procesar, bln_generar_imagenes
            )

            return resultado, lst_imagenes_con_detecciones

        except Exception as exc:
            self.add_manejar_error_analisis(
                documento,
                f"Error al analizar documento desde archivo: {str(exc)}",
                exc
            )
            raise

        finally:
            # Cerrar PIL images de rasterización
            for img_tuple in lst_imagenes_pil:
                try:
                    img, _ = img_tuple
                    if hasattr(img, 'close'):
                        img.close()
                except Exception:
                    pass

    def _validate_input_params_file(self, str_ruta_archivo: str, str_tipo_documento: str) -> None:
        """Valida parámetros de entrada para análisis desde archivo."""
        import os
        if not str_ruta_archivo or not os.path.exists(str_ruta_archivo):
            raise ErrorDocumentoInvalido(f"Archivo no encontrado: {str_ruta_archivo}")
        if not str_tipo_documento:
            raise ErrorDocumentoInvalido("El tipo de documento es requerido")

    def _create_temp_document_entity_from_file(
        self,
        str_ruta_archivo: str,
        str_tipo_documento: str,
        flt_umbral_confianza: float,
        int_tamanio_bytes: int
    ) -> DocumentoIA:
        """Crea entidad DocumentoIA desde un archivo existente."""
        from src.Domain.ValueObjects.IdentificadorDocumento import IdentificadorDocumento
        str_id_documento = str(IdentificadorDocumento.add_generar_nuevo())

        return DocumentoIA(
            str_id=str_id_documento,
            str_nombre_archivo=f"documento_{str_id_documento[:8]}.{str_tipo_documento.lower()}",
            str_ruta_archivo=str_ruta_archivo,
            str_tipo_documento=TipoDocumento.IMAGEN if str_tipo_documento.upper() in ['JPEG', 'JPG', 'PNG'] else TipoDocumento.PDF,
            int_tamanio_bytes=int_tamanio_bytes,
            flt_umbral_confianza=flt_umbral_confianza,
            bln_detectar_firmas=True
        )

    def _convert_document_from_file(
        self,
        str_ruta_archivo: str,
        bytes_documento: bytes,
        str_tipo_documento: str
    ) -> Tuple[List[Tuple[Any, int]], int]:
        """Convierte documento a imágenes desde un archivo existente.
        
        Para PDF: rasteriza directamente desde el archivo (sin crear temp file adicional).
        Para imágenes: carga desde bytes en memoria.
        """
        if str_tipo_documento.upper() in ['PDF']:
            return self._convert_pdf_to_images(str_ruta_archivo)
        else:
            return self._load_image_from_bytes(bytes_documento, str_tipo_documento)
