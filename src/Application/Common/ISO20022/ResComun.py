from typing import Optional
from datetime import datetime
from pydantic import Field, field_serializer
from src.Application.Common.ISO20022.Header import Header
from src.Application.Common.Constants import ISO_MSG_SUCCESS
from src.Application.Common.Helpers.DateTimeHelper import now_local

class ResComun(Header):
    """
    Response DTO base con estructura ISO20022 estandarizada.

    Responsabilidades:
    - Campos de respuesta comunes (codigo, mensaje, estado)
    - Campos de error (tipo, detalle) para logging en wsLogs
    - Serializacion de fechas en formato ISO 8601
    - Metodo helper para copiar header de request a response
    
    Estructura:
    - Hereda campos de Header (transaccion, usuario, canal)
    - Agrega campos especificos de respuesta
    - Compatible con MongoDB/wsLogs
    """

    # Campos comunes de respuesta (obligatorios para wsLogs)
    str_res_original_id_msj: str = Field(
        default="",
        description="ID del mensaje original.",
        example="MSG_20251106120000"
    )
    str_res_original_id_servicio: str = Field(
        default="",
        description="ID del servicio original (sin prefijo REQ/RES).",
        example="DETECTAR_FIRMAS"
    )
    dt_res_fecha_msj_crea: datetime = Field(
        default_factory=now_local,
        description="Fecha de creacion del mensaje de respuesta.",
        example="2025-10-22T16:30:00"
    )
    str_res_codigo: str = Field(
        default="000",
        description="Codigo de respuesta (000 = exito).",
        example="000"
    )
    str_res_mensaje: str = Field(
        default=ISO_MSG_SUCCESS,
        description="Mensaje descriptivo de la respuesta.",
        example="Operacion completada correctamente."
    )
    str_res_estado_transaccion: str = Field(
        default="OK",
        description="Estado de la transaccion (OK/ERR).",
        example="OK"
    )
    str_res_id_servidor: str = Field(
        default="",
        description="ID del servidor que procesa la respuesta.",
        example="SERVER_01"
    )
    str_res_info_adicional: str = Field(
        default="",
        description="Informacion adicional de la respuesta.",
        example=""
    )
    str_res_id_solicitud: str = Field(
        default="",
        description="ID de la solicitud relacionada.",
        example="SOL_123456"
    )

    # Campos de error (requeridos por wsLogs)
    str_tipo_error: str = Field(
        default="",
        description="Tipo de error (CODE, DATABASE, HTTP, etc.).",
        example=""
    )
    str_error: str = Field(
        default="",
        description="Mensaje de error detallado.",
        example=""
    )
    
    @field_serializer('dt_res_fecha_msj_crea')
    def serialize_dt_res_fecha_msj_crea(self, dt: datetime, _info) -> str:
        """
        Serializa dt_res_fecha_msj_crea en formato ISO 8601.

        Args:
            dt (datetime): Fecha a serializar.
            _info: Info extra (no usado).

        Returns:
            str: Fecha en formato ISO 8601.
        """
        if dt is None:
            return now_local().strftime("%Y-%m-%dT%H:%M:%S.%f")
        return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")

    def add_llenar_res_header(self, obj_request: Header) -> None:
        """
        Llena el Header de respuesta basandose en el request.

        Invierte remitente/receptor y cambia REQ  RES en str_id_servicio.

        Args:
            obj_request (Header): Header del request original.
        """
        # Copiar todos los campos del request
        for str_field_name in self.model_fields.keys():
            if hasattr(obj_request, str_field_name) and not str_field_name.startswith('str_res_'):
                str_value = getattr(obj_request, str_field_name, None)
                if str_value is not None:
                    setattr(self, str_field_name, str_value)

        # Cambiar tipo de petición a respuesta
        self.str_tipo_peticion = "RES"

        # Invertir remitente y receptor
        if hasattr(obj_request, 'str_remitente') and hasattr(obj_request, 'str_receptor'):
            self.str_remitente = getattr(obj_request, 'str_receptor', None)
            self.str_receptor = getattr(obj_request, 'str_remitente', None)

        # Cambiar REQ  RES en str_id_servicio
        if hasattr(obj_request, 'str_id_servicio'):
            str_id_servicio = getattr(obj_request, 'str_id_servicio', '')
            if str_id_servicio and 'REQ' in str_id_servicio:
                self.str_id_servicio = str_id_servicio.replace('REQ', 'RES')

        # Actualizar timestamp a la hora actual de la respuesta (hora local)
        self.dt_fecha_operacion = now_local()

        # Generar nuevo ID de mensaje si no existe
        if not self.str_id_msj:
            self.str_id_msj = self.get_generar_id_mensaje()

    # Mantener alias para compatibilidad
    upd_llenar_res_header = add_llenar_res_header

    def add_establecer_codigo_exito(self) -> None:
        """
        Establece los codigos de respuesta para indicar exito.
        """
        self.str_res_codigo = "000"
        self.str_res_mensaje = ISO_MSG_SUCCESS
        self.str_res_estado_transaccion = "OK"
        self.str_res_info_adicional = ""

    # Mantener alias para compatibilidad
    upd_establecer_codigo_exito = add_establecer_codigo_exito

    def add_establecer_codigo_error(self, str_codigo: str, str_mensaje: str, str_info_adicional: str = "") -> None:
        """
        Establece los codigos de respuesta para indicar error.

        Args:
            str_codigo (str): Codigo de error.
            str_mensaje (str): Mensaje de error.
            str_info_adicional (str, optional): Informacion adicional del error.
        """
        self.str_res_codigo = str_codigo
        self.str_res_mensaje = str_mensaje
        self.str_res_estado_transaccion = "ERR"
        self.str_res_info_adicional = str_info_adicional or ""

    # Mantener alias para compatibilidad
    upd_establecer_codigo_error = add_establecer_codigo_error

    def get_bln_es_respuesta_exitosa(self) -> bool:
        """
        Retorna si la respuesta indica exito.

        Returns:
            bool: True si la respuesta es exitosa, False en caso contrario.
        """
        return self.str_res_codigo == "000" and self.str_res_estado_transaccion == "OK"

    class Config:
        """
        Configuracion del modelo Pydantic.
        """
        from_attributes = True
        populate_by_name = True
        json_schema_extra = {
            "example": {
                "str_id_transaccion": "TXN20241006001",
                "str_ente": "BANCO_EJEMPLO",
                "str_nemonico_canal": "CANVEN",
                "str_id_sistema": "74",
                "str_app": "VALIDADOR_FIRMAS",
                "str_id_servicio": "REQ_DETECTAR_FIRMAS",
                "str_version_servicio": "1.0",
                "str_id_usuario": "USER123",
                "str_mac_dispositivo": "AA:BB:CC:DD:EE:FF",
                "str_ip_dispositivo": "203.0.113.42",
                "str_remitente": "VALIDADOR_DOCUMENTOS",
                "str_receptor": "APLICACION_CLIENTE",
                "str_tipo_peticion": "RES",
                "str_login": "usuario_ejemplo",
                "str_latitud": "-12.0464",
                "str_longitud": "-77.0428",
                "str_pais": "PE",
                "str_sesion": "SES123456789",
                "str_res_codigo": "000",
                "str_res_mensaje": ISO_MSG_SUCCESS,
                "str_res_estado_transaccion": "OK",
                "str_res_info_adicional": None
            }
        }
