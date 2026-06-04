"""
ResponseBuilder
Este modulo implementa un builder pattern reutilizable para construir respuestas ISO20022 de manera consistente y segura.
"""

from typing import TypeVar, Generic, Optional, Any, Dict
from src.Application.Common.ISO20022 import Header
from src.Application.Common.Constants import ErrorCatalog

# Generic type para el response
TResponse = TypeVar('TResponse')
TRequest = TypeVar('TRequest')


class ResponseBuilder(Generic[TResponse, TRequest]):
    """
    Builder fluido de respuestas ISO20022 con manejo de errores.

    Args:
        response_class (type): Clase de la respuesta a construir.
        request (Any): Request original con header ISO20022.
    """
    
    def __init__(self, response_class: type[TResponse], request: TRequest):
        """
        Inicializa el builder con la clase de respuesta y el request original.

        Args:
            response_class (type): Clase de la respuesta a construir.
            request (Any): Request original con header ISO20022.
        """
        self._response_class = response_class
        self._request = request
        self._response: Optional[TResponse] = None
        self._error_code: Optional[str] = None
        self._error_message: Optional[str] = None
        self._error_details: Optional[str] = None
        self._result_data: Optional[Dict[str, Any]] = None
    
    def with_error(
        self,
        error_definition,
        str_info_adicional: Optional[str] = None
    ) -> 'ResponseBuilder[TResponse, TRequest]':
        """
        Establece el codigo y mensaje de error desde ErrorCatalog.

        Args:
            error_definition: Definicion de error desde ErrorCatalog.
            str_info_adicional (str, optional): Informacion adicional.

        Returns:
            ResponseBuilder: Self para encadenamiento fluido.
        """
        self._error_code = error_definition.codigo
        self._error_message = error_definition.mensaje
        self._error_details = str_info_adicional or error_definition.descripcion_tecnica
        return self
    
    def with_custom_error(
        self,
        str_codigo: str,
        str_mensaje: str,
        str_info_adicional: Optional[str] = None
    ) -> 'ResponseBuilder[TResponse, TRequest]':
        """
        Establece un error personalizado (cuando no existe en ErrorCatalog).

        Args:
            str_codigo (str): Codigo de error.
            str_mensaje (str): Mensaje de error.
            str_info_adicional (str, optional): Detalles adicionales.

        Returns:
            ResponseBuilder: Self para encadenamiento fluido.
        """
        self._error_code = str_codigo
        self._error_message = str_mensaje
        self._error_details = str_info_adicional
        return self
    
    def with_invalid_result(
        self,
        str_mensaje_deteccion: str,
        int_total_firmas: int = 0,
        int_total_detecciones: int = 0,
        flt_confianza: float = 0.0,
        int_total_paginas: int = 0,
        flt_tiempo: float = 0.0,
        **kwargs
    ) -> 'ResponseBuilder[TResponse, TRequest]':
        """
        Establece resultados para un documento invalido/no procesado.

        Args:
            str_mensaje_deteccion (str): Mensaje descriptivo del resultado.
            int_total_firmas (int): Total de firmas detectadas.
            int_total_detecciones (int): Total de detecciones.
            flt_confianza (float): Confianza promedio.
            int_total_paginas (int): Total de paginas procesadas.
            flt_tiempo (float): Tiempo de procesamiento.
            **kwargs: Campos adicionales especificos del response.

        Returns:
            ResponseBuilder: Self para encadenamiento fluido.
        """
        self._result_data = {
            "str_resultado_deteccion": "INVALIDO",
            "str_mensaje_deteccion": str_mensaje_deteccion,
            "int_total_firmas_distintas": int_total_firmas,
            "int_total_detecciones": int_total_detecciones,
            "flt_confianza_promedio": flt_confianza,
            "bln_resultado_validacion": False,
            "int_total_paginas": int_total_paginas,
            "flt_tiempo_procesamiento": flt_tiempo,
            **kwargs
        }
        return self
    
    def with_result_data(self, dic_resultados: Dict[str, Any]) -> 'ResponseBuilder[TResponse, TRequest]':
        """
        Establece datos de resultado personalizados.

        Args:
            dic_resultados (dict): Diccionario completo de resultados.

        Returns:
            ResponseBuilder: Self para encadenamiento fluido.
        """
        self._result_data = dic_resultados
        return self
    
    def build(self) -> TResponse:
        """
        Construye la respuesta final con todos los datos configurados.

        Returns:
            TResponse: Instancia completamente construida.

        Raises:
            ValueError: Si faltan datos requeridos.
        """
        # Crear instancia base del response
        # Excluir dic_variables_deteccion para evitar incluirlo en response
        request_dict = self._request.model_dump(exclude={'dic_variables_deteccion'})
        self._response = self._response_class(**request_dict)
        
        # Llenar header ISO20022
        self._response.add_llenar_res_header(self._request)
        
        # Establecer error si existe
        if self._error_code:
            self._response.add_establecer_codigo_error(
                str_codigo=self._error_code,
                str_mensaje=self._error_message,
                str_info_adicional=self._error_details
            )
        
        # Establecer resultados si existen
        if self._result_data:
            self._response.dic_metricas_deteccion = self._result_data
        
        return self._response



def build_error_response(
    response_class: type[TResponse],
    request: TRequest,
    error_definition,
    str_info_adicional: Optional[str] = None,
    str_mensaje_deteccion: Optional[str] = None
) -> TResponse:
    """
    Construye una respuesta de error de forma rapida.

    Args:
        response_class (type): Clase de respuesta a construir.
        request (Any): Request original.
        error_definition: Definicion de error desde ErrorCatalog.
        str_info_adicional (str, optional): Informacion adicional del error.
        str_mensaje_deteccion (str, optional): Mensaje de deteccion (auto-generado si None).

    Returns:
        TResponse: Respuesta construida con el error.
    """
    mensaje_deteccion = str_mensaje_deteccion or f"Error de validacion: {error_definition.mensaje}"
    return (ResponseBuilder(response_class, request)
            .with_error(error_definition, str_info_adicional)
            .with_invalid_result(mensaje_deteccion)
            .build())



def build_validation_error_response(
    response_class: type[TResponse],
    request: TRequest,
    str_codigo: str,
    str_mensaje_error: str,
    str_detalle: str
) -> TResponse:
    """
    Construye respuesta para errores de validacion personalizados.

    Args:
        response_class (type): Clase de respuesta.
        request (Any): Request original.
        str_codigo (str): Codigo de error.
        str_mensaje_error (str): Mensaje corto del error.
        str_detalle (str): Detalles del error.

    Returns:
        TResponse: Respuesta construida.
    """
    return (ResponseBuilder(response_class, request)
            .with_custom_error(str_codigo, str_mensaje_error, str_detalle)
            .with_invalid_result(str_detalle)
            .build())
