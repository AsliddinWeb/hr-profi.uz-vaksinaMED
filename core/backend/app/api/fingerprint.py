"""Barmoq izi bilan davomat (WebAuthn / passkey).

Telefon yoki noutbukning o'z biometrik skaneri ishlatiladi: barmoq izi qurilmadan chiqmaydi,
serverda faqat ochiq kalit turadi. Tekshiruvdan keyin oddiy davomat qoidalari (geofence, smena) qo'llanadi.
"""

import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.exceptions import InvalidAuthenticationResponse, InvalidRegistrationResponse
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.api.attendance import record_out
from app.config import get_settings
from app.db import get_session
from app.deps import AuthContext, error, require
from app.models.schedule import ShiftTemplate
from app.models.webauthn import WebAuthnCredential
from app.services import attendance as att
from app.services import auto_letters
from app.services.audit import audit
from app.services.notifications import deliver

router = APIRouter(prefix="/v1/attendance/fingerprint", tags=["attendance"])

CHALLENGE_TTL_S = 300
MAX_CREDENTIALS = 5


def _rp(request: Request) -> tuple[str, str]:
    """(rp_id, origin). Brauzer Origin'i sayt manzili bilan bir xil bo'lishi shart."""
    configured = get_settings().public_url.rstrip("/")
    if configured:
        base = configured
    else:
        proto = request.headers.get("x-forwarded-proto") or request.url.scheme
        base = f"{proto}://{request.headers.get('host', request.url.netloc)}"
    origin = (request.headers.get("origin") or base).rstrip("/")
    host = urlparse(base).hostname
    if not host or urlparse(origin).hostname != host:
        raise error(400, "fingerprint_origin")
    return host, origin


def _ckey(employee_id: int, purpose: str) -> str:
    return f"webauthn:{purpose}:{employee_id}"


async def _save_challenge(
    request: Request, employee_id: int, purpose: str, challenge: bytes
) -> None:
    await request.app.state.redis.set(
        _ckey(employee_id, purpose), bytes_to_base64url(challenge), ex=CHALLENGE_TTL_S
    )


async def _take_challenge(request: Request, employee_id: int, purpose: str) -> bytes:

    redis = request.app.state.redis
    raw = await redis.getdel(_ckey(employee_id, purpose))
    if not raw:
        raise error(400, "fingerprint_expired")
    return base64url_to_bytes(raw.decode() if isinstance(raw, bytes) else raw)


async def _creds(db: AsyncSession, employee_id: int) -> list[WebAuthnCredential]:
    return list(
        (
            await db.scalars(
                select(WebAuthnCredential)
                .where(WebAuthnCredential.employee_id == employee_id)
                .order_by(WebAuthnCredential.id)
            )
        ).all()
    )


def _cred_out(c: WebAuthnCredential) -> dict[str, Any]:
    return {
        "id": c.id,
        "label": c.label,
        "created_at": c.created_at,
        "last_used_at": c.last_used_at,
    }


@router.get("/status")
async def status(
    db: AsyncSession = Depends(get_session),
    auth: AuthContext = Depends(require("attendance.punch")),
):
    emp = await att.current_employee(db, auth.user.id)
    return {"credentials": [_cred_out(c) for c in await _creds(db, emp.id)]}


@router.post("/register/options")
async def register_options(
    request: Request,
    db: AsyncSession = Depends(get_session),
    auth: AuthContext = Depends(require("attendance.punch")),
):
    emp = await att.current_employee(db, auth.user.id)
    existing = await _creds(db, emp.id)
    if len(existing) >= MAX_CREDENTIALS:
        raise error(409, "fingerprint_limit", max=MAX_CREDENTIALS)
    rp_id, _ = _rp(request)
    opts = generate_registration_options(
        rp_id=rp_id,
        rp_name="HR-Profi",
        user_id=f"emp-{emp.id}".encode(),
        user_name=auth.user.login,
        user_display_name=auth.user.full_name or auth.user.login,
        authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,  # qurilmaning o'z skaneri (barmoq izi / Face ID)
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=c.credential_id) for c in existing],
        timeout=CHALLENGE_TTL_S * 1000,
    )
    await _save_challenge(request, emp.id, "reg", opts.challenge)
    return json.loads(options_to_json(opts))


class RegisterIn(BaseModel):
    credential: dict[str, Any]
    label: str | None = Field(default=None, max_length=120)


