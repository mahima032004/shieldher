"""ShieldHer: trip check-ins that text someone you trust when you do not answer.

Run locally:   python app.py
Production:    gunicorn app:app --workers 1 --threads 8 --bind 0.0.0.0:$PORT
"""

import datetime
import logging
import os
import secrets
import time

from flask import Flask, abort, jsonify, render_template, request, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix

from core import db, journeys, messages, risk, sms, watcher

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _env_bool(name, default):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _load_dotenv():
    """Read a local .env file if present, without overriding real env vars."""
    path = os.path.join(BASE_DIR, ".env")
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def create_app(overrides=None):
    _load_dotenv()
    app = Flask(__name__)
    app.config.update(
        APP_NAME=os.environ.get("APP_NAME", "ShieldHer"),
        MAKER_NAME=os.environ.get("MAKER_NAME", "Mahima Yadav"),
        MAKER_EMAIL=os.environ.get("MAKER_EMAIL", "mahimayadav6627@gmail.com"),
        MAKER_GITHUB=os.environ.get("MAKER_GITHUB", "https://github.com/mahima032004"),
        PRIVACY_CONTACT=os.environ.get("PRIVACY_CONTACT", ""),
        POLICY_UPDATED=os.environ.get("POLICY_UPDATED", ""),
        DATABASE_PATH=os.environ.get(
            "DATABASE_PATH", os.path.join(BASE_DIR, "instance", "shieldher.db")
        ),
        TIMEZONE=os.environ.get("TIMEZONE", "Asia/Kolkata"),
        RETENTION_DAYS=int(os.environ.get("RETENTION_DAYS", "7")),
        PUBLIC_BASE_URL=os.environ.get("PUBLIC_BASE_URL", "").rstrip("/"),
        SEND_START_SMS=_env_bool("SEND_START_SMS", True),
        SMS_PROVIDER=os.environ.get("SMS_PROVIDER", "demo"),
        TWILIO_ACCOUNT_SID=os.environ.get("TWILIO_ACCOUNT_SID", ""),
        TWILIO_AUTH_TOKEN=os.environ.get("TWILIO_AUTH_TOKEN", ""),
        TWILIO_FROM=os.environ.get("TWILIO_FROM", ""),
        ANDROID_SMS_URL=os.environ.get("ANDROID_SMS_URL", ""),
        ANDROID_SMS_USER=os.environ.get("ANDROID_SMS_USER", ""),
        ANDROID_SMS_PASSWORD=os.environ.get("ANDROID_SMS_PASSWORD", ""),
        START_WATCHER=_env_bool("START_WATCHER", True),
        TESTING=False,
    )
    if overrides:
        app.config.update(overrides)

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    messages.set_timezone(app.config["TIMEZONE"])
    sms.configure(
        app.config["SMS_PROVIDER"],
        account_sid=app.config["TWILIO_ACCOUNT_SID"],
        auth_token=app.config["TWILIO_AUTH_TOKEN"],
        from_number=app.config["TWILIO_FROM"],
        android_url=app.config["ANDROID_SMS_URL"],
        android_user=app.config["ANDROID_SMS_USER"],
        android_password=app.config["ANDROID_SMS_PASSWORD"],
    )
    db.init(app.config["DATABASE_PATH"])

    if app.config["START_WATCHER"] and not app.config["TESTING"]:
        watcher.start(retention_days=app.config["RETENTION_DAYS"])

    register_routes(app)
    return app


def _base_url(app):
    return app.config["PUBLIC_BASE_URL"] or request.host_url.rstrip("/")


def _example_trip(app):
    """One example trip, written with the real SMS templates, for the
    landing page. Times are fixed so the story reads the same every day."""
    tz = messages._tz
    today = datetime.datetime.now(tz).replace(hour=21, minute=30, second=0, microsecond=0)
    start = today.timestamp()
    j = {
        "traveller_name": "Ananya",
        "contact_name": "Maa",
        "dest_label": "India Gate",
        "mode": "auto",
        "expected_s": 12 * 60,
        "started_at": start,
        "base_url": _base_url(app),
        "contact_token": "k3Vq9xLmT2Pa",
        "checkin_reason": "Has not moved for 8 minutes",
        "last_lat": 28.61902,
        "last_lng": 77.22341,
        "last_fix_at": start + 17 * 60,
        "last_seen": start + 17 * 60,
    }
    return {
        "traveller": j["traveller_name"],
        "contact": j["contact_name"],
        "dest": j["dest_label"],
        "eta": messages.clock(start + 12 * 60),
        "check_reason": j["checkin_reason"],
        "check_clock": messages.clock(start + 17 * 60),
        "deadline": messages.clock(start + 19 * 60),
        "started_sms": messages.started(j),
        "started_clock": messages.clock(start),
        "alert_sms": messages.alert(j, "no_response", start + 19 * 60),
        "alert_clock": messages.clock(start + 19 * 60),
        "arrived_sms": messages.arrived(j, start + 12 * 60),
        "arrived_clock": messages.clock(start + 12 * 60),
    }


