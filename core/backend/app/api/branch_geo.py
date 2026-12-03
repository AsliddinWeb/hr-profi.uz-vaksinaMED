"""Filiallar joylashuvi: holat, avtomatik topish, tekshirish navbati, tasdiqlash va filialda turib aniqlash."""

import json
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import AuthContext, error, get_auth, require
from app.geo import valid_coordinates
from app.models.org import Branch
from app.services import branch_geo as svc
from app.services.audit import audit

router = APIRouter(prefix="/v1/branch-geo", tags=["branches"])

HERE_MAX_ACCURACY_M = 50  # filialda turib aniqlashda GPS shundan aniqroq bo'lishi kerak


def _f(v: Decimal | None) -> float | None:
    return float(v) if v is not None else None


def _row(b: Branch) -> dict:
    return {
        "id": b.id, "number": b.number, "name": b.name, "address": b.address, "district": b.district,
        "latitude": _f(b.latitude), "longitude": _f(b.longitude), "geofence_radius_m": b.geofence_radius_m,
        "geo_status": b.geo_status or ("confirmed" if b.latitude is not None else "missing"),
    }  # fmt: skip


@router.get("/summary")
async def summary(request: Request, db: AsyncSession = Depends(get_session), _: AuthContext = Depends(require("branches.manage"))):
    return {**await svc.summary(db), "job": await svc.progress(request.app.state.redis)}


@router.post("/geocode", status_code=202)
async def start_geocoding(request: Request, db: AsyncSession = Depends(get_session), auth: AuthContext = Depends(require("branches.manage"))):
    """Manzil bo'yicha avtomatik topishni fon ishiga qo'yadi (sekundiga 1 ta manzil)."""
    job = await svc.progress(request.app.state.redis)
    if job and job.get("running"):
        raise error(409, "geocode_running")
    pending = (await svc.summary(db))["pending"]
    if pending == 0:
        return {"queued": 0}
    await request.app.state.redis.set(svc.PROGRESS_KEY, json.dumps({"running": True, "done": 0, "total": pending, "found": 0, "notfound": 0, "errors": 0}), ex=3600)
    await request.app.state.queue.enqueue("geocode_branches")
    await audit(db, request, "branch.geocode", actor=auth.user, entity="branch", entity_id=None, data={"pending": pending})
    await db.commit()
    return {"queued": pending, "eta_s": int(pending * svc.REQUEST_GAP_S)}


@router.get("/queue")
async def queue(
    status: Literal["approx", "missing", "notfound", "confirmed"] = "approx",
    q: str | None = Query(default=None, max_length=100),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_session),
    _: AuthContext = Depends(require("branches.manage")),
):
    """Tekshirish navbati: taxminiy / joylashuvsiz / topilmagan filiallar."""
    stmt = select(Branch).where(Branch.is_active.is_(True))
    if status == "missing":
        stmt = stmt.where(Branch.latitude.is_(None), Branch.geo_status.is_(None))
    elif status == "confirmed":
        stmt = stmt.where(Branch.latitude.is_not(None), (Branch.geo_status == "confirmed") | Branch.geo_status.is_(None))
    else:
        stmt = stmt.where(Branch.geo_status == status)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(Branch.name.ilike(like) | Branch.address.ilike(like))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await db.scalars(stmt.order_by(Branch.number, Branch.id).offset(offset).limit(limit))).all()
    return {"total": total, "items": [_row(b) for b in rows]}


class LocationIn(BaseModel):
    latitude: float
    longitude: float
    geofence_radius_m: int | None = Field(default=None, ge=10, le=5000)


@router.put("/{branch_id}")
async def confirm(branch_id: int, body: LocationIn, request: Request, db: AsyncSession = Depends(get_session), auth: AuthContext = Depends(require("branches.manage"))):
    """Nuqtani tasdiqlash (xaritada to'g'rilangan bo'lishi mumkin)."""
    b = await db.get(Branch, branch_id)
    if not b:
        raise error(404, "not_found")
    if not valid_coordinates(body.latitude, body.longitude):
        raise error(422, "coords")
    b.latitude, b.longitude = Decimal(str(round(body.latitude, 6))), Decimal(str(round(body.longitude, 6)))
    if body.geofence_radius_m:
        b.geofence_radius_m = body.geofence_radius_m
    b.geo_status = "confirmed"
    await audit(db, request, "branch.geo_confirm", actor=auth.user, entity="branch", entity_id=b.id)
    await db.commit()
    return _row(b)


class HereIn(BaseModel):
    latitude: float
    longitude: float
    accuracy: float = Field(ge=0)


def can_set_here(auth: AuthContext, b: Branch) -> bool:
    return auth.can("branches.manage") or auth.user.id in (b.manager_user_id, b.coordinator_user_id)


@router.post("/{branch_id}/here")
async def set_here(branch_id: int, body: HereIn, request: Request, db: AsyncSession = Depends(get_session), auth: AuthContext = Depends(get_auth)):
    """Filial rahbari/koordinatori filialda turib joylashuvni belgilaydi (eng aniq usul)."""
    b = await db.get(Branch, branch_id)
    if not b:
        raise error(404, "not_found")
    if not can_set_here(auth, b):
        raise error(403, "forbidden")
    if not valid_coordinates(body.latitude, body.longitude):
        raise error(422, "coords")
    if body.accuracy > HERE_MAX_ACCURACY_M:
        raise error(400, "accuracy_too_low", accuracy=round(body.accuracy), max=HERE_MAX_ACCURACY_M)
    if b.geo_status == "confirmed" and b.latitude is not None and not auth.can("branches.manage"):
        raise error(409, "branch_geo_confirmed")  # tasdiqlangan nuqtani faqat boshqaruvchi o'zgartiradi
    b.latitude, b.longitude = Decimal(str(round(body.latitude, 6))), Decimal(str(round(body.longitude, 6)))
    b.geo_status = "confirmed"
    await audit(db, request, "branch.geo_here", actor=auth.user, entity="branch", entity_id=b.id, data={"accuracy": round(body.accuracy)})
    await db.commit()
    return _row(b)
