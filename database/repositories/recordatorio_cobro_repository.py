"""SQLAlchemy adapter for `core.ports.recordatorio_cobro_repository`."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session as SqlAlchemySession

from core.entities.recordatorio_cobro import RecordatorioCobro
from database.models.recordatorio_cobro import RecordatorioCobroModel


def _aware(value: datetime) -> datetime:
    """Re-attach UTC tzinfo SQLite drops on round trip (Postgres does not)."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


class SqlAlchemyRecordatorioCobroRepository:
    """`RecordatorioCobroRepository` on top of a SQLAlchemy `Session`."""

    def __init__(self, session: SqlAlchemySession) -> None:
        self._session = session

    def save(self, recordatorio: RecordatorioCobro) -> None:
        self._session.merge(
            RecordatorioCobroModel(
                id=recordatorio.id,
                client_id=recordatorio.client_id,
                monto=recordatorio.monto,
                enviado_en=recordatorio.enviado_en,
            )
        )

    def list_all(self) -> list[RecordatorioCobro]:
        self._session.flush()  # sessions don't autoflush
        stmt = select(RecordatorioCobroModel).order_by(RecordatorioCobroModel.enviado_en)
        return [
            RecordatorioCobro(
                id=m.id,
                client_id=m.client_id,
                monto=m.monto,
                enviado_en=_aware(m.enviado_en),
            )
            for m in self._session.execute(stmt).scalars()
        ]

    def delete(self, recordatorio_id: str) -> bool:
        modelo = self._session.get(RecordatorioCobroModel, recordatorio_id)
        if modelo is None:
            return False
        self._session.delete(modelo)
        return True
