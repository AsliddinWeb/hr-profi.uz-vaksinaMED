"""Hudud nazorati: smena davomida xodim ish joyi hududida ekanini kuzatish.

Xodim ilovasi ochiq turganda joylashuv vaqti-vaqti bilan keladi (`/ping`). Server hududdan chiqish va
qaytishni yozadi, tashqarida o'tgan vaqtni hisoblaydi va uzoq chiqishda rahbar/HR'ga bildirishnoma yuboradi.
Ilova yopiq bo'lsa holat «noma'lum» deb ko'rsatiladi, «tashqarida» deb yozilmaydi.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import AuthContext, require
from app.geo import haversine_m, valid_coordinates
from app.models.attendance import AttendanceRecord, AttendanceZoneEvent
from app.models.employees import Employee
from app.models.org import Branch, Department
from app.services import attendance as svc
from app.services.answers import users_with_permission
from app.services.notifications import deliver, notify, register_template
from app.timeutil import local_date, now

router = APIRouter(prefix="/v1/attendance/zone", tags=["attendance"])

PING_INTERVAL_S = 300  # ilova shu oraliqda joylashuv yuboradi
STALE_MIN = 15  # shundan uzoq ma'lumot kelmasa holat «noma'lum»
ALERT_AFTER_MIN = 10  # shuncha daqiqa tashqarida bo'lsa rahbarga xabar

register_template(
    "attendance.zone_exit",
    {"uz": "Xodim ish hududidan chiqdi", "ru": "Сотрудник покинул рабочую зону"},
    {
        "uz": "{name}: {time} dan beri hududdan tashqarida ({minutes} daq, {distance} m)",
        "ru": "{name}: вне зоны с {time} ({minutes} мин, {distance} м)",
    },
    "warning",
)


class PingIn(BaseModel):
    lat: float
    lng: float
    accuracy: float | None = Field(default=None, ge=0)


async def _open_record(
    db: AsyncSession, emp: Employee, moment: datetime
) -> AttendanceRecord | None:
    return await db.scalar(
        select(AttendanceRecord)
        .where(
            AttendanceRecord.employee_id == emp.id,
            AttendanceRecord.check_out_at.is_(None),
            AttendanceRecord.check_in_at >= moment - timedelta(hours=svc.MAX_SHIFT_HOURS),
        )
        .order_by(AttendanceRecord.check_in_at.desc())
        .limit(1)
        .with_for_update()
    )


async def _recipients(db: AsyncSession, emp: Employee) -> list[int]:
    ids: set[int] = set(await users_with_permission(db, "attendance.edit"))
    if emp.department_id:
        head = await db.scalar(
            select(Department.head_user_id).where(Department.id == emp.department_id)
        )
        if head:
            ids.add(head)
    ids.discard(emp.user_id)  # type: ignore[arg-type]
    return sorted(ids)


@router.post("/ping")
async def ping(
    body: PingIn,
    request: Request,
    db: AsyncSession = Depends(get_session),
    auth: AuthContext = Depends(require("attendance.punch")),
):
    """Smena ochiq bo'lsa joriy joylashuvni qabul qiladi va hudud holatini qaytaradi."""
    emp = await svc.current_employee(db, auth.user.id)
    moment = now()
    rec = await _open_record(db, emp, moment)
    if rec is None:
        return {"tracking": False, "reason": "no_open_shift"}
    branch = (
        await db.get(Branch, rec.branch_id or emp.branch_id)
        if (rec.branch_id or emp.branch_id)
        else None
    )
    if not branch or branch.latitude is None or branch.longitude is None:
        return {"tracking": False, "reason": "no_geo"}
    if not valid_coordinates(body.lat, body.lng) or (
        body.accuracy is not None and body.accuracy > svc.MAX_ACCURACY_M
    ):
        return {
            "tracking": True,
            "inside": rec.zone_inside,
            "reason": "low_accuracy",
            "interval_s": PING_INTERVAL_S,
        }

    dist = round(haversine_m(body.lat, body.lng, float(branch.latitude), float(branch.longitude)))
    inside = dist <= branch.geofence_radius_m
    loc = {"lat": Decimal(str(round(body.lat, 6))), "lng": Decimal(str(round(body.lng, 6)))}
    if not inside and rec.zone_exit_at is None:
        rec.zone_exit_at = moment
        rec.zone_alerted = False
        db.add(
            AttendanceZoneEvent(
                record_id=rec.id, employee_id=emp.id, kind="exit", at=moment, distance_m=dist, **loc
            )
        )
    elif inside and rec.zone_exit_at is not None:
        rec.zone_seen_at = moment  # qaytgan payt ma'lum: chiqish shu yergacha hisoblanadi
        svc.close_zone_exit(rec, moment)
        db.add(
            AttendanceZoneEvent(
                record_id=rec.id,
                employee_id=emp.id,
                kind="enter",
                at=moment,
                distance_m=dist,
                **loc,
            )
        )
    rec.zone_inside, rec.zone_seen_at, rec.zone_distance_m = inside, moment, dist

    notes = []
    if (
        not inside
        and rec.zone_exit_at
        and not rec.zone_alerted
        and moment - rec.zone_exit_at >= timedelta(minutes=ALERT_AFTER_MIN)
    ):
        rec.zone_alerted = True
        since = rec.zone_exit_at.astimezone(moment.tzinfo).strftime("%H:%M")
        params = {
            "name": emp.full_name,
            "time": since,
            "minutes": int((moment - rec.zone_exit_at).total_seconds() // 60),
            "distance": dist,
        }
        notes = await notify(
            db,
            await _recipients(db, emp),
            "attendance.zone_exit",
            params=params,
            link="/attendance/zone",
        )
    await db.commit()
    await deliver(request.app, notes)
    return {
        "tracking": True,
        "inside": inside,
        "distance_m": dist,
        "radius": branch.geofence_radius_m,
        "out_minutes": _out_minutes(rec, moment),
        "interval_s": PING_INTERVAL_S,
    }


def _out_minutes(rec: AttendanceRecord, moment: datetime) -> int:
    """Yopilgan chiqishlar + hozirgi ochiq chiqish (oxirgi ko'rilgan paytgacha)."""
    extra = 0
    if rec.zone_exit_at is not None:
        end = min(moment, max(rec.zone_seen_at or rec.zone_exit_at, rec.zone_exit_at))
        extra = max(0, int((end - rec.zone_exit_at).total_seconds() // 60))
    return (rec.zone_out_minutes or 0) + extra


def _state(rec: AttendanceRecord, moment: datetime) -> str:
    if rec.check_out_at is not None:
        return "left"
    if rec.zone_seen_at is None or moment - rec.zone_seen_at > timedelta(minutes=STALE_MIN):
        return "unknown"
    return "inside" if rec.zone_inside else "outside"


@router.get("")
async def overview(
    date_: date | None = Query(default=None, alias="date"),
    db: AsyncSession = Depends(get_session),
    _: AuthContext = Depends(require("attendance.read")),
):
    """Rahbar uchun: kun bo'yicha kim hududda, kim tashqarida, kim haqida ma'lumot yo'q; chiqish hodisalari."""
    moment = now()
    day = date_ or local_date(moment)
    recs = list(
        (
            await db.scalars(
                select(AttendanceRecord)
                .where(AttendanceRecord.work_date == day)
                .order_by(AttendanceRecord.check_in_at)
            )
        ).all()
    )
    emp_ids = {r.employee_id for r in recs}
    emps = (
        {
            e.id: e
            for e in (await db.scalars(select(Employee).where(Employee.id.in_(emp_ids)))).all()
        }
        if emp_ids
        else {}
    )
    branch_ids = {
        r.branch_id or (emps[r.employee_id].branch_id if r.employee_id in emps else None)
        for r in recs
    } - {None}
    branches = (
        {b.id: b for b in (await db.scalars(select(Branch).where(Branch.id.in_(branch_ids)))).all()}
        if branch_ids
        else {}
    )
    events = (
        list(
            (
                await db.scalars(
                    select(AttendanceZoneEvent)
                    .where(AttendanceZoneEvent.record_id.in_([r.id for r in recs]))
                    .order_by(AttendanceZoneEvent.at.desc())
                )
            ).all()
        )
        if recs
        else []
    )
    exits: dict[int, int] = {}
    for ev in events:
        if ev.kind == "exit":
            exits[ev.record_id] = exits.get(ev.record_id, 0) + 1

    rows: list[dict[str, Any]] = []
    for r in recs:
        e = emps.get(r.employee_id)
        b = branches.get(r.branch_id or (e.branch_id if e else None))  # type: ignore[arg-type]
        rows.append({
            "record_id": r.id, "employee_id": r.employee_id, "name": e.full_name if e else "—", "branch": b.name if b else None,
            "has_geo": bool(b and b.latitude is not None), "radius": b.geofence_radius_m if b else None,
            "check_in_at": r.check_in_at, "check_out_at": r.check_out_at, "state": _state(r, moment),
            "last_seen_at": r.zone_seen_at, "distance_m": r.zone_distance_m, "exit_since": r.zone_exit_at,
            "out_minutes": _out_minutes(r, moment), "exits": exits.get(r.id, 0),
        })  # fmt: skip
    order = {"outside": 0, "unknown": 1, "inside": 2, "left": 3}
    rows.sort(key=lambda x: (order[x["state"]], -x["out_minutes"], x["name"]))
    names = {r.id: (emps[r.employee_id].full_name if r.employee_id in emps else "—") for r in recs}
    summary = {k: sum(1 for x in rows if x["state"] == k) for k in order}
    return {
        "date": day, "now": moment, "stale_min": STALE_MIN, "alert_after_min": ALERT_AFTER_MIN, "summary": summary, "rows": rows,
        "events": [{"id": ev.id, "record_id": ev.record_id, "name": names.get(ev.record_id, "—"), "kind": ev.kind, "at": ev.at, "distance_m": ev.distance_m} for ev in events[:200]],
    }  # fmt: skip
