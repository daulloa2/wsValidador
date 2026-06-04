from typing import Optional
class ErrorDominio(Exception):
    """Excepcion base para todos los errores del dominio.

    Representa violaciones de reglas de negocio e invariantes del dominio.

    Args:
        str_mensaje (str): Descripcion del error ocurrido.
        str_codigo_error (str, opcional): Codigo unico del error para logging y depuracion.

    Raises:
        ValueError: Si el mensaje de error esta vacio.
    """

    def __init__(self, str_mensaje: str, str_codigo_error: Optional[str] = None) -> None:
        if not str_mensaje or not str_mensaje.strip():
            raise ValueError("El mensaje de error no puede estar vacio")

        super().__init__(str_mensaje)
        self.str_mensaje = str_mensaje.strip()
        self.str_codigo_error = str_codigo_error


class ErrorDocumentoInvalido(ErrorDominio):
    """Se lanza cuando un documento no cumple con las reglas de negocio para analisis."""
    pass


class ErrorIdentificadorInvalido(ErrorDominio):
    """Se lanza cuando un identificador no cumple con el formato requerido."""
    pass


class ErrorAnalisisDocumento(ErrorDominio):
    """Se lanza cuando ocurre un error durante el analisis de un documento."""
    pass


class ErrorDeteccionFirma(ErrorDominio):
    """Se lanza cuando hay problemas en la deteccion o validacion de firmas."""
    pass


class ErrorConfiguracionModelo(ErrorDominio):
    """Se lanza cuando la configuracion del modelo de IA es invalida."""
    pass


class ErrorProcesamiento(ErrorDominio):
    """Se lanza cuando falla el procesamiento de archivos o imagenes."""
    pass


class ErrorValidacion(ErrorDominio):
    """Se lanza cuando fallan las validaciones de entrada o estado."""
    pass


class ErrorServicioExterno(ErrorDominio):
    """Se lanza cuando falla la comunicacion con servicios externos."""
    pass
