"""Every endpoint except /health must reject callers without access."""

import uuid

import pytest
from fastapi.testclient import TestClient
from supabase import AuthRetryableError

from src.main import app
from conftest import DEVICE_KEY, MEMBER_ID, OTHER_DEVICE_KEY, SYSTEM_ID

client = TestClient(app)
MEMBER = {"Authorization": "Bearer member-token"}
OUTSIDER = {"Authorization": "Bearer outsider-token"}
ALERT_ID = str(uuid.uuid4())

APP_ROUTES = [
    ("GET", "/devices/ESP32_01/status", None),
    ("GET", "/devices/ESP32_01/relay-state", None),
    ("PUT", "/devices/ESP32_01/relay-state", {"relay_on": True}),
    ("GET", "/devices/ESP32_01/pump-history", None),
    ("GET", f"/alerts?system_id={SYSTEM_ID}", None),
    ("PATCH", f"/alerts/{ALERT_ID}/acknowledge", {}),
    ("POST", "/alerts/acknowledge-all", {"system_id": SYSTEM_ID}),
    ("GET", f"/systems/{SYSTEM_ID}/telemetry/hourly", None),
]


@pytest.fixture(autouse=True)
def alert(fake_db):
    row = {
        "id": ALERT_ID,
        "system_id": SYSTEM_ID,
        "device_id": "ESP32_01",
        "severity": "warning",
        "message": "Test",
        "is_acknowledged": False,
        "created_at": "2026-01-01T00:00:00+00:00",
    }
    fake_db.tables["alerts"] = [row]
    return row


@pytest.mark.parametrize("method,path,body", APP_ROUTES)
def test_app_routes_require_membership(method, path, body, fake_db, alert):
    def call(headers):
        return client.request(method, path, json=body, headers=headers).status_code

    assert call({}) == 401
    assert call({"Authorization": "Bearer forged"}) == 401
    assert call(OUTSIDER) == 403
    # Rejected calls must not have changed anything.
    assert fake_db.tables["devices"][0]["relay_state"] is False
    assert alert["is_acknowledged"] is False
    assert call(MEMBER) == 200


def test_every_route_is_covered():
    """A newly added route must be listed here, so it cannot ship unguarded."""
    paths = {
        (method, route)
        for route, methods in app.openapi()["paths"].items()
        for method in (m.upper() for m in methods)
    }
    assert len(paths) == len(APP_ROUTES) + 3  # /health, /ingest, /relay-command


def test_relay_command_requires_that_devices_key():
    path = "/devices/ESP32_01/relay-command"
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get(path, headers={"X-API-Key": OTHER_DEVICE_KEY}).status_code == 403

    client.put("/devices/ESP32_01/relay-state", json={"relay_on": True}, headers=MEMBER)
    response = client.get(path, headers={"X-API-Key": DEVICE_KEY})
    assert response.json() == {"relay_on": True}


def test_acknowledged_by_comes_from_login(alert):
    client.patch(
        f"/alerts/{ALERT_ID}/acknowledge",
        json={"acknowledged_by": str(uuid.uuid4())},
        headers=MEMBER,
    )
    assert alert["acknowledged_by"] == MEMBER_ID


def test_login_service_outage_is_503_not_401(fake_db, monkeypatch):
    def down(_token):
        raise AuthRetryableError("down", 502)

    monkeypatch.setattr(fake_db.auth, "get_user", down)
    response = client.get("/devices/ESP32_01/status", headers=MEMBER)
    assert response.status_code == 503
