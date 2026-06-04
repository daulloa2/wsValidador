from datetime import datetime
from typing import Optional, Dict, List
from pydantic import BaseModel, Field, field_serializer
from src.Application.Common.Constants import ISO_MSG_BAD_REQUEST

class ResBadRequestException(BaseModel):
    """
    Modelo para respuestas de error HTTP 400 (Bad Request).

    Provee una estructura estandarizada para errores relacionados con peticiones invalidas o datos faltantes en el cliente.
    """

    dt_res_fecha_msj_crea: datetime = Field(
        default_factory=datetime.now,
        description="Fecha y hora de creacion del mensaje de error."
    )
    str_res_estado_transaccion: str = Field(
        default="ERR",
        description="Estado de la transaccion (ERR para error).",
        example="ERR"
    )
    str_res_codigo: str = Field(
        default="400",
        description="Codigo de error HTTP.",
        example="400"
    )
    str_res_id_servidor: str = Field(
        default=ISO_MSG_BAD_REQUEST,
        description="Identificador del tipo de error del servidor.",
        example=ISO_MSG_BAD_REQUEST
    )
    str_res_info_adicional: Optional[str] = Field(
        default=None,
        description="Informacion adicional sobre el error.",
        example="Validation failed for request parameters."
    )
    obj_res_detalle_errores: Optional[Dict[str, List[str]]] = Field(
        default=None,
        description="Detalle de errores de validacion por campo.",
        example={
            "str_pdf_base64": ["El campo no puede estar vacio", "El formato base64 es invalido"],
            "str_ente": ["El campo es requerido"]
        }
    )

    @field_serializer('dt_res_fecha_msj_crea')
    def serialize_dt_res_fecha_msj_crea(self, dt_value: datetime, _info) -> str:
        """
        Serializa dt_res_fecha_msj_crea a formato ISO 8601.

        Args:
            dt_value (datetime): Fecha a serializar.
            _info: Info extra (no usado).

        Returns:
            str: Fecha serializada en formato ISO 8601.
        """
        if dt_value:
            return dt_value.isoformat()
        return datetime.now().isoformat()

    class Config:
        """
        Configuracion del modelo Pydantic.
        """
        from_attributes = True
        json_schema_extra = {
            "example": {
                "dt_res_fecha_msj_crea": "2024-10-16T10:30:00Z",
                "str_res_estado_transaccion": "ERR",
                "str_res_codigo": "400",
                "str_res_id_servidor": ISO_MSG_BAD_REQUEST,
                "str_res_info_adicional": "Errores de validacion en la peticion.",
                "obj_res_detalle_errores": {
                    "str_pdf_base64": ["El PDF base64 es invalido"],
                    "str_ente": ["El campo ente es requerido"]
                }
            }
        }
