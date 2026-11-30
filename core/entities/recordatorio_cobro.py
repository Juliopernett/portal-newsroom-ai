"""Domain entity: one payment reminder the editor sent to a debtor.

The app never sends anything: it records that the editor opened WhatsApp or
copied the message, so nobody is forgotten or chased twice the same week.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordatorioCobro:
    """`monto` is what the client owed when the reminder was sent."""

    id: str = field(default_factory=lambda: str(uuid4()))
    client_id: str
    monto: Decimal
    enviado_en: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if not self.client_id:
            raise ValueError("client_id must not be empty")
        if self.monto <= 0:
            raise ValueError("monto must be positive")
