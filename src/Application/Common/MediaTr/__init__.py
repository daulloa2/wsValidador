"""
Paquete MediaTr - Patrón Mediator genérico para Python.

Implementación del patrón MediatR para Python que proporciona:
- Request/Response pattern genérico
- Pipeline Behaviors para cross-cutting concerns
- Mediator centralizado para desacoplamiento
- Support para notificaciones
"""

# Interfaces principales
from .Interfaces import (
    IRequest,
    IResponse, 
    IRequestHandler,
    INotification,
    INotificationHandler
)

# Mediator
from .Mediator import (
    IMediator,
    Mediator,
    IPipelineBehavior,
    RequestHandlerDelegate
)

# Behaviors predefinidos
from .Behaviors import (
    LoggingBehavior,
    TracingBehavior,
    ValidationBehavior,
    PerformanceBehavior,
    SecurityBehavior
)

# Factory para registro automático
from .Factory import (
    MediatrFactory,
    HandlerRegistration,
    get_mediatr_factory,
    create_configured_mediator
)

__all__ = [
    # Interfaces principales
    "IRequest",
    "IResponse", 
    "IRequestHandler",
    "INotification",
    "INotificationHandler",
    
    # Mediator
    "IMediator",
    "Mediator",
    "IPipelineBehavior",
    "RequestHandlerDelegate",
    
    # Behaviors
    "LoggingBehavior",
    "TracingBehavior", 
    "ValidationBehavior",
    "PerformanceBehavior",
    "SecurityBehavior",
    
    # Factory
    "MediatrFactory",
    "HandlerRegistration",
    "get_mediatr_factory",
    "create_configured_mediator"
]

# Información del paquete
__version__ = "1.0.0"
__author__ = "Sistema Validador Documentos IA"
__description__ = "Patrón MediaTr genérico para Python"
