"""The exact SMS texts ShieldHer sends. The landing page shows these too,
so what people read on the site is what their contact will receive."""

import datetime
from zoneinfo import ZoneInfo

from . import risk

_tz = ZoneInfo("Asia/Kolkata")


def set_timezone(name):
    global _tz
    _tz = ZoneInfo(name)


def clock(ts):
    """12 hour clock in the configured timezone, like 10:42 pm."""
    dt = datetime.datetime.fromtimestamp(ts, _tz)
    hour = dt.hour % 12 or 12
    return "%d:%02d %s" % (hour, dt.minute, "am" if dt.hour < 12 else "pm")


def maps_link(lat, lng):
    return "https://maps.google.com/?q=%.5f,%.5f" % (lat, lng)


def track_link(base_url, token):
    return base_url.rstrip("/") + "/t/" + token


def _last_place(j):
    if j["last_lat"] is None:
        return "Location not shared yet."
    return "Last location %s (at %s)." % (
        maps_link(j["last_lat"], j["last_lng"]),
        clock(j["last_fix_at"] or j["last_seen"]),
    )


def started(j):
    mins = int(round(j["expected_s"] / 60.0))
    return (
        "ShieldHer: %s started a trip to %s %s. Expected in about %d min, by %s. "
        "Live status: %s"
        % (
            j["traveller_name"],
            j["dest_label"],
            risk.MODES[j["mode"]]["label"],
            mins,
            clock(j["started_at"] + j["expected_s"]),
            track_link(j["base_url"], j["contact_token"]),
        )
    )


def alert(j, kind, now):
    name = j["traveller_name"]
    if kind == "no_response":
        what = "%s did not answer a safety check at %s (%s)." % (
            name,
            clock(now),
            (j["checkin_reason"] or "trip needed attention").lower(),
        )
    elif kind == "offline":
        what = "%s's phone has not been reachable since %s, during the trip to %s." % (
            name,
            clock(j["last_seen"]),
            j["dest_label"],
        )
    elif kind == "help":
        what = "%s pressed I need help at %s." % (name, clock(now))
    else:
        what = "%s needs attention (%s)." % (name, kind)
    return "ShieldHer ALERT: %s %s Live status: %s If you cannot reach %s, call 112." % (
        what,
        _last_place(j),
        track_link(j["base_url"], j["contact_token"]),
        name,
    )


def safe_again(j, now):
    return "ShieldHer: %s checked in as safe at %s. Live status: %s" % (
        j["traveller_name"],
        clock(now),
        track_link(j["base_url"], j["contact_token"]),
    )


def arrived(j, now):
    return "ShieldHer: %s reached %s at %s." % (j["traveller_name"], j["dest_label"], clock(now))


def ended(j, now):
    return "ShieldHer: %s ended trip sharing at %s, before reaching %s." % (
        j["traveller_name"],
        clock(now),
        j["dest_label"],
    )


def self_help_text(name, lat, lng):
    """Text for the 'send from my own phone' fallback button."""
    if lat is None:
        return "I need help. Please call me. (sent from ShieldHer)"
    return "I need help. My last location: %s (sent from ShieldHer)" % maps_link(lat, lng)
