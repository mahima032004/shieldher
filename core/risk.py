"""Trip timing and delay detection.

Everything in this module is a pure function so it can be unit tested
without a database or a clock.
"""

import math

EARTH_RADIUS_M = 6371000.0

# Average door-to-door speeds for Indian city traffic, in km/h.
# These only seed the estimate. The traveller can change the expected
# time before starting, because she knows her own route best.
MODES = {
    "walk": {"label": "on foot", "speed_kmh": 4.5, "road_factor": 1.3, "overhead_s": 0},
    "auto": {"label": "by auto", "speed_kmh": 18.0, "road_factor": 1.35, "overhead_s": 120},
    "cab": {"label": "by cab", "speed_kmh": 22.0, "road_factor": 1.35, "overhead_s": 180},
    "bus": {"label": "by bus", "speed_kmh": 15.0, "road_factor": 1.35, "overhead_s": 600},
    "metro": {"label": "by metro", "speed_kmh": 32.0, "road_factor": 1.2, "overhead_s": 600},
}

# How long someone can stay in one place before ShieldHer asks if she is
# safe. Metro is None because GPS is unreliable underground and trains
# stop at every station, so stops there are normal.
STALL_SECONDS = {"walk": 300, "auto": 480, "cab": 480, "bus": 600, "metro": None}

# How long the phone can go silent (no internet, app closed) before the
# server alerts the contact on its own. Metro gets longer because tunnels
# drop the connection for minutes at a time.
OFFLINE_SECONDS = {"walk": 600, "auto": 600, "cab": 600, "bus": 600, "metro": 1200}

CHECKIN_SECONDS = 120          # time to answer "Are you safe?"
QUIET_AFTER_CHECKIN_S = 300    # no new check for this long after "I'm safe"

# Compressed timings so the whole story fits in a 90 second live demo.
DEMO = {"stall_s": 20, "checkin_s": 30, "offline_s": 25, "quiet_s": 30}

ARRIVAL_RADIUS_M = 150         # inside this distance counts as reached
MIN_TRIP_M = 200               # refuse trips shorter than this
MAX_TRIP_M = 300000            # refuse trips longer than 300 km
USABLE_ACCURACY_M = 100        # ignore fixes worse than this for movement
MOVE_THRESHOLD_M = 60          # moving less than this is "not moving"


def haversine_m(lat1, lng1, lat2, lng2):
    """Great circle distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def expected_seconds(distance_m, mode):
    """Rough door-to-door time for a straight-line distance."""
    m = MODES[mode]
    road_m = distance_m * m["road_factor"]
    travel_s = road_m / (m["speed_kmh"] * 1000 / 3600)
    total = travel_s + m["overhead_s"]
    # Round up to whole minutes, never less than 5 minutes.
    return max(300, int(math.ceil(total / 60.0)) * 60)


def buffer_seconds(expected_s):
    """Grace period before a trip counts as late: 30 percent, at least 5 min."""
    return max(300, int(math.ceil(expected_s * 0.3 / 60.0)) * 60)


def thresholds(mode, demo):
    """Timing rules stored on a journey when it starts."""
    if demo:
        return {
            "stall_s": DEMO["stall_s"],
            "checkin_s": DEMO["checkin_s"],
            "offline_s": DEMO["offline_s"],
            "quiet_s": DEMO["quiet_s"],
        }
    return {
        "stall_s": STALL_SECONDS[mode],
        "checkin_s": CHECKIN_SECONDS,
        "offline_s": OFFLINE_SECONDS[mode],
        "quiet_s": QUIET_AFTER_CHECKIN_S,
    }


def away_margin_m(trip_distance_m):
    """How much further from the destination than her closest point
    she must get before it counts as heading the wrong way."""
    return max(500.0, 0.25 * trip_distance_m)


def describe_seconds(seconds):
    seconds = int(round(seconds))
    if seconds < 60:
        return "%d second%s" % (seconds, "" if seconds == 1 else "s")
    minutes = int(round(seconds / 60.0))
    return "%d minute%s" % (minutes, "" if minutes == 1 else "s")


def evaluate(j, now):
    """Decide whether an active trip needs attention.

    `j` is a mapping with the journey columns. Returns None, or a dict
    with "kind" in {"arrived", "away", "stalled", "overdue"} and a
    plain-language "reason".
    """
    if j["last_lat"] is None:
        return None

    remaining = haversine_m(j["last_lat"], j["last_lng"], j["dest_lat"], j["dest_lng"])
    if remaining <= ARRIVAL_RADIUS_M:
        return {"kind": "arrived", "reason": "Reached the destination"}

    if j["status"] != "active":
        return None
    if j["quiet_until"] and now < j["quiet_until"]:
        return None

    if j["min_remaining"] is not None:
        if remaining - j["min_remaining"] > away_margin_m(j["distance_m"]):
            return {
                "kind": "away",
                "reason": "Moving away from the destination",
            }

    if j["stall_s"] and j["anchor_at"] is not None:
        still_for = now - j["anchor_at"]
        if still_for >= j["stall_s"]:
            return {
                "kind": "stalled",
                "reason": "Has not moved for %s" % describe_seconds(still_for),
            }

    due = j["started_at"] + j["expected_s"] + j["buffer_s"]
    if j["overdue_after"]:
        due = max(due, j["overdue_after"])
    if now >= due:
        late_by = now - (j["started_at"] + j["expected_s"])
        return {
            "kind": "overdue",
            "reason": "Running %s later than expected" % describe_seconds(late_by),
        }

    return None
