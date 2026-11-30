"""ORM model for RecordatorioCobro (table `recordatorios_cobro`)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from database.base import Base


class RecordatorioCobroModel(Base):
    """Table `recordatorios_cobro` — one row per reminder sent to a debtor."""

    __tablename__ = "recordatorios_cobro"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    client_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("clients.id"), nullable=False, index=True
    )
    monto: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    enviado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
