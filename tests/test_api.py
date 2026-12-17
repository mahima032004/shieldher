import os
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["START_WATCHER"] = "0"
os.environ["DATABASE_PATH"] = os.path.join(tempfile.mkdtemp(), "api.db")
os.environ["SMS_PROVIDER"] = "demo"

import app as app_module  # noqa: E402

CP = (28.6315, 77.2167)
IG = (28.6129, 77.2295)


@pytest.fixture()
def client():
    return app_module.app.test_client()


def start(client, **extra):
    payload = {
        "traveller_name": "Ananya",
        "contact_name": "Maa",
        "contact_phone": "9876543210",
        "dest_label": "India Gate",
        "mode": "auto",
        "origin_lat": CP[0], "origin_lng": CP[1],
        "dest_lat": IG[0], "dest_lng": IG[1],
        "demo": True,
    }
    payload.update(extra)
    return client.post("/api/journeys", json=payload)


def test_pages_render(client):
    for path in ["/", "/app", "/app?demo=1", "/privacy", "/terms"]:
        r = client.get(path)
        assert r.status_code == 200, path
        html = r.get_data(as_text=True)
        assert "\u2014" not in html and "\u2013" not in html, "dash found on " + path
        assert "Content-Security-Policy" in r.headers
    assert client.get("/nope").status_code == 404
    assert client.get("/favicon.ico").status_code == 200


def test_landing_shows_real_sms_text(client):
    html = client.get("/").get_data(as_text=True)
    assert "started a trip to India Gate by auto" in html
    assert "did not answer a safety check" in html


def test_create_and_owner_key(client):
    r = start(client)
    assert r.status_code == 201
    data = r.get_json()
    jid, key = data["id"], data["owner_key"]
    assert data["state"]["status"] == "active"

    assert client.get("/api/journeys/" + jid).status_code == 403
    assert client.get("/api/journeys/" + jid, headers={"X-Owner-Key": "wrong"}).status_code == 403
    r = client.get("/api/journeys/" + jid, headers={"X-Owner-Key": key})
    assert r.status_code == 200
    state = r.get_json()
    assert state["sms"][0]["kind"] == "started"

    r = client.post(
        "/api/journeys/%s/ping" % jid,
        json={"lat": CP[0] - 0.002, "lng": CP[1] + 0.001, "acc": 12},
        headers={"X-Owner-Key": key},
    )
    assert r.status_code == 200
    assert r.get_json()["status"] == "active"

    token = state["contact_token"]
    assert client.get("/t/" + token).status_code == 200
    assert client.get("/t/" + token + "/inbox").status_code == 200
    t = client.get("/api/track/" + token).get_json()
    assert t["traveller_name"] == "Ananya"
    assert "contact_phone" not in t and "owner_key" not in t
    inbox = client.get("/api/track/" + token + "/sms").get_json()
    assert inbox["provider"] == "demo"
    assert len(inbox["messages"]) == 1

    r = client.post("/api/journeys/%s/help" % jid, headers={"X-Owner-Key": key})
    assert r.get_json()["status"] == "alert"
    r = client.post("/api/journeys/%s/safe" % jid, headers={"X-Owner-Key": key})
    assert r.get_json()["status"] == "active"
    r = client.post("/api/journeys/%s/arrived" % jid, headers={"X-Owner-Key": key})
    assert r.get_json()["status"] == "arrived"
    kinds = [m["kind"] for m in client.get("/api/track/" + token + "/sms").get_json()["messages"]]
    assert kinds == ["started", "alert", "safe", "arrived"]


def test_validation_messages(client):
    r = start(client, contact_phone="123")
    assert r.status_code == 400
    assert "10 digit" in r.get_json()["error"]
    r = start(client, traveller_name="  ")
    assert r.status_code == 400
    r = client.post("/api/journeys", data="not json")
    assert r.status_code == 400
    assert client.get("/t/doesnotexist").status_code == 404
    assert client.get("/api/track/doesnotexist").status_code == 404


def test_estimate(client):
    r = client.get(
        "/api/estimate",
        query_string={"olat": CP[0], "olng": CP[1], "dlat": IG[0], "dlng": IG[1], "mode": "walk"},
    )
    assert r.status_code == 200
    body = r.get_json()
    assert 2300 < body["distance_m"] < 2500
    assert body["expected_min"] >= 30
    r = client.get("/api/estimate", query_string={"mode": "walk"})
    assert r.status_code == 400
