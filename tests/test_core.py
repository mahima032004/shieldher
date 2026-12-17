import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import db, journeys, risk, sms  # noqa: E402

# Connaught Place to India Gate, about 2.3 km
CP = (28.6315, 77.2167)
IG = (28.6129, 77.2295)
T0 = 1_800_000_000.0


@pytest.fixture(autouse=True)
def fresh_db():
    d = tempfile.mkdtemp()
    db.init(os.path.join(d, "t.db"))
    sms.configure("demo")
    yield


def make(demo=False, mode="auto", expected_min=0):
    ids = journeys.create(
        {
            "traveller_name": "Ananya",
            "contact_name": "Maa",
            "contact_phone": "98765 43210",
            "dest_label": "India Gate",
            "mode": mode,
            "origin_lat": CP[0], "origin_lng": CP[1],
            "dest_lat": IG[0], "dest_lng": IG[1],
            "demo": demo,
            "expected_min": expected_min,
        },
        "https://example.test",
        now=T0,
    )
    return ids["id"]


def sms_kinds(jid):
    return [r["kind"] for r in db.query("SELECT kind FROM sms WHERE journey_id=? ORDER BY id", (jid,))]


def point_between(a, b, f):
    return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)


# ------------------------------------------------------------ pure functions

def test_haversine_known_distance():
    d = risk.haversine_m(*CP, *IG)
    assert 2300 < d < 2500


def test_phone_normalisation():
    assert journeys.normalise_phone("98765 43210") == "+919876543210"
    assert journeys.normalise_phone("+91 98765-43210") == "+919876543210"
    assert journeys.normalise_phone("09876543210") == "+919876543210"
    assert journeys.normalise_phone("919876543210") == "+919876543210"
    assert journeys.normalise_phone("+447700900123") == "+447700900123"
    for bad in ["12345", "5876543210", "abc", "", "+12"]:
        with pytest.raises(journeys.InputError):
            journeys.normalise_phone(bad)


def test_expected_time_is_reasonable():
    d = risk.haversine_m(*CP, *IG)
    mins = risk.expected_seconds(d, "auto") / 60
    assert 10 <= mins <= 20
    assert risk.expected_seconds(100, "walk") == 300  # floor of 5 minutes


# ------------------------------------------------------------ create

def test_create_sends_start_sms_with_link():
    jid = make()
    rows = db.query("SELECT * FROM sms WHERE journey_id=?", (jid,))
    assert len(rows) == 1
    assert rows[0]["to_number"] == "+919876543210"
    assert "started a trip to India Gate by auto" in rows[0]["body"]
    assert "https://example.test/t/" in rows[0]["body"]


def test_rejects_short_trip():
    with pytest.raises(journeys.InputError):
        journeys.create(
            {
                "traveller_name": "A", "contact_name": "B", "contact_phone": "9876543210",
                "dest_label": "Next door", "mode": "walk",
                "origin_lat": CP[0], "origin_lng": CP[1],
                "dest_lat": CP[0] + 0.0005, "dest_lng": CP[1],
            },
            "https://x",
            now=T0,
        )


# ------------------------------------------------------------ the demo story

