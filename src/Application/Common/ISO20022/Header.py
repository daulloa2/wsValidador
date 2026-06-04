from typing import Optional, TYPE_CHECKING, Any
from datetime import datetime
from pydantic import BaseModel, Field, field_validator, field_serializer
import uuid
from src.Application.Common.Helpers.DateTimeHelper import now_local

if TYPE_CHECKING:
    from src.Application.Common.ISO20022.ResComun import ResComun

# Constante para formato datetime ISO 8601
_DATETIME_ISO_FORMAT = "%Y-%m-%dT%H:%M:%S.%f"

class Header(BaseModel):
    """
    Header ISO20022 para requests/responses del sistema.

    Responsabilidades:
    - Campos obligatorios de trazabilidad (transaccion, usuario, canal)
    - Validacion automatica de formatos y longitudes
    - Generacion automatica de ID de transaccion si no se proporciona
    - Serializacion/deserializacion de fechas ISO 8601
    
    Usado en: Todas las operaciones de entrada/salida del sistema
    """

    # Id de log (OPCIONAL - se genera automaticamente si esta vacio)
    str_id_transaccion: str = Field(
        default="",
        description="Id de log / Identificador unico de la transaccion (se genera automaticamente si esta vacio o null)",
        example="TXN_2024110512345678"
    )
    
    # Ente del socio (OBLIGATORIO)
    str_ente: str = Field(
        ...,
        description="Ente del socio",
        example="12131",
        min_length=1
    )
    
    # Nemonico del canal (OBLIGATORIO)
    str_nemonico_canal: str = Field(
        ...,
        description="Nemonico del canal Ejm: CANVEN",
        example="CANVEN",
        min_length=1
    )
    
    # Id del sistema (OBLIGATORIO)
    str_id_sistema: str = Field(
        ...,
        description="Id del sistema Ejm: 74",
        example="74",
        min_length=1
    )
    
    # Nombre de la app (OBLIGATORIO)
    str_app: str = Field(
        ...,
        description="Nombre de la app Ejm: MEGONLINE",
        example="wsValidadorDocumentosIA",
        min_length=1
    )
    
    # Id del servicio web (OBLIGATORIO)
    str_id_servicio: str = Field(
        ...,
        description="Id del servicio web Ejm: REQ_VALIDAR_USUARIO",
        example="REQ_DETECCION_FIRMA_MANUSCRITA",
        min_length=1
    )
    
    # Version del servicio web (OBLIGATORIO)
    str_version_servicio: str = Field(
        ...,
        description="Version del servicio web Ejm: 1.0",
        example="1.0",
        min_length=1
    )
    
    # Id del usuario (OBLIGATORIO)
    str_id_usuario: str = Field(
        ...,
        description="Id del usuario para ley proteccion de datos",
        example="1213",
        min_length=1
    )
    
    # Direccion fisica MAC (OBLIGATORIO)
    str_mac_dispositivo: str = Field(
        ...,
        description="Direccion fisica (MAC)",
        example="AA:BB:CC:DD:EE:FF",
        min_length=1
    )
    
    # Direccion IP (OBLIGATORIO)
    str_ip_dispositivo: str = Field(
        ...,
        description="Direccion IP",
        example="000.000.00.0",
        min_length=1
    )
    
    # Remitente (OBLIGATORIO)
    str_remitente: str = Field(
        ...,
        description="Remitente Ejm: MEGO",
        example="CLIENTE_BANCO",
        min_length=1
    )
    
    # Receptor (OBLIGATORIO)
    str_receptor: str = Field(
        ...,
        description="Receptor Ejm: COOPMEGO",
        example="VALIDADOR_DOCUMENTOS",
        min_length=1
    )
    
    # Tipo de peticion (OBLIGATORIO)
    str_tipo_peticion: str = Field(
        ...,
        description="Tipo de peticion REQ o RES",
        example="REQ",
        min_length=1
    )
    
    # Id mensaje (OPCIONAL)
    str_id_msj: str = Field(
        default="",
        description="Id mensaje formato yyMMddHHmmssffff",
        example="24110512345678"
    )
    
    # Fecha operacion (OPCIONAL - default DateTime.Now)
    dt_fecha_operacion: datetime = Field(
        default_factory=datetime.now,
        description="Fecha formato yyyy-MM-dd HH:mm:ss"
    )
    
    @field_serializer('dt_fecha_operacion')
    def serialize_dt_fecha_operacion(self, dt: datetime, _info) -> str:
        """
        Serializa dt_fecha_operacion como string ISO 8601.

        Args:
            dt (datetime): Fecha a serializar.
            _info: Info extra (no usado).

        Returns:
            str: Fecha serializada en formato ISO 8601.
        """
        if dt:
            return dt.strftime(_DATETIME_ISO_FORMAT)[:-3] + "Z"
        return datetime.now().strftime(_DATETIME_ISO_FORMAT)[:-3] + "Z"
    
    # Posible duplicado (OPCIONAL - default false)
    bl_posible_duplicado: bool = Field(
        default=False,
        description="Posible duplicado false o true",
        alias="bln_posible_duplicado"
    )
    
    # Prioridad (OPCIONAL)
    str_prioridad: str = Field(
        default="",
        description="Prioridad",
        example="NORMAL"
    )
    
    # Login de usuario (OBLIGATORIO)
    str_login: str = Field(
        ...,
        description="Login de usuario",
        example="dasalazar",
        min_length=1
    )
    
    # Latitud (OBLIGATORIO)
    str_latitud: str = Field(
        ...,
        description="Latitud",
        example="4.6097100",
        min_length=1
    )
    
    # Longitud (OBLIGATORIO)
    str_longitud: str = Field(
        ...,
        description="Longitud",
        example="-74.0817500",
        min_length=1
    )
    
    # Firma digital (OPCIONAL)
    str_firma_digital: str = Field(
        default="",
        description="Firma digital"
    )
    
    # Num sim (OPCIONAL)
    str_num_sim: str = Field(
        default="",
        description="Num sim"
    )
    
    # Clave secreta (OPCIONAL)
    str_clave_secreta: str = Field(
        default="",
        description="Clave secreta"
    )
    
    # Pais (OBLIGATORIO)
    str_pais: str = Field(
        ...,
        description="Pais",
        example="EC",
        min_length=1
    )
    
    # Sesion (OBLIGATORIO)
    str_sesion: str = Field(
        ...,
        description="Sesion",
        example="SES123456",
        min_length=1
    )
    
    # Id de Oficina (OPCIONAL)
    str_id_oficina: str = Field(
        default="",
        description="Id de Oficina"
    )
    
    # Id de Perfil (OPCIONAL)
    str_id_perfil: str = Field(
        default="",
        description="Id de Perfil"
    )
    
    # Identificador unico de dispositivo movil
    str_identificador: Optional[str] = Field(
        default="",
        description="Identificador unico de un dispositivo movil"
    )
    
    # ========================================================================
    # VALIDATORS
    # ========================================================================
    
    @field_validator('str_id_transaccion')
    @classmethod
    def generar_id_transaccion_si_vacio(cls, v: str) -> str:
        """
        Genera automaticamente un ID de transaccion si llega vacio, null o None.

        Args:
            v (str): Valor recibido.

        Returns:
            str: ID de transaccion generado o el valor original si no esta vacio.
        """
        if not v or v.strip() == "" or v is None:
            # Intentar obtener trace_id de OpenTelemetry
            try:
                from opentelemetry import trace
                current_span = trace.get_current_span()
                
                if current_span and current_span.get_span_context().is_valid:
                    trace_id_int = current_span.get_span_context().trace_id
                    trace_id_hex = format(trace_id_int, '032x')  # 32 caracteres hex completo
                    return trace_id_hex  # Retornar trace_id completo para correlación con Jaeger
            except Exception:
                pass
            
            # Fallback: timestamp si no hay trace_id
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S%f")
            return f"TXN_{timestamp}"
        return v.strip()
    
    @field_validator('str_id_msj')
    @classmethod
    def generar_id_mensaje_si_vacio(cls, v: str) -> str:
        """
        Genera automaticamente un ID de mensaje si llega vacio.

        Args:
            v (str): Valor recibido.

        Returns:
            str: ID de mensaje generado o el valor original si no esta vacio.
        """
        if not v or v.strip() == "":
            timestamp = datetime.now().strftime("%y%m%d%H%M%S%f")
            return f"MSG_{timestamp}"
        return v
    
    # ========================================================================
    # METODOS
    # ========================================================================

    def llenar_datos_header(self, obj_header: 'Header') -> None:
        """
        Llena los datos del header desde otro header.

        Args:
            obj_header (Header): Header origen del cual copiar los datos.
        """
        self.str_id_transaccion = obj_header.str_id_transaccion
        self.str_ente = obj_header.str_ente
        self.str_nemonico_canal = obj_header.str_nemonico_canal
        self.str_id_sistema = obj_header.str_id_sistema
        self.str_app = obj_header.str_app
        self.str_id_servicio = obj_header.str_id_servicio
        self.str_version_servicio = obj_header.str_version_servicio
        self.str_id_usuario = obj_header.str_id_usuario
        self.str_mac_dispositivo = obj_header.str_mac_dispositivo
        self.str_ip_dispositivo = obj_header.str_ip_dispositivo
        self.str_remitente = obj_header.str_remitente
        self.str_receptor = obj_header.str_receptor
        self.str_tipo_peticion = obj_header.str_tipo_peticion
        self.str_id_msj = obj_header.str_id_msj
        self.dt_fecha_operacion = obj_header.dt_fecha_operacion
        self.bl_posible_duplicado = obj_header.bl_posible_duplicado
        self.str_prioridad = obj_header.str_prioridad
        self.str_login = obj_header.str_login
        self.str_latitud = obj_header.str_latitud
        self.str_longitud = obj_header.str_longitud
        self.str_firma_digital = obj_header.str_firma_digital
        self.str_num_sim = obj_header.str_num_sim
        self.str_clave_secreta = obj_header.str_clave_secreta
        self.str_pais = obj_header.str_pais
        self.str_sesion = obj_header.str_sesion
        self.str_id_oficina = obj_header.str_id_oficina
        self.str_id_perfil = obj_header.str_id_perfil
        self.str_identificador = obj_header.str_identificador

    def add_llenar_res_header(self, obj_request: 'Header') -> None:
        """
        Llena el Header de respuesta basandose en el request.

        Args:
            obj_request (Header): Header del request original.
        """
        # Copiar todos los datos del header de request
        self.llenar_datos_header(obj_request)

        # Cambiar tipo de petición a respuesta
        self.str_tipo_peticion = "RES"

        # Invertir remitente y receptor
        self.str_remitente = obj_request.str_receptor
        self.str_receptor = obj_request.str_remitente

        # Cambiar REQ  RES en str_id_servicio
        if obj_request.str_id_servicio and 'REQ' in obj_request.str_id_servicio:
            self.str_id_servicio = obj_request.str_id_servicio.replace('REQ', 'RES')

        # Actualizar timestamp con hora local
        self.dt_fecha_operacion = now_local()

        # Generar nuevo ID de mensaje si no existe
        if not self.str_id_msj:
            self.str_id_msj = self.get_generar_id_mensaje()

    def get_generar_id_mensaje(self) -> str:
        """
        Retorna un ID unico para el mensaje.

        Returns:
            str: ID generado en formato yyMMddHHmmssffff.
        """
        return now_local().strftime("%y%m%d%H%M%S%f")[:18]  # yyMMddHHmmssffff

    @staticmethod
    def _create_base_header(
        transaction_id: str,
        request_id: str,
        method: str,
        path: str,
        client_ip: str,
        user_agent: str,
        tipo_peticion: str,
        remitente: str,
        receptor: str,
        identificador: str,
        **kwargs
    ) -> 'Header':
        """
        Metodo base privado para crear Headers ISO20022.

        Args:
            transaction_id (str): ID de la transaccion.
            request_id (str): ID del request.
            method (str): Metodo HTTP (GET, POST, etc.).
            path (str): Ruta del endpoint.
            client_ip (str): IP del cliente.
            user_agent (str): User agent del cliente.
            tipo_peticion (str): 'REQ' o 'RES'.
            remitente (str): Remitente del mensaje.
            receptor (str): Receptor del mensaje.
            identificador (str): Identificador adicional.
            **kwargs: Campos adicionales opcionales.

        Returns:
            Header: Header ISO20022 configurado.
        """
        # Limpiar path para usar en str_id_servicio
        clean_path = path.replace('/', '_').replace('-', '_')
        if clean_path.startswith('_'):
            clean_path = clean_path[1:]
        
        return Header(
            str_id_transaccion=transaction_id,
            str_ente=kwargs.get('str_ente', 'COOPMEGO'),
            str_nemonico_canal=kwargs.get('str_nemonico_canal', 'WSVALIDADOR'),
            str_id_sistema=kwargs.get('str_id_sistema', 'VALIDADOR_DOCUMENTOS'),
            str_app=kwargs.get('str_app', 'wsValidadorDocumentosIA'),
            str_id_servicio=f"{tipo_peticion}_{method}_{clean_path}",
            str_version_servicio=kwargs.get('str_version_servicio', '1.0'),
            str_id_usuario=kwargs.get('str_id_usuario', 'SISTEMA'),
            str_mac_dispositivo=kwargs.get('str_mac_dispositivo', '00:00:00:00:00:00'),
            str_ip_dispositivo=client_ip,
            str_remitente=remitente,
            str_receptor=receptor,
            str_tipo_peticion=tipo_peticion,
            str_id_msj=request_id,
            dt_fecha_operacion=now_local(),
            bl_posible_duplicado=False,
            str_prioridad=kwargs.get('str_prioridad', 'NORMAL'),
            str_login=kwargs.get('str_login', 'AUDIT_MIDDLEWARE'),
            str_latitud=kwargs.get('str_latitud', '0.0'),
            str_longitud=kwargs.get('str_longitud', '0.0'),
            str_firma_digital='',
            str_num_sim='',
            str_clave_secreta='',
            str_pais=kwargs.get('str_pais', 'EC'),
            str_sesion=transaction_id,
            str_id_oficina=kwargs.get('str_id_oficina', '1'),
            str_id_perfil=kwargs.get('str_id_perfil', 'SYSTEM'),
            str_identificador=identificador
        )

    @staticmethod
    def create_request_header(
        transaction_id: str,
        request_id: str,
        method: str,
        path: str,
        client_ip: str,
        user_agent: str,
        **kwargs
    ) -> 'Header':
        """
        Factory method para crear un Header ISO20022 para una peticion HTTP.

        Args:
            transaction_id (str): ID de la transaccion.
            request_id (str): ID del request.
            method (str): Metodo HTTP (GET, POST, etc.).
            path (str): Ruta del endpoint.
            client_ip (str): IP del cliente.
            user_agent (str): User agent del cliente.
            **kwargs: Campos adicionales opcionales.

        Returns:
            Header: Header ISO20022 configurado para REQUEST.
        """
        return Header._create_base_header(
            transaction_id=transaction_id,
            request_id=request_id,
            method=method,
            path=path,
            client_ip=client_ip,
            user_agent=user_agent,
            tipo_peticion='REQ',
            remitente=user_agent,
            receptor=kwargs.get('str_receptor', 'wsValidadorDocumentosIA'),
            identificador=path,
            **kwargs
        )

    @staticmethod
    def create_response_header(
        transaction_id: str,
        request_id: str,
        method: str,
        path: str,
        client_ip: str,
        user_agent: str,
        status_code: int,
        **kwargs
    ) -> 'ResComun':
        """
        Factory method para crear un ResComun ISO20022 para una respuesta HTTP.

        Args:
            transaction_id (str): ID de la transaccion.
            request_id (str): ID del request.
            method (str): Metodo HTTP (GET, POST, etc.).
            path (str): Ruta del endpoint.
            client_ip (str): IP del cliente.
            user_agent (str): User agent del cliente.
            status_code (int): Codigo de estado HTTP.
            **kwargs: Campos adicionales opcionales.

        Returns:
            ResComun: ResComun ISO20022 configurado para RESPONSE.
        """
        from src.Application.Common.ISO20022.ResComun import ResComun
        
        # Crear el header base usando el método privado
        header = Header._create_base_header(
            transaction_id=transaction_id,
            request_id=request_id,
            method=method,
            path=path,
            client_ip=client_ip,
            user_agent=user_agent,
            tipo_peticion='RES',
            remitente=kwargs.get('str_remitente', 'wsValidadorDocumentosIA'),
            receptor=user_agent,
            identificador=f"STATUS_{status_code}",
            **kwargs
        )
        
        # Limpiar path para str_res_original_id_servicio (sin REQ/RES)
        clean_path = path.replace('/', '_').replace('-', '_')
        if clean_path.startswith('_'):
            clean_path = clean_path[1:]
        
        # Convertir Header a ResComun (agrega campos de respuesta)
        res_comun = ResComun(**header.model_dump())
        
        # Establecer campos obligatorios de ResComun para wsLogs
        res_comun.str_res_original_id_servicio = f"{method}_{clean_path}"  # Sin prefijo REQ/RES
        res_comun.dt_res_fecha_msj_crea = now_local()
        
        # Establecer código de respuesta según status_code HTTP
        if 200 <= status_code < 300:
            res_comun.add_establecer_codigo_exito()
        else:
            res_comun.add_establecer_codigo_error(
                str_codigo=str(status_code),
                str_mensaje=f"HTTP {status_code}",
                str_info_adicional=kwargs.get('str_error', '')
            )
        
        return res_comun

    class Config:
        """
        Configuracion del modelo Pydantic.
        """
        from_attributes = True
        populate_by_name = True
        json_encoders = {
            datetime: lambda v: v.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + v.strftime("%z")[:3] + ":" + v.strftime("%z")[3:]
        }
        json_schema_extra = {
            "example": {
                "str_id_transaccion": "TXN20241006001",
                "str_ente": "COOPMEGO",
                "str_nemonico_canal": "CANVEN",
                "str_id_sistema": "74",
                "str_app": "MEGONLINE",
                "str_id_servicio": "REQ_VALIDAR_USUARIO",
                "str_version_servicio": "1.0",
                "str_id_usuario": "USER123",
                "str_mac_dispositivo": "AA:BB:CC:DD:EE:FF",
                "str_ip_dispositivo": "10.0.0.1",
                "str_remitente": "MEGO",
                "str_receptor": "COOPMEGO",
                "str_tipo_peticion": "REQ",
                "str_login": "usuario_ejemplo",
                "str_latitud": "-0.1807",
                "str_longitud": "-78.4678",
                "str_pais": "EC",
                "str_sesion": "SES123456789",
                "str_id_oficina": "1"
            }
        }
