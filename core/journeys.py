"""Journey lifecycle.

Status values:
  active    trip running, nothing wrong
  checking  ShieldHer asked "Are you safe?" and is waiting for an answer
  alert     contact has been sent an alert SMS
  arrived   reached the destination (trip closed)
  ended     traveller stopped sharing (trip closed)

The server owns the trip clock. The phone only reports positions and
answers. That is why alerts still go out when the phone loses internet.
"""

import re
import secrets
import time
import uuid

from . import db, messages, risk, sms

OPEN = ("active", "checking", "alert")
NAME_MAX = 40
PLACE_MAX = 80


class InputError(ValueError):
    """Something the user typed is not usable. Message is shown as is."""


# ---------------------------------------------------------------- helpers

def normalise_phone(raw):
    if raw is None:
        raise InputError("Enter your contact's mobile number.")
    s = re.sub(r"[\s\-().]", "", str(raw))
    if s.startswith("00"):
        s = "+" + s[2:]
    if s.startswith("+"):
        digits = s[1:]
        if not digits.isdigit() or not (8 <= len(digits) <= 15):
            raise InputError("That phone number does not look right. Check the digits.")
        return "+" + digits
    if s.startswith("0") and len(s) == 11:
        s = s[1:]
    if s.isdigit() and len(s) == 12 and s.startswith("91"):
        s = s[2:]
    if s.isdigit() and len(s) == 10 and s[0] in "6789":
        return "+91" + s
    raise InputError(
        "Enter a 10 digit Indian mobile number, or a number with country code like +44..."
    )


def _clean_text(value, field, max_len):
    s = re.sub(r"\s+", " ", str(value or "")).strip()
    if not s:
        raise InputError("Enter %s." % field)
    if len(s) > max_len:
        raise InputError("Keep %s under %d characters." % (field, max_len))
    return s


def _coord(value, kind):
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise InputError("Location is missing. Set it on the map.")
    limit = 90 if kind == "lat" else 180
    if not (-limit <= v <= limit) or v != v:
        raise InputError("Location is not valid. Set it on the map again.")
    return v


def _event(con, jid, now, kind, text):
    con.execute(
        "INSERT INTO events (journey_id, ts, kind, text) VALUES (?,?,?,?)",
        (jid, now, kind, text),
    )


def _get(con, jid):
    return con.execute("SELECT * FROM journeys WHERE id = ?", (jid,)).fetchone()


def _send(jid, kind, to, body, now):
    """Send an SMS and record the outcome. Call outside transactions."""
    status, error = sms.send(to, body)
    with db.transaction() as con:
        con.execute(
            "INSERT INTO sms (journey_id, ts, kind, to_number, body, provider, status, error)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (jid, now, kind, to, body, sms.provider_name(), status, error),
        )
        if status == "failed":
            _event(con, jid, now, "sms_failed", "SMS could not be sent: %s" % error)
    return status, error


# ---------------------------------------------------------------- estimate

