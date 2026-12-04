"""owner weekly application target

Revision ID: e2b6f8c41d07
Revises: d4b7f2a91c03
Create Date: 2026-12-02 00:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "e2b6f8c41d07"
down_revision: str | None = "d4b7f2a91c03"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "owner",
        sa.Column(
            "weekly_application_target",
            sa.Integer(),
            server_default=sa.text("15"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("owner", "weekly_application_target")
