"""Filiallar joylashuvi: manzildan avtomatik topish (soxta Nominatim), tekshirish navbati, tasdiqlash, filialda turib aniqlash."""

import httpx
import pytest

from app.db import SessionLocal
from app.models.org import Branch
from app.services import branch_geo
from tests.test_attendance import as_user

pytestmark = pytest.mark.skipif("not __import__('os').environ.get('DATABASE_URL')", reason="DATABASE_URL kerak")
G = "/api/v1/branch-geo"


def fake_nominatim(hits: dict[str, tuple[float, float]]):
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        q = req.url.params["q"]
        seen.append(q)
        assert "HR-Profi" in req.headers["user-agent"]
        for key, (lat, lon) in hits.items():
            if key in q:
                return httpx.Response(200, json=[{"lat": str(lat), "lon": str(lon), "display_name": q}])
        return httpx.Response(200, json=[])

    return httpx.AsyncClient(transport=httpx.MockTransport(handler)), seen


async def test_geocode_review_and_confirm(new_client):
    hr, _ = await as_user(new_client, "hr", "hr_direktor")
    rows = [
        {"number": 1, "name": "A", "address": "Amir Temur 1", "district": "Yunusobod"},
        {"number": 2, "name": "B", "address": "Noma'lum ko'cha 99"},
        {"number": 3, "name": "C", "latitude": 41.3, "longitude": 69.2, "geofence_radius_m": 50},
        {"number": 4, "name": "D"},
    ]
    r = await hr.post("/api/v1/branches/bulk", json={"rows": rows, "dry_run": False})
    assert r.status_code == 200, r.text

    s = (await hr.get(f"{G}/summary")).json()
    assert s["confirmed"] == 1 and s["missing"] == 3 and s["pending"] == 2  # D manzilsiz: avtomatik topilmaydi

    client, seen = fake_nominatim({"Amir Temur": (41.338, 69.284)})
    stats = await branch_geo.run_geocoding(SessionLocal, None, client, sleep=lambda _s: _noop())
    assert stats == {"found": 1, "notfound": 1, "errors": 0}
    assert any("Yunusobod" in q and "O'zbekiston" in q for q in seen)
    # qayta ishga tushirish: ishlov berilganlarga tegmaydi
    assert await branch_geo.run_geocoding(SessionLocal, None, client, sleep=lambda _s: _noop()) == {"found": 0, "notfound": 0, "errors": 0}

    s = (await hr.get(f"{G}/summary")).json()
    assert (s["approx"], s["notfound"], s["missing"], s["confirmed"]) == (1, 1, 1, 1)
    approx = (await hr.get(f"{G}/queue?status=approx")).json()["items"]
    assert approx[0]["name"] == "A" and approx[0]["latitude"] == pytest.approx(41.338)

    r = await hr.put(f"{G}/{approx[0]['id']}", json={"latitude": 41.3391, "longitude": 69.2851, "geofence_radius_m": 40})
    assert r.status_code == 200 and r.json()["geo_status"] == "confirmed"
    b = (await hr.get(f"/api/v1/branches/{approx[0]['id']}")).json()
    assert b["geofence_radius_m"] == 40 and b["geo_status"] == "confirmed"
    assert (await hr.get(f"{G}/queue?status=approx")).json()["total"] == 0

    # manzil o'zgarsa topilmagan filial yana avtomatik navbatga tushadi
    nf = (await hr.get(f"{G}/queue?status=notfound")).json()["items"][0]
    await hr.post("/api/v1/branches/bulk", json={"rows": [{"number": 2, "name": "B", "address": "Amir Temur 50"}], "dry_run": False})
    assert (await hr.get(f"{G}/summary")).json()["pending"] == 1
    async with SessionLocal() as s2:
        assert (await s2.get(Branch, nf["id"])).geo_status is None


async def _noop():
    return None


async def test_set_here_permissions_and_accuracy(new_client):
    hr, _ = await as_user(new_client, "hr", "hr_direktor")
    mgr, mgr_uid = await as_user(new_client, "mgr", "farmasevt")
    other, _ = await as_user(new_client, "oth", "farmasevt")
    bid = (await hr.post("/api/v1/branches", json={"number": 9, "name": "F9", "address": "X", "manager_user_id": mgr_uid})).json()["id"]
    here = {"latitude": 41.31, "longitude": 69.28, "accuracy": 12}

    assert (await other.post(f"{G}/{bid}/here", json=here)).status_code == 403
    r = await mgr.post(f"{G}/{bid}/here", json={**here, "accuracy": 120})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "accuracy_too_low"
    r = await mgr.post(f"{G}/{bid}/here", json=here)
    assert r.status_code == 200 and r.json()["geo_status"] == "confirmed"
    # tasdiqlangan nuqtani rahbar qayta o'zgartira olmaydi, boshqaruvchi esa form orqali o'zgartiradi
    assert (await mgr.post(f"{G}/{bid}/here", json=here)).json()["detail"]["code"] == "branch_geo_confirmed"
    assert (await mgr.get(f"{G}/summary")).status_code == 403
    r = await hr.patch(f"/api/v1/branches/{bid}", json={"latitude": None, "longitude": None})
    assert r.status_code == 200 and r.json()["geo_status"] is None
