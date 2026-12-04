from __future__ import annotations

from datetime import date

from fastapi import Query

from app.core.deps import CurrentOwner, DbSession
from app.core.routing import CommittingAPIRouter
from app.schemas.analytics import (
    AnalyticsRangePreset,
    AnalyticsResponse,
    CareerAnalyticsResponse,
)
from app.services import analytics as service

router = CommittingAPIRouter(prefix="/analytics", tags=["analytics"])


@router.get("", response_model=AnalyticsResponse)
def get_analytics(owner: CurrentOwner, db: DbSession):
    return service.build(db, owner.id)


@router.get("/career", response_model=CareerAnalyticsResponse)
def get_career_analytics(
    owner: CurrentOwner,
    db: DbSession,
    preset: AnalyticsRangePreset = Query(default=AnalyticsRangePreset.LAST_30, alias="range"),
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
):
    return service.build_career(db, owner, preset, date_from, date_to)
