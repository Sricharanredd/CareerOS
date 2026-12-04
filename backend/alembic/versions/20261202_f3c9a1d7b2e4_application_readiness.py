"""application readiness marks

Revision ID: f3c9a1d7b2e4
Revises: e2b6f8c41d07
Create Date: 2026-12-02 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "f3c9a1d7b2e4"
down_revision: str | None = "e2b6f8c41d07"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("application", sa.Column("readiness_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("application", "readiness_json")
