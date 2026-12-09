"""add fecha_publicacion_real to publication_requests

Hora real de la última publicación de la solicitud. Solo se llena para las
solicitudes que se cierren desde ahora; las ya cerradas no se rellenan.

Revision ID: d5f7a9c1e3b5
Revises: c3e5a7b9d1f4
Create Date: 2026-12-09 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d5f7a9c1e3b5"
down_revision: str | Sequence[str] | None = "c3e5a7b9d1f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "publication_requests",
        sa.Column("fecha_publicacion_real", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("publication_requests", "fecha_publicacion_real")
