"""Port for RecordatorioCobro persistence."""

from __future__ import annotations

from typing import Protocol

from core.entities.recordatorio_cobro import RecordatorioCobro


class RecordatorioCobroRepository(Protocol):
    """Contract for storing the payment reminders."""

    def save(self, recordatorio: RecordatorioCobro) -> None:
        """Persist `recordatorio`."""
        ...

    def list_all(self) -> list[RecordatorioCobro]:
        """Every reminder, oldest first."""
        ...

    def delete(self, recordatorio_id: str) -> bool:
        """Remove one reminder; `False` when it does not exist."""
        ...
