"""
Configuración de limpieza automática de archivos temporales.

Este módulo contiene la configuración para el servicio de cleanup
que elimina archivos temporales y logs antiguos.
"""

from pydantic import Field, validator
from pydantic_settings import BaseSettings
from src.Infrastructure.Config.EnvLoader import ENV_FILE


class ConfiguracionCleanup(BaseSettings):
    """
    Configuracion del servicio de limpieza automática de archivos.
    """
    
    bln_enabled: bool = Field(..., alias="CLEANUP_ENABLED")
    int_temp_max_age_hours: int = Field(..., alias="CLEANUP_TEMP_MAX_AGE_HOURS", description="Edad máxima de archivos temporales en horas antes de ser eliminados")
    int_logs_max_age_days: int = Field(..., alias="CLEANUP_LOGS_MAX_AGE_DAYS", description="Edad máxima de logs en días antes de ser eliminados")
    int_cleanup_interval_hours: int = Field(..., alias="CLEANUP_INTERVAL_HOURS", description="Intervalo en horas entre ejecuciones de limpieza (máximo 168h = 7 días)")
    str_temp_dir: str = Field(..., alias="TEMP_DIR")
    str_logs_dir: str = Field(..., alias="LOGS_DIR")
    
    @validator("int_temp_max_age_hours")
    def validate_temp_max_age(cls, v):
        """Valida que la edad máxima de archivos temporales sea razonable"""
        if v < 1:
            raise ValueError("CLEANUP_TEMP_MAX_AGE_HOURS debe ser al menos 1 hora")
        if v > 720:  # 30 días
            raise ValueError("CLEANUP_TEMP_MAX_AGE_HOURS no debe exceder 720 horas (30 días)")
        return v
    
    @validator("int_logs_max_age_days")
    def validate_logs_max_age(cls, v):
        """Valida que la edad máxima de logs sea razonable"""
        if v < 1:
            raise ValueError("CLEANUP_LOGS_MAX_AGE_DAYS debe ser al menos 1 día")
        if v > 365:
            raise ValueError("CLEANUP_LOGS_MAX_AGE_DAYS no debe exceder 365 días")
        return v
    
    @validator("int_cleanup_interval_hours")
    def validate_cleanup_interval(cls, v):
        """Valida que el intervalo de limpieza sea razonable"""
        if v < 1:
            raise ValueError("CLEANUP_INTERVAL_HOURS debe ser al menos 1 hora")
        if v > 168:  # 7 días
            raise ValueError("CLEANUP_INTERVAL_HOURS no debe exceder 168 horas (7 días)")
        return v
    
    class Config:
        env_file = ENV_FILE if ENV_FILE else ".env"
        populate_by_name = True
        extra = "ignore"
