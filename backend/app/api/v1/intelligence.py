"""Deterministic job-fit, resume-match and application-readiness endpoints."""

from __future__ import annotations

from fastapi import Query

from app.core.deps import CurrentOwner, DbSession
from app.core.routing import CommittingAPIRouter
from app.schemas.intelligence import Assessment, Readiness, ReadinessUpdate
from app.services import intelligence as service

job_router = CommittingAPIRouter(prefix="/job-descriptions", tags=["intelligence"])
app_router = CommittingAPIRouter(prefix="/applications", tags=["intelligence"])


@job_router.get("/{jd_id}/assessment", response_model=Assessment)
def get_assessment(
    jd_id: str,
    owner: CurrentOwner,
    db: DbSession,
    resume_version_id: str | None = Query(default=None),
):
    return service.assessment(db, owner.id, jd_id, resume_version_id=resume_version_id)


@app_router.get("/{app_id}/readiness", response_model=Readiness)
def get_readiness(app_id: str, owner: CurrentOwner, db: DbSession):
    return service.readiness(db, owner.id, app_id)


@app_router.patch("/{app_id}/readiness", response_model=Readiness)
def update_readiness(
    app_id: str,
    payload: ReadinessUpdate,
    owner: CurrentOwner,
    db: DbSession,
):
    return service.update_readiness(db, owner.id, app_id, payload.item, payload.state)
