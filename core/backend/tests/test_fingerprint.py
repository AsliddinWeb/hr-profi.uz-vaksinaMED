"""Barmoq izi (WebAuthn) bilan davomat: dasturiy autentifikator haqiqiy ECDSA imzolari bilan sinaladi."""

import hashlib
import json
import os
import struct

import cbor2
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url

from tests.test_attendance import FAR, LAT, LNG, NEAR, Clock, as_user
from tests.test_face import employee_user

pytestmark = pytest.mark.skipif(
    "not __import__('os').environ.get('DATABASE_URL')", reason="DATABASE_URL kerak"
)
R = "/api/v1/attendance/fingerprint"
ORIGIN = "http://test"
H = {"Origin": ORIGIN}


class SoftAuthenticator:
    """Qurilma skanerining o'rnini bosuvchi: P-256 kalit, «none» attestatsiya, foydalanuvchi tasdig'i (UV) bilan."""

    def __init__(self, rp_id: str = "test"):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cred_id = os.urandom(16)
        self.rp_hash = hashlib.sha256(rp_id.encode()).digest()
        self.count = 0

    def _cose(self) -> bytes:
        n = self.key.public_key().public_numbers()
        return cbor2.dumps(
            {1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")}
        )

    @staticmethod
    def _client(kind: str, challenge: str, origin: str) -> bytes:
        return json.dumps(
            {"type": kind, "challenge": challenge, "origin": origin, "crossOrigin": False}
        ).encode()

    def create(self, opts: dict, origin: str = ORIGIN) -> dict:
        cd = self._client("webauthn.create", opts["challenge"], origin)
        auth = (
            self.rp_hash
            + bytes([0x45])
            + struct.pack(">I", 0)
            + b"\0" * 16
            + struct.pack(">H", len(self.cred_id))
            + self.cred_id
            + self._cose()
        )
        att = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth})
        rid = bytes_to_base64url(self.cred_id)
        return {
            "id": rid,
            "rawId": rid,
            "type": "public-key",
            "response": {
                "clientDataJSON": bytes_to_base64url(cd),
                "attestationObject": bytes_to_base64url(att),
                "transports": ["internal"],
            },
        }

    def get(self, opts: dict, origin: str = ORIGIN, key=None) -> dict:
        self.count += 1
        cd = self._client("webauthn.get", opts["challenge"], origin)
        auth = self.rp_hash + bytes([0x05]) + struct.pack(">I", self.count)
        sig = (key or self.key).sign(auth + hashlib.sha256(cd).digest(), ec.ECDSA(hashes.SHA256()))
        rid = bytes_to_base64url(self.cred_id)
        return {
            "id": rid, "rawId": rid, "type": "public-key",
            "response": {"clientDataJSON": bytes_to_base64url(cd), "authenticatorData": bytes_to_base64url(auth), "signature": bytes_to_base64url(sig), "userHandle": None},
        }  # fmt: skip


async def setup(new_client):
    hr, _ = await as_user(new_client, "hr", "hr_direktor")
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
    c, _ = await employee_user(new_client, "ali", branch_id=branch["id"])
    return hr, c


async def register(c, dev: SoftAuthenticator):
    opts = (await c.post(f"{R}/register/options", headers=H)).json()
    assert opts["authenticatorSelection"]["userVerification"] == "required"
    return await c.post(
        f"{R}/register", json={"credential": dev.create(opts), "label": "Telefon"}, headers=H
    )


async def punch(c, dev: SoftAuthenticator, where: dict, **kw):
    opts = (await c.post(f"{R}/punch/options", headers=H)).json()
    return await c.post(f"{R}/punch", json={"credential": dev.get(opts, **kw), **where}, headers=H)


async def test_fingerprint_register_and_punch(new_client, monkeypatch):
    clock = Clock()
    monkeypatch.setattr("app.services.attendance.now", clock)
    _, c = await setup(new_client)
    dev = SoftAuthenticator()

    assert (await c.get(f"{R}/status")).json()["credentials"] == []
    r = await c.post(f"{R}/punch/options", headers=H)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "fingerprint_not_registered"

    r = await register(c, dev)
    assert r.status_code == 201, r.text
    creds = (await c.get(f"{R}/status")).json()["credentials"]
    assert len(creds) == 1 and creds[0]["label"] == "Telefon"
    # bitta qurilmani ikki marta ulab bo'lmaydi: brauzerga excludeCredentials yuboriladi
    opts = (await c.post(f"{R}/register/options", headers=H)).json()
    assert base64url_to_bytes(opts["excludeCredentials"][0]["id"]) == dev.cred_id

    clock.set("2026-11-02 09:20")
    r = await punch(c, dev, NEAR)
    assert r.status_code == 200, r.text
    body = r.json()
    assert (
        body["action"] == "check_in"
        and body["record"]["in_method"] == "finger"
        and body["record"]["late_minutes"] == 20
    )

    # geofence barmoq izida ham amal qiladi
    clock.set("2026-11-02 12:00")
    r = await punch(c, dev, FAR)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "outside_geofence"

    # boshqa kalit bilan soxta imzo
    r = await punch(c, dev, NEAR, key=ec.generate_private_key(ec.SECP256R1()))
    assert r.status_code == 400 and r.json()["detail"]["code"] == "fingerprint_invalid"

    # boshqa sayt (fishing) nomidan imzo
    r = await punch(c, dev, NEAR, origin="http://evil.example")
    assert r.status_code == 400 and r.json()["detail"]["code"] == "fingerprint_invalid"

    # challenge bir martalik
    opts = (await c.post(f"{R}/punch/options", headers=H)).json()
    cred = dev.get(opts)
    assert (
        await c.post(f"{R}/punch", json={"credential": cred, **NEAR}, headers=H)
    ).status_code in (200, 429)
    r = await c.post(f"{R}/punch", json={"credential": dev.get(opts), **NEAR}, headers=H)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "fingerprint_expired"


async def test_fingerprint_isolation_and_removal(new_client, monkeypatch):
    clock = Clock()
    monkeypatch.setattr("app.services.attendance.now", clock)
    _, c = await setup(new_client)
    dev = SoftAuthenticator()
    assert (await register(c, dev)).status_code == 201

    # boshqa xodim birovning qurilmasi bilan belgilay olmaydi
    other, _ = await employee_user(new_client, "vali")
    other_dev = SoftAuthenticator()
    assert (await register(other, other_dev)).status_code == 201
    opts = (await other.post(f"{R}/punch/options", headers=H)).json()
    r = await other.post(f"{R}/punch", json={"credential": dev.get(opts), **NEAR}, headers=H)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "fingerprint_unknown"

    # boshqa saytdan so'rov
    r = await c.post(f"{R}/register/options", headers={"Origin": "http://evil.example"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "fingerprint_origin"

    cid = (await c.get(f"{R}/status")).json()["credentials"][0]["id"]
    assert (await other.delete(f"{R}/credentials/{cid}")).status_code == 404
    assert (await c.delete(f"{R}/credentials/{cid}")).status_code == 204
    assert (await c.get(f"{R}/status")).json()["credentials"] == []
