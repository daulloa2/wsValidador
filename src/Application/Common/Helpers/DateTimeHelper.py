from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Optional
import os


def get_timezone() -> ZoneInfo:
    """
    Obtiene el timezone configurado en las variables de entorno.

    Returns:
        ZoneInfo: Zona horaria configurada (por defecto America/Guayaquil).
    """
    timezone_str = os.getenv('TIMEZONE', 'America/Guayaquil')
    try:
        return ZoneInfo(timezone_str)
    except Exception:
        return ZoneInfo('America/Guayaquil')


def now_local() -> datetime:
    """
    Retorna la fecha y hora actual en la zona horaria local configurada.

    Returns:
        datetime: Fecha y hora actual con zona horaria local.
    """
    tz = get_timezone()
    return datetime.now(tz)


def now_utc() -> datetime:
    """
    Retorna la fecha y hora actual en UTC.

    Returns:
        datetime: Fecha y hora actual en UTC.
    """
    return datetime.now(timezone.utc)


def to_local(dt: datetime) -> datetime:
    """
    Convierte un objeto datetime a la zona horaria local.

    Args:
        dt (datetime): Objeto datetime a convertir (puede ser naive o aware).

    Returns:
        datetime: Objeto datetime convertido a la zona horaria local.
    """
    tz = get_timezone()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz)


def to_utc(dt: datetime) -> datetime:
    """
    Convierte un objeto datetime a UTC.

    Args:
        dt (datetime): Objeto datetime a convertir (puede ser naive o aware).

    Returns:
        datetime: Objeto datetime convertido a UTC.
    """
    if dt.tzinfo is None:
        tz = get_timezone()
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(timezone.utc)


def format_iso(dt: Optional[datetime] = None) -> str:
    """
    Formatea un objeto datetime en formato ISO8601 con zona horaria local.

    Args:
        dt (datetime, optional): Objeto datetime a formatear. Si no se provee, se usa la hora local actual.

    Returns:
        str: Fecha en formato ISO8601 con zona horaria local.
    """
    if dt is None:
        dt = now_local()
    elif dt.tzinfo is None:
        dt = to_local(dt)
    return dt.isoformat()


def format_iso_utc(dt: Optional[datetime] = None) -> str:
    """
    Formatea un objeto datetime en formato ISO8601 con zona horaria UTC.

    Args:
        dt (datetime, optional): Objeto datetime a formatear. Si no se provee, se usa la hora UTC actual.

    Returns:
        str: Fecha en formato ISO8601 con zona horaria UTC.
    """
    if dt is None:
        dt = now_utc()
    elif dt.tzinfo is None:
        dt = to_utc(dt)
    return dt.isoformat()