# Real photos from Unsplash, free under the Unsplash License, loaded from
# Unsplash's image server. Put your own file in static/photos/<key>.jpg
# (or .jpeg, .png, .webp) to replace one; local files always win.
UNSPLASH_IMG = "https://images.unsplash.com/{id}?auto=format&fit=crop&w={w}&h={h}&q=70"

FEATURE_PHOTO = {
    "key": "ride",
    "unsplash_id": "photo-1703715154512-04910214ae8d",
    "alt": "A young woman in a blue jacket talking on her phone",
    "credit": "Vishal Bhutani",
    "page": "https://unsplash.com/photos/a-woman-in-a-blue-jacket-talking-on-a-cell-phone-3jFGJZDDFkk",
    "w": 900, "h": 1100,
}

PHOTO_SLOTS = [
    {
        "key": "auto",
        "title": "Auto rides",
        "text": "Share the trip before you sit in. If the auto stops where it shouldn't, ShieldHer asks if you're okay.",
        "unsplash_id": "photo-1594761047831-e95256994bcc",
        "alt": "An auto-rickshaw on a busy market street in Khajuraho",
        "credit": "Belle Maluf",
        "page": "https://unsplash.com/photos/black-auto-rickshaw-on-road-during-daytime-qiZNQ6gWRwY",
    },
    {
        "key": "cab",
        "title": "Cabs",
        "text": "Book the cab, then start a trip to the same place. If the cab starts heading away from where you're going, ShieldHer checks on you.",
        "unsplash_id": "photo-1585987527720-8a176a0c26c3",
        "alt": "A yellow taxi parked by the road in Kolkata",
        "credit": "Vidisha Negi",
        "page": "https://unsplash.com/photos/yellow-car-parked-on-the-side-of-the-road-during-daytime-OqSFJsGWAZ4",
    },
    {
        "key": "metro",
        "title": "Metro and trains",
        "text": "Signal drops underground, so metro trips get a longer quiet window and no stop checks at every station.",
        "unsplash_id": "photo-1539559633947-2765c7164320",
        "alt": "A woman travelling on a train in India",
        "credit": "davide ragusa",
        "page": "https://unsplash.com/photos/woman-on-bus-GnIBuQUECGE",
    },
]
PHOTO_EXTS = (".jpg", ".jpeg", ".png", ".webp")


def _photo(slot, w=900, h=675):
    """Local file if the owner added one, otherwise the Unsplash photo."""
    folder = os.path.join(BASE_DIR, "static", "photos")
    for ext in PHOTO_EXTS:
        if os.path.isfile(os.path.join(folder, slot["key"] + ext)):
            return {"src": "/static/photos/" + slot["key"] + ext, "credit": None, "page": None}
    return {
        "src": UNSPLASH_IMG.format(id=slot["unsplash_id"], w=slot.get("w", w), h=slot.get("h", h)),
        "credit": slot["credit"],
        "page": slot["page"],
    }


def _photo_cards():
    cards = []
    for slot in PHOTO_SLOTS:
        card = dict(slot)
        card.update(_photo(slot))
        cards.append(card)
    return cards


def _feature_photo():
    f = dict(FEATURE_PHOTO)
    f.update(_photo(FEATURE_PHOTO))
    return f


