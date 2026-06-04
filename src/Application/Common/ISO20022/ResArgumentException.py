from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, field_serializer


class ResArgumentException(BaseModel):
    """
    Modelo para respuestas de error HTTP 401 (Unauthorized) y 403 (Forbidden).

    Provee una estructura estandarizada para errores relacionados con autenticacion y autorizacion.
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
        default="401",
        description="Codigo de error HTTP (401 Unauthorized o 403 Forbidden).",
        example="401"
    )
    str_res_id_servidor: str = Field(
        default="Unauthorized",
        description="Identificador del tipo de error del servidor.",
        example="Unauthorized"
    )
    str_res_info_adicional: Optional[str] = Field(
        default=None,
        description="Informacion adicional sobre el error de autenticacion.",
        example="Token de autenticacion invalido o expirado."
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
                "str_res_codigo": "401",
                "str_res_id_servidor": "Unauthorized",
                "str_res_info_adicional": "Header Authorization-Mego no valido."
            }
        }