def test_full_demo_story_stall_then_no_answer_then_sms():
    jid = make(demo=True)
    # moving for a while
    for i in range(1, 6):
        lat, lng = point_between(CP, IG, i * 0.1)
        journeys.ping(jid, lat, lng, 10, now=T0 + i * 2)
    assert journeys.find(jid)["status"] == "active"

    # vehicle stops at 50 percent. Pings keep coming from the same spot.
    stop = point_between(CP, IG, 0.5)
    t = T0 + 12
    for k in range(10):
        journeys.ping(jid, *stop, 10, now=t + k * 2)
    j = journeys.ping(jid, *stop, 10, now=t + 21)
    assert j["status"] == "checking"
    assert "not moved" in j["checkin_reason"]
    deadline = j["checkin_deadline"]
    assert deadline == pytest.approx(t + 21 + risk.DEMO["checkin_s"])

    # she does not answer, and her phone goes offline (no more pings).
    journeys.tick(now=deadline - 1)
    assert journeys.find(jid)["status"] == "checking"
    journeys.tick(now=deadline + 0.5)
    j = journeys.find(jid)
    assert j["status"] == "alert"
    assert j["alert_reason"] == "no_response"
    assert sms_kinds(jid) == ["started", "alert"]
    body = db.query_one("SELECT body FROM sms WHERE kind='alert' AND journey_id=?", (jid,))["body"]
    assert "did not answer a safety check" in body
    assert "maps.google.com/?q=" in body
    assert "call 112" in body

    # the watcher running again must not send a second alert
    journeys.tick(now=deadline + 5)
    assert sms_kinds(jid) == ["started", "alert"]

    # she comes back and says she is fine: contact gets a follow up
    j = journeys.mark_safe(jid, now=deadline + 30)
    assert j["status"] == "active"
    assert sms_kinds(jid) == ["started", "alert", "safe"]


def test_answering_safe_clears_the_check_and_quiets_it():
    jid = make(demo=True)
    stop = point_between(CP, IG, 0.4)
    journeys.ping(jid, *stop, 10, now=T0 + 1)
    j = journeys.ping(jid, *stop, 10, now=T0 + 25)
    assert j["status"] == "checking"
    j = journeys.mark_safe(jid, now=T0 + 30)
    assert j["status"] == "active"
    assert sms_kinds(jid) == ["started"]
    # still not moving, but inside the quiet period: no new check
    j = journeys.ping(jid, *stop, 10, now=T0 + 45)
    assert j["status"] == "active"
    # after the quiet period and another stall window it asks again
    j = journeys.ping(jid, *stop, 10, now=T0 + 30 + risk.DEMO["quiet_s"] + 1)
    assert j["status"] == "checking"


def test_safe_just_before_deadline_beats_the_watcher():
    jid = make(demo=True)
    stop = point_between(CP, IG, 0.4)
    journeys.ping(jid, *stop, 10, now=T0 + 1)
    j = journeys.ping(jid, *stop, 10, now=T0 + 25)
    deadline = j["checkin_deadline"]
    journeys.mark_safe(jid, now=deadline - 0.1)
    journeys.tick(now=deadline + 1)
    assert journeys.find(jid)["status"] == "active"
    assert "alert" not in sms_kinds(jid)


def test_phone_silent_too_long_alerts_from_server():
    jid = make(demo=True)
    journeys.ping(jid, *point_between(CP, IG, 0.2), 10, now=T0 + 5)
    journeys.tick(now=T0 + 5 + risk.DEMO["offline_s"] - 1)
    assert journeys.find(jid)["status"] == "active"
    journeys.tick(now=T0 + 5 + risk.DEMO["offline_s"] + 1)
    j = journeys.find(jid)
    assert j["status"] == "alert"
    assert j["alert_reason"] == "offline"
    body = db.query_one("SELECT body FROM sms WHERE kind='alert' AND journey_id=?", (jid,))["body"]
    assert "has not been reachable since" in body


def test_moving_away_triggers_check():
    jid = make(demo=True)
    journeys.ping(jid, *point_between(CP, IG, 0.5), 10, now=T0 + 3)
    # head back past the start
    j = journeys.ping(jid, *point_between(CP, IG, -0.1), 10, now=T0 + 8)
    assert j["status"] == "checking"
    assert "away" in j["checkin_reason"].lower()


def test_inaccurate_fix_does_not_count_as_movement():
    jid = make(demo=True)
    stop = point_between(CP, IG, 0.3)
    journeys.ping(jid, *stop, 10, now=T0 + 1)
    # a jumpy 500 m accuracy fix far away should not reset stillness
    journeys.ping(jid, stop[0] + 0.004, stop[1], 500, now=T0 + 10)
    j = journeys.ping(jid, *stop, 10, now=T0 + 22)
    assert j["status"] == "checking"


