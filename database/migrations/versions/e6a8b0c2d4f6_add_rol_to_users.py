"""add rol and activo to users

Las cuentas que ya existen quedan como administrador.

Revision ID: e6a8b0c2d4f6
Revises: d5f7a9c1e3b5
Create Date: 2026-12-29 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e6a8b0c2d4f6"
down_revision: str | Sequence[str] | None = "d5f7a9c1e3b5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "users", sa.Column("rol", sa.String(20), nullable=False, server_default="admin")
    )
    op.add_column(
        "users", sa.Column("activo", sa.Boolean(), nullable=False, server_default=sa.true())
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "activo")
    op.drop_column("users", "rol")
