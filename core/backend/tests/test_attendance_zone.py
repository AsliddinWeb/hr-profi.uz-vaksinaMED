"""Hudud nazorati: smena davomida chiqish/qaytish, tashqarida o'tgan vaqt, rahbarga xabar va «noma'lum» holat."""

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models.notifications import Notification
from tests.test_attendance import FAR, LAT, LNG, NEAR, Clock, as_user
from tests.test_face import employee_user

pytestmark = pytest.mark.skipif(
    "not __import__('os').environ.get('DATABASE_URL')", reason="DATABASE_URL kerak"
)
Z = "/api/v1/attendance/zone"


async def setup(new_client, monkeypatch):
    clock = Clock()
    monkeypatch.setattr("app.services.attendance.now", clock)
    monkeypatch.setattr("app.api.attendance_zone.now", clock)
    hr, hr_uid = await as_user(new_client, "hr", "hr_direktor")
    branch = (
        await hr.post(
            "/api/v1/branches",
            json={
                "number": 7,
                "name": "F7",
                "latitude": LAT,
                "longitude": LNG,
                "geofence_radius_m": 100,
            },
        )
    ).json()
    shift = (
        await hr.post(
            "/api/v1/schedule/shifts",
            json={
                "name": "K",
                "start_time": "09:00",
                "end_time": "18:00",
                "late_grace_minutes": 10,
            },
        )
    ).json()
    await hr.post(
        "/api/v1/schedule/groups",
        json={
            "name": "Ofis",
            "default_shift_id": shift["id"],
            "weekly_off_days": [6],
            "is_default": True,
        },
    )
    c, emp_id = await employee_user(new_client, "ali", branch_id=branch["id"])
    return clock, hr, hr_uid, c, emp_id


async def ping(c, where):
    r = await c.post(f"{Z}/ping", json=where)
    assert r.status_code == 200, r.text
    return r.json()


async def test_zone_exit_return_and_alert(new_client, monkeypatch):
    clock, hr, hr_uid, c, _ = await setup(new_client, monkeypatch)

    clock.set("2026-11-02 08:55")
    assert (await ping(c, NEAR))["tracking"] is False  # smena hali ochilmagan
    assert (
        await c.post("/api/v1/attendance/punch", json={"method": "gps", **NEAR})
    ).status_code == 200

    clock.set("2026-11-02 10:00")
    p = await ping(c, NEAR)
    assert p["tracking"] and p["inside"] is True

    clock.set("2026-11-02 11:00")
    p = await ping(c, FAR)
    assert p["inside"] is False and p["out_minutes"] == 0

    clock.set("2026-11-02 11:05")  # hali ogohlantirish chegarasi emas
    await ping(c, FAR)
    clock.set("2026-11-02 11:12")
    p = await ping(c, FAR)
    assert p["out_minutes"] == 12
    async with SessionLocal() as s:
        notes = (
            await s.scalars(
                select(Notification).where(
                    Notification.user_id == hr_uid, Notification.kind == "attendance.zone_exit"
                )
            )
        ).all()
    assert len(notes) == 1
    clock.set("2026-11-02 11:20")  # takroriy xabar yo'q
    await ping(c, FAR)

    ov = (await hr.get(f"{Z}?date=2026-11-02")).json()
    row = ov["rows"][0]
    assert (
        row["state"] == "outside"
        and row["exits"] == 1
        and row["out_minutes"] == 20
        and ov["summary"]["outside"] == 1
    )

    clock.set("2026-11-02 11:30")
    p = await ping(c, NEAR)
    assert p["inside"] is True and p["out_minutes"] == 30
    ov = (await hr.get(f"{Z}?date=2026-11-02")).json()
    assert ov["rows"][0]["state"] == "inside" and [e["kind"] for e in ov["events"]] == [
        "enter",
        "exit",
    ]

    async with SessionLocal() as s:
        n = len(
            (
                await s.scalars(
                    select(Notification).where(
                        Notification.user_id == hr_uid, Notification.kind == "attendance.zone_exit"
                    )
                )
            ).all()
        )
    assert n == 1

    # xodim boshqalarning nazorat sahifasini ko'ra olmaydi
    assert (await c.get(Z)).status_code == 403


async def test_zone_unknown_when_app_closed_and_checkout_closes_exit(new_client, monkeypatch):
    clock, hr, _, c, _ = await setup(new_client, monkeypatch)
    clock.set("2026-11-02 09:00")
    assert (
        await c.post("/api/v1/attendance/punch", json={"method": "gps", **NEAR})
    ).status_code == 200
    clock.set("2026-11-02 12:00")
    await ping(c, FAR)
    clock.set("2026-11-02 12:05")
    await ping(c, FAR)

    # ilova yopildi: 15 daqiqadan keyin holat «noma'lum», tashqarida vaqt oxirgi ko'rilgan paytgacha
    clock.set("2026-11-02 14:00")
    row = (await hr.get(f"{Z}?date=2026-11-02")).json()["rows"][0]
    assert row["state"] == "unknown" and row["out_minutes"] == 5

    clock.set("2026-11-02 17:00")
    r = await c.post("/api/v1/attendance/punch", json={"method": "gps", **NEAR})
    assert (
        r.status_code == 200
        and r.json()["action"] == "check_out"
        and r.json()["record"]["zone_out_minutes"] == 5
    )
    row = (await hr.get(f"{Z}?date=2026-11-02")).json()["rows"][0]
    assert row["state"] == "left" and row["out_minutes"] == 5
    assert (await ping(c, FAR))["tracking"] is False  # smena yopilgan


async def test_zone_low_accuracy_ignored(new_client, monkeypatch):
    clock, hr, _, c, _ = await setup(new_client, monkeypatch)
    clock.set("2026-11-02 09:00")
    await c.post("/api/v1/attendance/punch", json={"method": "gps", **NEAR})
    clock.set("2026-11-02 10:00")
    p = await ping(c, {**FAR, "accuracy": 900})
    assert p["reason"] == "low_accuracy"
    assert (await hr.get(f"{Z}?date=2026-11-02")).json()["rows"][0]["exits"] == 0
