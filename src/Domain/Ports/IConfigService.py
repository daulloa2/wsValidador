"""
Puerto para el servicio de configuración del sistema.

Define la interfaz que el dominio necesita para acceder a configuración,
sin acoplarse a la implementación concreta en Infrastructure.
"""

from abc import ABC, abstractmethod
from typing import Any, Optional


class IConfigService(ABC):
    """
    Interfaz para acceder a configuración del sistema desde el dominio.
    
    Permite al dominio obtener valores de configuración sin depender directamente
    de la capa de infraestructura (Dependency Inversion Principle).
    """
    
    @abstractmethod
    def get_encryption_key(self) -> str:
        """
        Obtiene la clave de cifrado configurada.
        
        Returns:
            str: Clave de cifrado
        """
        pass
    
    @abstractmethod
    def get_timezone(self) -> str:
        """
        Obtiene el timezone configurado.
        
        Returns:
            str: Zona horaria (ej: 'America/Guayaquil')
        """
        pass
    
    @abstractmethod
    def get_system_name(self) -> str:
        """
        Obtiene el nombre del sistema.
        
        Returns:
            str: Nombre del sistema
        """
        pass
    
    @abstractmethod
    def is_debug(self) -> bool:
        """
        Indica si el sistema está en modo debug.
        
        Returns:
            bool: True si está en modo debug
        """
        pass
    
    @abstractmethod
    def get_config_value(self, key: str, default: Optional[Any] = None) -> Any:
        """
        Obtiene un valor de configuración genérico.
        
        Args:
            key: Clave de configuración (puede usar notación de punto para anidados)
            default: Valor por defecto si no existe
            
        Returns:
            Any: Valor de configuración o default
        """
        pass
