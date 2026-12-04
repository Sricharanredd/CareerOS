"""ai shared provider state

Revision ID: d4b7f2a91c03
Revises: c49fce41b47d
Create Date: 2026-11-29 10:12:44.000000
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision: str = 'd4b7f2a91c03'
down_revision: str | None = 'c49fce41b47d'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'ai_provider_health',
        sa.Column('provider', sa.String(length=64), nullable=False),
        # '' is the provider-level row; a nullable column cannot join a MySQL primary key.
        sa.Column('scope_key', sa.String(length=120), nullable=False),
        sa.Column('successes', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('failures', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('quality_failures', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column(
            'consecutive_failures', sa.Integer(), server_default=sa.text('0'), nullable=False
        ),
        sa.Column('last_success_at', mysql.DOUBLE(), nullable=True),
        sa.Column('last_failure_at', mysql.DOUBLE(), nullable=True),
        sa.Column('last_failure_class', sa.String(length=16), nullable=True),
        sa.Column('latency_ms_ewma', mysql.DOUBLE(), nullable=True),
        sa.Column('latency_samples', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('opened_at', mysql.DOUBLE(), nullable=True),
        sa.Column('cooldown_seconds', mysql.DOUBLE(), server_default=sa.text('0'), nullable=False),
        sa.Column(
            'half_open_in_flight', sa.Boolean(), server_default=sa.text('0'), nullable=False
        ),
        sa.Column('probe_expires_at', mysql.DOUBLE(), nullable=True),
        sa.Column('probe_owner', sa.String(length=64), nullable=True),
        sa.Column('disabled_reason', sa.String(length=32), nullable=True),
        sa.Column('updated_at', mysql.DOUBLE(), server_default=sa.text('0'), nullable=False),
        sa.PrimaryKeyConstraint('provider', 'scope_key', name=op.f('pk_ai_provider_health')),
    )
    op.create_table(
        'ai_provider_quota',
        sa.Column('provider', sa.String(length=64), nullable=False),
        # 'account' or a model id, matching app.ai.quota._scope_key.
        sa.Column('scope_key', sa.String(length=120), nullable=False),
        sa.Column('remaining', mysql.DOUBLE(), nullable=True),
        sa.Column('quota_limit', mysql.DOUBLE(), nullable=True),
        sa.Column('unit', sa.String(length=32), nullable=True),
        sa.Column('resets_at', mysql.DOUBLE(), nullable=True),
        sa.Column('exhausted_until', mysql.DOUBLE(), nullable=True),
        sa.Column(
            'exhausted_unknown_reset', sa.Boolean(), server_default=sa.text('0'), nullable=False
        ),
        sa.Column('exhausted_source', sa.String(length=32), nullable=True),
        sa.Column('rate_limited_until', mysql.DOUBLE(), nullable=True),
        sa.Column('observed_at', mysql.DOUBLE(), nullable=True),
        sa.Column(
            'source', sa.String(length=32), server_default=sa.text("'unknown'"), nullable=False
        ),
        sa.Column('updates', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.PrimaryKeyConstraint('provider', 'scope_key', name=op.f('pk_ai_provider_quota')),
    )


def downgrade() -> None:
    op.drop_table('ai_provider_quota')
    op.drop_table('ai_provider_health')
