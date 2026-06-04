"""
Adaptador de configuración para el dominio.

Implementa IConfigService usando ConfiguracionSistema de Infrastructure,
permitiendo al dominio acceder a configuración sin dependencia directa.
"""

from typing import Any, Optional
from src.Domain.Ports.IConfigService import IConfigService
from src.Infrastructure.Config import ConfiguracionSistema


class ConfigServiceAdapter(IConfigService):
    """
    Adaptador que implementa IConfigService usando ConfiguracionSistema.
    
    Actúa como puente entre el dominio (que usa IConfigService) y la infraestructura
    (que tiene ConfiguracionSistema), respetando el Dependency Inversion Principle.
    """
    
    def __init__(self, configuracion: ConfiguracionSistema):
        """
        Inicializa el adaptador con la configuración del sistema.
        
        Args:
            configuracion: Instancia de ConfiguracionSistema de Infrastructure
        """
        if not configuracion:
            raise ValueError("La configuración no puede ser None")
        self._config = configuracion
    
    def get_encryption_key(self) -> str:
        """Obtiene la clave de cifrado desde la configuración de seguridad."""
        return self._config.obj_seguridad.str_encryption_key
    
    def get_timezone(self) -> str:
        """Obtiene el timezone configurado."""
        return self._config.obj_app.str_timezone
    
    def get_system_name(self) -> str:
        """Obtiene el nombre del sistema."""
        return self._config.obj_app.str_nombre_sistema
    
    def is_debug(self) -> bool:
        """Indica si el sistema está en modo debug."""
        return self._config.obj_app.bln_debug
    
    def get_config_value(self, key: str, default: Optional[Any] = None) -> Any:
        """
        Obtiene un valor de configuración genérico usando notación de punto.
        
        Ejemplos:
            - "obj_app.str_name" -> config.obj_app.str_name
            - "obj_seguridad.bln_auth_enabled" -> config.obj_seguridad.bln_auth_enabled
        
        Args:
            key: Clave con notación de punto
            default: Valor por defecto
            
        Returns:
            Any: Valor de configuración o default
        """
        try:
            value = self._config
            for part in key.split('.'):
                value = getattr(value, part)
            return value
        except (AttributeError, TypeError):
            return default
