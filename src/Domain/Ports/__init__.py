"""
Puertos del dominio - Interfaces para adaptadores externos.
"""

from .HttpServicePort import IHttpService, SolicitudServicio
from .DetectorFirmasPort import IDetectorFirmas
from .ProcesadorDocumentosPort import IProcesadorDocumentos
from .CryptographyPort import ICryptographyService

__all__ = [
    "IHttpService",
    "SolicitudServicio",
    "IDetectorFirmas",
    "IProcesadorDocumentos",
    "ICryptographyService",
]
