"""analysis job error diagnostics

Revision ID: b8e5d2f7c1a9
Revises: a7d4c1e9b6f2
Create Date: 2026-12-04 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "b8e5d2f7c1a9"
down_revision: str | None = "a7d4c1e9b6f2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("analysis_job", sa.Column("error_meta_json", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("analysis_job", "error_meta_json")