@router.post("/register", status_code=201)
async def register(
    body: RegisterIn,
    request: Request,
    db: AsyncSession = Depends(get_session),
    auth: AuthContext = Depends(require("attendance.punch")),
):
    emp = await att.current_employee(db, auth.user.id)
    rp_id, origin = _rp(request)
    challenge = await _take_challenge(request, emp.id, "reg")
    try:
        v = verify_registration_response(
            credential=body.credential,
            expected_challenge=challenge,
            expected_rp_id=rp_id,
            expected_origin=origin,
            require_user_verification=True,
        )
    except InvalidRegistrationResponse as exc:
        raise error(400, "fingerprint_invalid", reason=str(exc)[:200]) from exc
    if await db.scalar(
        select(WebAuthnCredential.id).where(WebAuthnCredential.credential_id == v.credential_id)
    ):
        raise error(409, "fingerprint_exists")
    transports = (body.credential.get("response") or {}).get("transports") or []
    c = WebAuthnCredential(
        employee_id=emp.id, credential_id=v.credential_id, public_key=v.credential_public_key, sign_count=v.sign_count,
        transports=[t for t in transports if isinstance(t, str)][:6], label=(body.label or "").strip()[:120] or None,
    )  # fmt: skip
    db.add(c)
    await audit(
        db, request, "fingerprint.register", actor=auth.user, entity="employee", entity_id=emp.id
    )
    await db.commit()
    return _cred_out(c)


@router.post("/punch/options")
async def punch_options(
    request: Request,
    db: AsyncSession = Depends(get_session),
    auth: AuthContext = Depends(require("attendance.punch")),
):
    emp = await att.current_employee(db, auth.user.id)
    creds = await _creds(db, emp.id)
    if not creds:
        raise error(409, "fingerprint_not_registered")
    rp_id, _ = _rp(request)
    opts = generate_authentication_options(
        rp_id=rp_id,
        allow_credentials=[PublicKeyCredentialDescriptor(id=c.credential_id) for c in creds],
        user_verification=UserVerificationRequirement.REQUIRED,
        timeout=CHALLENGE_TTL_S * 1000,
    )
    await _save_challenge(request, emp.id, "auth", opts.challenge)
    return json.loads(options_to_json(opts))


class PunchIn(BaseModel):
    credential: dict[str, Any]
    lat: float | None = None
    lng: float | None = None
    accuracy: float | None = Field(default=None, ge=0)


@router.post("/punch")
async def punch(
    body: PunchIn,
    request: Request,
    db: AsyncSession = Depends(get_session),
    auth: AuthContext = Depends(require("attendance.punch")),
):
    """Barmoq izi tasdig'i (qurilma imzosi) + oddiy davomat qoidalari."""
    emp = await att.current_employee(db, auth.user.id)
    rp_id, origin = _rp(request)
    challenge = await _take_challenge(request, emp.id, "auth")
    raw_id = body.credential.get("rawId") or body.credential.get("id")
    if not isinstance(raw_id, str):
        raise error(400, "fingerprint_invalid")
    try:
        cred_id = base64url_to_bytes(raw_id)
    except Exception as exc:
        raise error(400, "fingerprint_invalid") from exc
    c = await db.scalar(
        select(WebAuthnCredential).where(
            WebAuthnCredential.credential_id == cred_id, WebAuthnCredential.employee_id == emp.id
        )
    )
    if not c:
        raise error(400, "fingerprint_unknown")
    try:
        v = verify_authentication_response(
            credential=body.credential, expected_challenge=challenge, expected_rp_id=rp_id, expected_origin=origin,
            credential_public_key=c.public_key, credential_current_sign_count=c.sign_count, require_user_verification=True,
        )  # fmt: skip
    except InvalidAuthenticationResponse as exc:
        raise error(400, "fingerprint_invalid", reason=str(exc)[:200]) from exc
    c.sign_count = v.new_sign_count
    c.last_used_at = datetime.now(UTC)
    await db.commit()  # tasdiq natijasi davomat xatosida ham saqlansin

    try:
        action, rec = await att.punch(
            db, emp, method="finger", token=None, lat=body.lat, lng=body.lng, accuracy=body.accuracy
        )
        itype = (
            "late"
            if action == "check_in" and rec.late_minutes
            else "early_leave"
            if action == "check_out" and rec.early_leave_minutes
            else None
        )
        notes = (
            await auto_letters.on_violation(
                db, emp, itype, rec, rec.check_out_at or rec.check_in_at
            )
            if itype
            else []
        )
    except Exception:
        await db.rollback()
        raise
    await db.commit()
    await deliver(request.app, notes)
    shift = await db.get(ShiftTemplate, rec.shift_id) if rec.shift_id else None
    letter = await auto_letters.open_letter(db, emp.id) if notes else None
    return {
        "action": action,
        "record": record_out(rec, shift),
        "letter_id": letter.id if letter else None,
    }


@router.delete("/credentials/{cred_id}", status_code=204)
async def delete_credential(
    cred_id: int,
    request: Request,
    db: AsyncSession = Depends(get_session),
    auth: AuthContext = Depends(require("attendance.punch")),
):
    emp = await att.current_employee(db, auth.user.id)
    c = await db.get(WebAuthnCredential, cred_id)
    if not c or c.employee_id != emp.id:
        raise error(404, "not_found")
    await db.delete(c)
    await audit(
        db, request, "fingerprint.delete", actor=auth.user, entity="employee", entity_id=emp.id
    )
    await db.commit()