def estimate(origin_lat, origin_lng, dest_lat, dest_lng, mode):
    if mode not in risk.MODES:
        raise InputError("Choose how you are travelling.")
    o_lat, o_lng = _coord(origin_lat, "lat"), _coord(origin_lng, "lng")
    d_lat, d_lng = _coord(dest_lat, "lat"), _coord(dest_lng, "lng")
    dist = risk.haversine_m(o_lat, o_lng, d_lat, d_lng)
    return {"distance_m": round(dist), "expected_min": risk.expected_seconds(dist, mode) // 60}


# ---------------------------------------------------------------- create

def create(data, base_url, now=None, send_start_sms=True):
    now = time.time() if now is None else now
    traveller = _clean_text(data.get("traveller_name"), "your name", NAME_MAX)
    contact = _clean_text(data.get("contact_name"), "your contact's name", NAME_MAX)
    phone = normalise_phone(data.get("contact_phone"))
    dest_label = _clean_text(data.get("dest_label"), "where you are going", PLACE_MAX)
    mode = data.get("mode")
    if mode not in risk.MODES:
        raise InputError("Choose how you are travelling.")
    o_lat, o_lng = _coord(data.get("origin_lat"), "lat"), _coord(data.get("origin_lng"), "lng")
    d_lat, d_lng = _coord(data.get("dest_lat"), "lat"), _coord(data.get("dest_lng"), "lng")
    demo = bool(data.get("demo"))

    dist = risk.haversine_m(o_lat, o_lng, d_lat, d_lng)
    if dist < risk.MIN_TRIP_M:
        raise InputError("Your destination is less than 200 m away. Pick a place further off.")
    if dist > risk.MAX_TRIP_M:
        raise InputError("Trips longer than 300 km are not supported.")

    try:
        expected_min = int(data.get("expected_min") or 0)
    except (TypeError, ValueError):
        raise InputError("Expected time must be a number of minutes.")
    if expected_min <= 0:
        expected_min = risk.expected_seconds(dist, mode) // 60
    if not (5 <= expected_min <= 600):
        raise InputError("Expected time must be between 5 and 600 minutes.")
    expected_s = expected_min * 60
    th = risk.thresholds(mode, demo)

    jid = uuid.uuid4().hex
    owner_key = secrets.token_urlsafe(24)
    token = secrets.token_urlsafe(12)

    with db.transaction() as con:
        con.execute(
            """INSERT INTO journeys (
                id, owner_key, contact_token, base_url, traveller_name, contact_name,
                contact_phone, mode, dest_label, dest_lat, dest_lng, origin_lat, origin_lng,
                distance_m, expected_s, buffer_s, stall_s, checkin_s, offline_s, quiet_s,
                demo, status, started_at, last_seen, last_lat, last_lng, last_acc,
                last_fix_at, anchor_lat, anchor_lng, anchor_at, min_remaining
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                jid, owner_key, token, base_url, traveller, contact, phone, mode,
                dest_label, d_lat, d_lng, o_lat, o_lng, dist, expected_s,
                risk.buffer_seconds(expected_s), th["stall_s"], th["checkin_s"],
                th["offline_s"], th["quiet_s"], int(demo), "active", now, now,
                o_lat, o_lng, None, now, o_lat, o_lng, now, dist,
            ),
        )
        con.execute(
            "INSERT INTO positions (journey_id, ts, lat, lng, acc) VALUES (?,?,?,?,?)",
            (jid, now, o_lat, o_lng, None),
        )
        _event(con, jid, now, "started", "Started the trip to %s %s" % (
            dest_label, risk.MODES[mode]["label"]))
        j = _get(con, jid)

    if send_start_sms:
        _send(jid, "started", phone, messages.started(j), now)
    return {"id": jid, "owner_key": owner_key, "contact_token": token}


# ---------------------------------------------------------------- updates from the phone

def _apply_position(con, j, lat, lng, acc, now):
    """Store a fix and move the stillness anchor if she has moved."""
    con.execute(
        "INSERT INTO positions (journey_id, ts, lat, lng, acc) VALUES (?,?,?,?,?)",
        (j["id"], now, lat, lng, acc),
    )
    updates = {"last_lat": lat, "last_lng": lng, "last_acc": acc, "last_fix_at": now}
    usable = acc is None or acc <= risk.USABLE_ACCURACY_M
    if usable:
        moved = risk.haversine_m(lat, lng, j["anchor_lat"], j["anchor_lng"])
        if moved > max(risk.MOVE_THRESHOLD_M, 2 * (acc or 0)):
            updates.update(anchor_lat=lat, anchor_lng=lng, anchor_at=now)
        remaining = risk.haversine_m(lat, lng, j["dest_lat"], j["dest_lng"])
        if j["min_remaining"] is None or remaining < j["min_remaining"]:
            updates["min_remaining"] = remaining
    cols = ", ".join("%s = ?" % k for k in updates)
    con.execute("UPDATE journeys SET %s WHERE id = ?" % cols, (*updates.values(), j["id"]))


def _start_check(con, j, reason, now):
    deadline = now + j["checkin_s"]
    cur = con.execute(
        "UPDATE journeys SET status = 'checking', checkin_deadline = ?, checkin_reason = ?"
        " WHERE id = ? AND status = 'active'",
        (deadline, reason, j["id"]),
    )
    if cur.rowcount:
        _event(con, j["id"], now, "check", "Safety check: %s" % reason.lower())


def _close(con, j, status, now, text):
    cur = con.execute(
        "UPDATE journeys SET status = ?, ended_at = ?, checkin_deadline = NULL"
        " WHERE id = ? AND status IN ('active','checking','alert')",
        (status, now, j["id"]),
    )
    if cur.rowcount:
        _event(con, j["id"], now, status, text)
    return bool(cur.rowcount)


def ping(jid, lat=None, lng=None, acc=None, now=None):
    """Called by the phone every few seconds, with or without a location."""
    now = time.time() if now is None else now
    send_arrival = None
    with db.transaction() as con:
        j = _get(con, jid)
        if j is None:
            return None
        if j["status"] not in OPEN:
            return j
        con.execute("UPDATE journeys SET last_seen = ? WHERE id = ?", (now, jid))
        if lat is not None and lng is not None:
            lat, lng = _coord(lat, "lat"), _coord(lng, "lng")
            try:
                acc = None if acc is None else max(0.0, float(acc))
            except (TypeError, ValueError):
                acc = None
            _apply_position(con, j, lat, lng, acc, now)
        j = _get(con, jid)
        verdict = risk.evaluate(j, now)
        if verdict and verdict["kind"] == "arrived":
            if _close(con, j, "arrived", now, "Reached %s" % j["dest_label"]):
                send_arrival = _get(con, jid)
        elif verdict:
            _start_check(con, j, verdict["reason"], now)
        j = _get(con, jid)
    if send_arrival is not None:
        _send(jid, "arrived", j["contact_phone"], messages.arrived(send_arrival, now), now)
    return j


def raise_alert(jid, kind, now=None):
    """Move a trip to alert and text the contact. Safe to call twice:
    only the first call sends. The conditions are re-checked inside the
    transaction, so an 'I'm safe' that lands a moment earlier wins."""
    now = time.time() if now is None else now
    labels = {
        "no_response": "No answer to the safety check. Alert sent",
        "offline": "Phone stopped responding. Alert sent",
        "help": "Pressed I need help. Alert sent",
    }
    conditions = {
        "no_response": ("status = 'checking' AND checkin_deadline IS NOT NULL"
                        " AND checkin_deadline <= ?", (now,)),
        "offline": ("status = 'active' AND last_seen <= ? - offline_s", (now,)),
        "help": ("status IN ('active','checking')", ()),
    }
    where, extra = conditions[kind]
    with db.transaction() as con:
        j = _get(con, jid)
        if j is None:
            return None
        cur = con.execute(
            "UPDATE journeys SET status = 'alert', alert_at = ?, alert_reason = ?,"
            " checkin_deadline = NULL WHERE id = ? AND " + where,
            (now, kind, jid, *extra),
        )
        if not cur.rowcount:
            return _get(con, jid)
        _event(con, jid, now, "alert", labels.get(kind, "Alert sent"))
        body = messages.alert(j, kind, now)
        phone = j["contact_phone"]
    _send(jid, "alert", phone, body, now)
    return db.query_one("SELECT * FROM journeys WHERE id = ?", (jid,))


def mark_safe(jid, now=None):
    """'I'm safe'. Clears a check, or cancels an alert with a follow-up SMS."""
    now = time.time() if now is None else now
    follow_up = None
    with db.transaction() as con:
        j = _get(con, jid)
        if j is None:
            return None
        if j["status"] not in ("checking", "alert", "active"):
            return j
        due = j["started_at"] + j["expected_s"] + j["buffer_s"]
        overdue_after = j["overdue_after"]
        if now >= max(due, overdue_after or 0):
            overdue_after = now + max(j["quiet_s"], j["buffer_s"])
        con.execute(
            """UPDATE journeys SET status = 'active', checkin_deadline = NULL,
               checkin_reason = NULL, quiet_until = ?, overdue_after = ?,
               anchor_lat = COALESCE(last_lat, anchor_lat),
               anchor_lng = COALESCE(last_lng, anchor_lng), anchor_at = ?,
               min_remaining = NULL, last_seen = ?
               WHERE id = ?""",
            (now + j["quiet_s"], overdue_after, now, now, jid),
        )
        if j["status"] == "alert":
            _event(con, jid, now, "safe", "Checked in as safe after the alert")
            follow_up = _get(con, jid)
        elif j["status"] == "checking":
            _event(con, jid, now, "safe", "Answered: I'm safe")
        j = _get(con, jid)
    if follow_up is not None:
        _send(jid, "safe", j["contact_phone"], messages.safe_again(follow_up, now), now)
    return j


def need_help(jid, now=None):
    return raise_alert(jid, "help", now)


def mark_arrived(jid, now=None):
    now = time.time() if now is None else now
    with db.transaction() as con:
        j = _get(con, jid)
        if j is None:
            return None
        closed = _close(con, j, "arrived", now, "Marked as reached %s" % j["dest_label"])
        j = _get(con, jid)
    if closed:
        _send(jid, "arrived", j["contact_phone"], messages.arrived(j, now), now)
    return j


def end(jid, now=None):
    now = time.time() if now is None else now
    with db.transaction() as con:
        j = _get(con, jid)
        if j is None:
            return None
        closed = _close(con, j, "ended", now, "Stopped sharing the trip")
        j = _get(con, jid)
    if closed:
        _send(jid, "ended", j["contact_phone"], messages.ended(j, now), now)
    return j


# ---------------------------------------------------------------- server clock

def tick(now=None):
    """Run by the background watcher every couple of seconds."""
    now = time.time() if now is None else now
    rows = db.query("SELECT * FROM journeys WHERE status IN ('active','checking')")
    for j in rows:
        if j["status"] == "checking" and j["checkin_deadline"] and now >= j["checkin_deadline"]:
            raise_alert(j["id"], "no_response", now)
        elif j["status"] == "active" and now - j["last_seen"] >= j["offline_s"]:
            raise_alert(j["id"], "offline", now)
        elif j["status"] == "active" and now - j["last_seen"] < min(60.0, j["offline_s"] / 2.0):
            # Only judge stillness or lateness on fresh data. When the
            # phone has gone quiet, the offline rule above decides.
            verdict = risk.evaluate(j, now)
            if verdict and verdict["kind"] in ("stalled", "overdue"):
                with db.transaction() as con:
                    fresh = _get(con, j["id"])
                    if fresh and fresh["status"] == "active":
                        again = risk.evaluate(fresh, now)
                        if again and again["kind"] in ("stalled", "overdue"):
                            _start_check(con, fresh, again["reason"], now)


def purge(retention_days, now=None):
    now = time.time() if now is None else now
    cutoff = now - retention_days * 86400
    with db.transaction() as con:
        cur = con.execute("DELETE FROM journeys WHERE started_at < ?", (cutoff,))
        return cur.rowcount


# ---------------------------------------------------------------- read models

def _events(jid):
    return [
        {"ts": r["ts"], "kind": r["kind"], "text": r["text"], "clock": messages.clock(r["ts"])}
        for r in db.query("SELECT * FROM events WHERE journey_id = ? ORDER BY id", (jid,))
    ]


def _path(jid, limit=600):
    rows = db.query(
        "SELECT lat, lng FROM (SELECT * FROM positions WHERE journey_id = ?"
        " ORDER BY id DESC LIMIT ?) ORDER BY id",
        (jid, limit),
    )
    return [[r["lat"], r["lng"]] for r in rows]


def _sms_list(jid):
    return [
        {
            "ts": r["ts"],
            "clock": messages.clock(r["ts"]),
            "kind": r["kind"],
            "to": r["to_number"],
            "body": r["body"],
            "provider": r["provider"],
            "status": r["status"],
            "error": r["error"],
        }
        for r in db.query("SELECT * FROM sms WHERE journey_id = ? ORDER BY id", (jid,))
    ]


def _common(j, now):
    return {
        "status": j["status"],
        "traveller_name": j["traveller_name"],
        "contact_name": j["contact_name"],
        "dest_label": j["dest_label"],
        "dest": [j["dest_lat"], j["dest_lng"]],
        "origin": [j["origin_lat"], j["origin_lng"]],
        "mode_label": risk.MODES[j["mode"]]["label"],
        "started_clock": messages.clock(j["started_at"]),
        "eta_clock": messages.clock(j["started_at"] + j["expected_s"]),
        "last": None if j["last_lat"] is None else [j["last_lat"], j["last_lng"]],
        "last_fix_clock": messages.clock(j["last_fix_at"]) if j["last_fix_at"] else None,
        "last_seen_clock": messages.clock(j["last_seen"]),
        "alert_clock": messages.clock(j["alert_at"]) if j["alert_at"] else None,
        "alert_reason": j["alert_reason"],
        "checkin_reason": j["checkin_reason"],
        "demo": bool(j["demo"]),
        "server_now": now,
    }


def owner_view(j, now=None):
    now = time.time() if now is None else now
    data = _common(j, now)
    data.update(
        id=j["id"],
        contact_token=j["contact_token"],
        contact_phone=j["contact_phone"],
        checkin_deadline=j["checkin_deadline"],
        checkin_s=j["checkin_s"],
        offline_s=j["offline_s"],
        last_seen=j["last_seen"],
        path=_path(j["id"]),
        events=_events(j["id"]),
        sms=_sms_list(j["id"]),
        self_help_text=messages.self_help_text(j["traveller_name"], j["last_lat"], j["last_lng"]),
    )
    return data


def contact_view(j, now=None):
    now = time.time() if now is None else now
    data = _common(j, now)
    data.update(path=_path(j["id"]), events=_events(j["id"]))
    return data


def inbox_view(j):
    return {
        "contact_name": j["contact_name"],
        "provider": sms.provider_name(),
        "messages": _sms_list(j["id"]),
    }


def find_by_token(token):
    return db.query_one("SELECT * FROM journeys WHERE contact_token = ?", (token,))


def find(jid):
    return db.query_one("SELECT * FROM journeys WHERE id = ?", (jid,))
