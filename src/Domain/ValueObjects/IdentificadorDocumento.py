from __future__ import annotations
from dataclasses import dataclass
from uuid import UUID, uuid4
import re
from typing import Optional
from src.Domain.Exceptions import ErrorIdentificadorInvalido, ErrorValidacion
from src.Domain.Constants import ConstantesValidacion, MensajesValidacion


@dataclass(frozen=True)
class IdentificadorDocumento:
    """Representa un identificador unico de documento.

    Garantiza la validez e inmutabilidad del identificador en todo el dominio.
    """

    str_valor: str

    def __post_init__(self) -> None:
        """Valida el identificador despues de la inicializacion."""
        self._validar_identificador()

    def _validar_identificador(self) -> None:
        """Valida que el identificador cumpla con las reglas de negocio.

        Raises:
            ErrorIdentificadorInvalido: Si el identificador es invalido.
            ErrorValidacion: Si el identificador no cumple con las reglas.
        """
        if not self.str_valor:
            raise ErrorIdentificadorInvalido(MensajesValidacion.MSG_IDENTIFICADOR_VACIO)

        if not isinstance(self.str_valor, str):
            raise ErrorValidacion("El identificador debe ser una cadena de texto")

        str_valor_limpio = self.str_valor.strip()
        if len(str_valor_limpio) == 0:
            raise ErrorIdentificadorInvalido("El identificador no puede ser solo espacios")

        if len(str_valor_limpio) > ConstantesValidacion.INT_LONGITUD_IDENTIFICADOR_MAXIMA:
            raise ErrorValidacion(
                f"El identificador {MensajesValidacion.MSG_LONGITUD_EXCEDIDA.format(max=ConstantesValidacion.INT_LONGITUD_IDENTIFICADOR_MAXIMA)}"
            )

        object.__setattr__(self, 'str_valor', str_valor_limpio)

        if self._es_formato_uuid(str_valor_limpio):
            try:
                UUID(str_valor_limpio)
            except ValueError as ex:
                raise ErrorIdentificadorInvalido(f"UUID invalido: {str_valor_limpio}") from ex

    def _es_formato_uuid(self, str_valor: str) -> bool:
        """Verifica si el valor tiene formato de UUID.

        Args:
            str_valor (str): Valor a verificar.

        Returns:
            bool: True si tiene formato UUID valido.
        """
        str_patron_uuid = (
            r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
        )
        return bool(re.match(str_patron_uuid, str_valor, re.IGNORECASE))

    @classmethod
    def add_generar_nuevo(cls) -> IdentificadorDocumento:
        """Genera un nuevo identificador unico usando UUID4.

        Returns:
            IdentificadorDocumento: Nuevo identificador generado.
        """
        return cls(str(uuid4()))

    def __str__(self) -> str:
        """Representación string del identificador."""
        return self.str_valor

    def __repr__(self) -> str:
        """Representación detallada del identificador para debugging."""
        return f"IdentificadorDocumento('{self.str_valor}')"

    def __eq__(self, other: object) -> bool:
        """Comparación de igualdad entre identificadores."""
        if not isinstance(other, IdentificadorDocumento):
            return False
        return self.str_valor == other.str_valor

    def __hash__(self) -> int:
        """Hash del identificador para uso en colecciones."""
        return hash(self.str_valor)
