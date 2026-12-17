"""SMS delivery.

demo:    nothing leaves the server. Messages are stored and shown on the
         contact's demo inbox page. Default, so the project runs without
         any account.
android: real SMS, free, sent from your own Android phone's SIM through
         the open source SMS Gateway for Android app.
twilio:  real SMS through the paid Twilio REST API.
"""

import base64
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("shieldher.sms")


class DemoSender:
    name = "demo"

    def send(self, to, body):
        log.info("[demo sms] to %s: %s", to, body)
        return "shown", None


class TwilioSender:
    name = "twilio"

    def __init__(self, account_sid, auth_token, from_number):
        if not (account_sid and auth_token and from_number):
            raise ValueError(
                "SMS_PROVIDER=twilio needs TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_FROM"
            )
        self.sid = account_sid
        self.token = auth_token
        self.from_number = from_number

    def send(self, to, body):
        url = "https://api.twilio.com/2010-04-01/Accounts/%s/Messages.json" % self.sid
        data = urllib.parse.urlencode({"To": to, "From": self.from_number, "Body": body}).encode()
        auth = base64.b64encode(("%s:%s" % (self.sid, self.token)).encode()).decode()
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Authorization", "Basic " + auth)
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                payload = json.loads(resp.read().decode() or "{}")
                if payload.get("error_code"):
                    return "failed", str(payload.get("error_message") or payload.get("error_code"))
                return "sent", None
        except urllib.error.HTTPError as e:
            try:
                payload = json.loads(e.read().decode() or "{}")
                msg = payload.get("message") or str(e)
            except ValueError:
                msg = str(e)
            log.warning("Twilio error: %s", msg)
            return "failed", msg
        except Exception as e:  # network down, DNS, timeout
            log.warning("Twilio request failed: %s", e)
            return "failed", "Could not reach the SMS provider (%s)" % e.__class__.__name__


class AndroidGatewaySender:
    """Free option: an Android phone running the open source
    "SMS Gateway for Android" app sends each SMS from its own SIM.

    Local mode:  http://<phone-ip>:8080/message  (phone and server on the same Wi-Fi)
    Cloud mode:  https://api.sms-gate.app/3rdparty/v1/message
    Both use HTTP Basic auth with the username and password shown in the app.
    """

    name = "android"
    CLOUD_URL = "https://api.sms-gate.app/3rdparty/v1/message"

    def __init__(self, url, username, password):
        if not (username and password):
            raise ValueError(
                "SMS_PROVIDER=android needs ANDROID_SMS_USER and ANDROID_SMS_PASSWORD"
                " (shown in the SMS Gateway app)"
            )
        self.url = (url or self.CLOUD_URL).strip()
        if not self.url.startswith(("http://", "https://")):
            self.url = "http://" + self.url
        self.auth = base64.b64encode(("%s:%s" % (username, password)).encode()).decode()

    def send(self, to, body):
        payload = json.dumps({"textMessage": {"text": body}, "phoneNumbers": [to]}).encode()
        req = urllib.request.Request(self.url, data=payload, method="POST")
        req.add_header("Authorization", "Basic " + self.auth)
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                resp.read()
                return "sent", None
        except urllib.error.HTTPError as e:
            try:
                raw = e.read().decode(errors="replace")
                data = json.loads(raw or "{}")
                msg = data.get("message") or data.get("error") or raw or str(e)
            except ValueError:
                msg = str(e)
            if e.code == 401:
                msg = "Wrong username or password for the SMS Gateway app"
            log.warning("Android gateway error %s: %s", e.code, msg)
            return "failed", str(msg)[:300]
        except Exception as e:  # phone off, wrong IP, no network
            log.warning("Android gateway unreachable: %s", e)
            return "failed", "Could not reach the phone running SMS Gateway (%s)" % e.__class__.__name__


_sender = DemoSender()


def configure(provider, **kwargs):
    global _sender
    provider = (provider or "demo").strip().lower()
    if provider in ("demo", "console", ""):
        _sender = DemoSender()
    elif provider == "twilio":
        _sender = TwilioSender(
            kwargs.get("account_sid"), kwargs.get("auth_token"), kwargs.get("from_number")
        )
    elif provider == "android":
        _sender = AndroidGatewaySender(
            kwargs.get("android_url"), kwargs.get("android_user"), kwargs.get("android_password")
        )
    else:
        raise ValueError("Unknown SMS_PROVIDER %r. Use demo, android or twilio." % provider)


def provider_name():
    return _sender.name


def send(to, body):
    """Returns (status, error). status is shown, sent or failed."""
    return _sender.send(to, body)