def test_arrival_closes_trip_and_texts():
    jid = make(demo=True)
    j = journeys.ping(jid, IG[0] + 0.0005, IG[1], 10, now=T0 + 30)
    assert j["status"] == "arrived"
    assert sms_kinds(jid) == ["started", "arrived"]
    journeys.tick(now=T0 + 500)
    assert journeys.find(jid)["status"] == "arrived"


def test_help_button_alerts_once():
    jid = make()
    journeys.need_help(jid, now=T0 + 10)
    journeys.need_help(jid, now=T0 + 11)
    assert sms_kinds(jid) == ["started", "alert"]
    body = db.query_one("SELECT body FROM sms WHERE kind='alert' AND journey_id=?", (jid,))["body"]
    assert "pressed I need help" in body


def test_overdue_trip_asks_and_safe_pushes_next_ask_later():
    jid = make(mode="walk", expected_min=10)
    j = journeys.find(jid)
    due = T0 + j["expected_s"] + j["buffer_s"]
    # keep walking so stillness never triggers
    for k, t in enumerate(range(int(T0) + 60, int(due) + 60, 60)):
        journeys.ping(jid, *point_between(CP, IG, 0.02 * (k + 1)), 10, now=t)
    j = journeys.find(jid)
    assert j["status"] == "checking"
    assert "later than expected" in j["checkin_reason"]
    j = journeys.mark_safe(jid, now=due + 70)
    # keeps walking; no new question for at least one more buffer period
    k0 = 60
    for step in range(1, 5):
        t = due + 70 + step * 50
        journeys.ping(jid, *point_between(CP, IG, 0.02 * (k0 + step)), 10, now=t)
        journeys.tick(now=t + 1)
        assert journeys.find(jid)["status"] == "active"
    # after the buffer it asks again, because she is still late
    t = due + 70 + max(j["quiet_s"], j["buffer_s"]) + 10
    journeys.ping(jid, *point_between(CP, IG, 0.02 * (k0 + 6)), 10, now=t)
    assert journeys.find(jid)["status"] == "checking"


def test_silent_phone_is_not_judged_on_stale_position():
    jid = make(demo=True)
    journeys.ping(jid, *point_between(CP, IG, 0.2), 10, now=T0 + 5)
    # 20 s of silence: stillness would fire on stale data, but must not
    journeys.tick(now=T0 + 5 + risk.DEMO["stall_s"] + 1)
    assert journeys.find(jid)["status"] == "active"


def test_metro_does_not_check_for_stillness():
    jid = make(mode="metro")
    stop = point_between(CP, IG, 0.3)
    journeys.ping(jid, *stop, 10, now=T0 + 10)
    j = journeys.ping(jid, *stop, 10, now=T0 + 900)
    assert j["status"] == "active"


def test_end_trip_texts_contact_and_stops_watching():
    jid = make(demo=True)
    journeys.end(jid, now=T0 + 5)
    journeys.tick(now=T0 + 1000)
    j = journeys.find(jid)
    assert j["status"] == "ended"
    assert sms_kinds(jid) == ["started", "ended"]


def test_failed_sms_is_recorded(monkeypatch):
    jid = make()
    monkeypatch.setattr(sms, "send", lambda to, body: ("failed", "Invalid number"))
    journeys.need_help(jid, now=T0 + 3)
    row = db.query_one("SELECT * FROM sms WHERE kind='alert' AND journey_id=?", (jid,))
    assert row["status"] == "failed"
    assert row["error"] == "Invalid number"
    kinds = [e["kind"] for e in journeys._events(jid)]
    assert "sms_failed" in kinds


def test_purge_removes_old_trips():
    jid = make()
    assert journeys.purge(7, now=T0 + 8 * 86400) == 1
    assert journeys.find(jid) is None
    assert db.query("SELECT * FROM sms WHERE journey_id=?", (jid,)) == []