def register_routes(app):
    @app.context_processor
    def inject():
        return {
            "app_name": app.config["APP_NAME"],
            "maker_name": app.config["MAKER_NAME"],
            "maker_email": app.config["MAKER_EMAIL"],
            "maker_github": app.config["MAKER_GITHUB"],
            "github_handle": app.config["MAKER_GITHUB"].rstrip("/").rsplit("/", 1)[-1],
            "sms_demo": sms.provider_name() == "demo",
            "retention_days": app.config["RETENTION_DAYS"],
            "privacy_contact": app.config["PRIVACY_CONTACT"] or app.config["MAKER_EMAIL"],
            "policy_updated": app.config["POLICY_UPDATED"],
            "year": datetime.date.today().year,
        }

    @app.after_request
    def headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault(
            "Permissions-Policy", "geolocation=(self), camera=(), microphone=()"
        )
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "img-src 'self' data: https://tile.openstreetmap.org https://images.unsplash.com; "
            "connect-src 'self' https://nominatim.openstreetmap.org; "
            "style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; font-src 'self'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'",
        )
        if request.path.startswith("/api/") or request.path.startswith("/t/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ------------------------------------------------------------ pages

    @app.get("/")
    def landing():
        return render_template(
            "landing.html", ex=_example_trip(app), cards=_photo_cards(), feature=_feature_photo()
        )

    @app.get("/app")
    def trip_app():
        demo = request.args.get("demo") == "1"
        return render_template("app.html", demo=demo, modes=risk.MODES)

    @app.get("/t/<token>")
    def track(token):
        j = journeys.find_by_token(token)
        if j is None:
            abort(404)
        return render_template("track.html", token=token, j=j)

    @app.get("/t/<token>/inbox")
    def inbox(token):
        j = journeys.find_by_token(token)
        if j is None:
            abort(404)
        return render_template("inbox.html", token=token, j=j)

    @app.get("/privacy")
    def privacy():
        return render_template("privacy.html")

    @app.get("/terms")
    def terms():
        return render_template("terms.html")

    @app.get("/favicon.ico")
    def favicon():
        return send_from_directory(os.path.join(BASE_DIR, "static", "icons"), "favicon.ico")

    @app.get("/healthz")
    def health():
        return {"ok": True, "sms": sms.provider_name()}

    @app.errorhandler(404)
    def not_found(_e):
        if request.path.startswith("/api/"):
            return jsonify(error="Not found."), 404
        return render_template("404.html"), 404

    # ------------------------------------------------------------ API

    @app.errorhandler(journeys.InputError)
    def bad_input(e):
        return jsonify(error=str(e)), 400

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise journeys.InputError("Request body must be JSON.")
        return data

    def owned(jid):
        j = journeys.find(jid)
        if j is None:
            abort(404)
        key = request.headers.get("X-Owner-Key", "")
        if not secrets.compare_digest(key.encode(), j["owner_key"].encode()):
            abort(403)
        return j

    @app.errorhandler(403)
    def forbidden(_e):
        return jsonify(error="This trip belongs to another device."), 403

    @app.get("/api/estimate")
    def api_estimate():
        a = request.args
        return journeys.estimate(a.get("olat"), a.get("olng"), a.get("dlat"), a.get("dlng"), a.get("mode"))

    @app.post("/api/journeys")
    def api_create():
        ids = journeys.create(
            body(), _base_url(app), send_start_sms=app.config["SEND_START_SMS"]
        )
        j = journeys.find(ids["id"])
        return {"id": ids["id"], "owner_key": ids["owner_key"], "state": journeys.owner_view(j)}, 201

    @app.get("/api/journeys/<jid>")
    def api_state(jid):
        return journeys.owner_view(owned(jid))

    @app.post("/api/journeys/<jid>/ping")
    def api_ping(jid):
        owned(jid)
        data = request.get_json(silent=True) or {}
        j = journeys.ping(jid, data.get("lat"), data.get("lng"), data.get("acc"))
        return journeys.owner_view(j)

    @app.post("/api/journeys/<jid>/safe")
    def api_safe(jid):
        owned(jid)
        return journeys.owner_view(journeys.mark_safe(jid))

    @app.post("/api/journeys/<jid>/help")
    def api_help(jid):
        owned(jid)
        return journeys.owner_view(journeys.need_help(jid))

    @app.post("/api/journeys/<jid>/arrived")
    def api_arrived(jid):
        owned(jid)
        return journeys.owner_view(journeys.mark_arrived(jid))

    @app.post("/api/journeys/<jid>/end")
    def api_end(jid):
        owned(jid)
        return journeys.owner_view(journeys.end(jid))

    @app.get("/api/track/<token>")
    def api_track(token):
        j = journeys.find_by_token(token)
        if j is None:
            abort(404)
        return journeys.contact_view(j)

    @app.get("/api/track/<token>/sms")
    def api_inbox(token):
        j = journeys.find_by_token(token)
        if j is None:
            abort(404)
        return journeys.inbox_view(j)


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    print("ShieldHer running on http://127.0.0.1:%d  (SMS mode: %s)" % (port, sms.provider_name()))
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)
