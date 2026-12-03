"""Filiallar joylashuvi: manzil bo'yicha avtomatik topish (OpenStreetMap Nominatim) va holat hisoboti.

Nominatim foydalanish qoidasi: sekundiga ko'pi bilan 1 so'rov va ilovani tanituvchi User-Agent.
Shuning uchun 1000 ta filial fon ishida ~17 daqiqada ishlanadi. Topilgan nuqtalar «taxminiy» (approx):
manzil ko'pincha faqat ko'chagacha aniq, shuning uchun odam tasdiqlashi yoki filialda turib aniqlashi kerak.
"""

import asyncio
import json
import logging
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.org import Branch

log = logging.getLogger("vaksina.branch_geo")

NOMINATIM = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "HR-Profi/1.0 (branch geocoding)"
REQUEST_GAP_S = 1.1
PROGRESS_KEY = "branches:geocode:progress"


def build_query(b: Branch) -> str | None:
    parts = [p.strip() for p in (b.address, b.district) if p and p.strip()]
    if not parts:
        return None
    return ", ".join([*parts, "O'zbekiston"])


async def geocode(client: httpx.AsyncClient, query: str) -> tuple[float, float] | None:
    r = await client.get(NOMINATIM, params={"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "uz"}, headers={"User-Agent": USER_AGENT, "Accept-Language": "uz,ru"})
    r.raise_for_status()
    data = r.json()
    if not data:
        return None
    return float(data[0]["lat"]), float(data[0]["lon"])


def pending_filter():
    """Koordinatasi yo'q, manzili bor va hali ishlov berilmagan faol filiallar."""
    return (
        Branch.is_active.is_(True),
        Branch.latitude.is_(None),
        Branch.geo_status.is_(None),
        or_(Branch.address.is_not(None), Branch.district.is_not(None)),
    )


async def summary(db: AsyncSession) -> dict[str, int]:
    # Holatsiz (NULL) filial: koordinatasi bo'lsa — eski qo'lda kiritilgan (tasdiqlangan), bo'lmasa — joylashuvsiz
    has_coords = Branch.latitude.is_not(None)
    rows = (await db.execute(select(Branch.geo_status, has_coords, func.count()).where(Branch.is_active.is_(True)).group_by(Branch.geo_status, has_coords))).all()
    out = dict.fromkeys(("confirmed", "approx", "notfound", "missing"), 0)
    for status, coords, n in rows:
        key = status or ("confirmed" if coords else "missing")
        out[key] = out.get(key, 0) + int(n)
    out["total"] = sum(out.values())
    out["pending"] = int(await db.scalar(select(func.count()).select_from(Branch).where(*pending_filter())) or 0)
    return out


async def run_geocoding(db_factory, redis, client: httpx.AsyncClient | None = None, *, sleep=asyncio.sleep, limit: int = 5000) -> dict[str, int]:
    """Navbatdagi filiallarni bittadan geokodlaydi. Har natija darhol saqlanadi (to'xtab qolsa ham yo'qolmaydi)."""
    own = client is None
    client = client or httpx.AsyncClient(timeout=15)
    stats = {"found": 0, "notfound": 0, "errors": 0}
    try:
        async with db_factory() as db:
            ids = list((await db.scalars(select(Branch.id).where(*pending_filter()).order_by(Branch.number, Branch.id).limit(limit))).all())
        total = len(ids)
        for i, bid in enumerate(ids):
            async with db_factory() as db:
                b = await db.get(Branch, bid)
                if b is None or b.latitude is not None or b.geo_status is not None:
                    continue
                query = build_query(b)
                try:
                    hit = await geocode(client, query) if query else None
                except (httpx.HTTPError, ValueError, KeyError) as exc:
                    log.warning("geocode xato %s: %s", bid, exc)
                    stats["errors"] += 1
                    hit = None
                    if stats["errors"] >= 5 and stats["found"] == 0:
                        break  # xizmat ishlamayapti: keyinroq qayta urinish mumkin, holat yozilmaydi
                    continue
                if hit:
                    b.latitude, b.longitude = Decimal(str(round(hit[0], 6))), Decimal(str(round(hit[1], 6)))
                    b.geo_status = "approx"
                    stats["found"] += 1
                else:
                    b.geo_status = "notfound"
                    stats["notfound"] += 1
                await db.commit()
            if redis is not None:
                await redis.set(PROGRESS_KEY, json.dumps({"running": True, "done": i + 1, "total": total, **stats}), ex=3600)
            if i + 1 < total:
                await sleep(REQUEST_GAP_S)
    finally:
        if own:
            await client.aclose()
        if redis is not None:
            await redis.set(PROGRESS_KEY, json.dumps({"running": False, **stats}), ex=3600)
    return stats


async def progress(redis) -> dict[str, Any] | None:
    raw = await redis.get(PROGRESS_KEY)
    if not raw:
        return None
    return json.loads(raw.decode() if isinstance(raw, bytes) else raw)
