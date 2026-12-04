"""Shared AI provider coordination state (M7).

Coordination metadata only. No resume text, job description, prompt, token, account id or
provider response body is stored here. Rows are keyed by provider and a scope key; the empty
scope key means the provider-level row (a nullable column cannot be part of a MySQL primary key).
"""

from __future__ import annotations

from sqlalchemy import Boolean, Integer, String, text
from sqlalchemy.dialects.mysql import DOUBLE
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AiProviderHealth(Base):
    __tablename__ = "ai_provider_health"

    provider: Mapped[str] = mapped_column(String(64), primary_key=True)
    # '' = provider-level record; otherwise the model id.
    scope_key: Mapped[str] = mapped_column(String(120), primary_key=True)
    successes: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    failures: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    quality_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    last_success_at: Mapped[float | None] = mapped_column(DOUBLE(), nullable=True)
    last_failure_at: Mapped[float | None] = mapped_column(DOUBLE(), nullable=True)
    last_failure_class: Mapped[str | None] = mapped_column(String(16), nullable=True)
    latency_ms_ewma: Mapped[float | None] = mapped_column(DOUBLE(), nullable=True)
    latency_samples: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    opened_at: Mapped[float | None] = mapped_column(DOUBLE(), nullable=True)
    cooldown_seconds: Mapped[float] = mapped_column(
        DOUBLE(), nullable=False, server_default=text("0")
    )
    half_open_in_flight: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("0")
    )
    probe_expires_at: Mapped[float | None] = mapped_column(DOUBLE(), nullable=True)
    probe_owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    disabled_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[float] = mapped_column(DOUBLE(), nullable=False, server_default=text("0"))


class AiProviderQuota(Base):
    __tablename__ = "ai_provider_quota"

    provider: Mapped[str] = mapped_column(String(64), primary_key=True)
    # 'account' or a model id, matching ``app.ai.quota._scope_key``.
    scope_key: Mapped[str] = mapped_column(String(120), primary_key=True)
    remaining: Mapped[float | None] = mapped_column(DOUBLE(), nullable=True)
    quota_limit: Mapped[float | None] = mapped_column(DOUBLE(), nullable=True)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resets_at: Mapped[float | None] = mapped_column(DOUBLE(), nullable=True)
    exhausted_until: Mapped[float | None] = mapped_column(DOUBLE(), nullable=True)
    exhausted_unknown_reset: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("0")
    )
    exhausted_source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    rate_limited_until: Mapped[float | None] = mapped_column(DOUBLE(), nullable=True)
    observed_at: Mapped[float | None] = mapped_column(DOUBLE(), nullable=True)
    source: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default=text("'unknown'")
    )
    updates: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
