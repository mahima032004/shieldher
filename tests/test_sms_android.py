import base64
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import sms  # noqa: E402


class FakeGateway(BaseHTTPRequestHandler):
    """Behaves like the SMS Gateway for Android local server."""

    received = []
    reply_code = 202

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length).decode())
        auth = self.headers.get("Authorization", "")
        FakeGateway.received.append({"path": self.path, "body": body, "auth": auth})
        expected = "Basic " + base64.b64encode(b"sms:secret123").decode()
        if auth != expected:
            self.send_response(401)
            self.end_headers()
            return
        code = FakeGateway.reply_code
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        if code >= 400:
            self.wfile.write(json.dumps({"message": "invalid phone number"}).encode())
        else:
            self.wfile.write(json.dumps({"id": "abc", "state": "Pending"}).encode())

    def log_message(self, *args):
        pass


@pytest.fixture()
def gateway():
    FakeGateway.received = []
    FakeGateway.reply_code = 202
    server = HTTPServer(("127.0.0.1", 0), FakeGateway)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    yield "http://127.0.0.1:%d/message" % server.server_port
    server.shutdown()
    sms.configure("demo")


def test_sends_text_and_number_with_basic_auth(gateway):
    sms.configure("android", android_url=gateway, android_user="sms", android_password="secret123")
    assert sms.provider_name() == "android"
    status, error = sms.send("+919876543210", "ShieldHer ALERT: test")
    assert (status, error) == ("sent", None)
    req = FakeGateway.received[0]
    assert req["path"] == "/message"
    assert req["body"] == {"textMessage": {"text": "ShieldHer ALERT: test"}, "phoneNumbers": ["+919876543210"]}


def test_wrong_password_is_reported(gateway):
    sms.configure("android", android_url=gateway, android_user="sms", android_password="nope")
    status, error = sms.send("+919876543210", "hi")
    assert status == "failed"
    assert "username or password" in error


def test_gateway_error_message_is_reported(gateway):
    FakeGateway.reply_code = 400
    sms.configure("android", android_url=gateway, android_user="sms", android_password="secret123")
    status, error = sms.send("+919876543210", "hi")
    assert status == "failed"
    assert error == "invalid phone number"


def test_phone_unreachable_is_reported():
    sms.configure("android", android_url="http://127.0.0.1:9/message", android_user="u", android_password="p")
    status, error = sms.send("+919876543210", "hi")
    sms.configure("demo")
    assert status == "failed"
    assert "Could not reach the phone" in error


def test_missing_credentials_fail_fast():
    with pytest.raises(ValueError):
        sms.configure("android", android_url="", android_user="", android_password="")
    sms.configure("demo")


def test_url_without_scheme_and_default_cloud():
    s = sms.AndroidGatewaySender("192.168.1.20:8080/message", "u", "p")
    assert s.url == "http://192.168.1.20:8080/message"
    s = sms.AndroidGatewaySender("", "u", "p")
    assert s.url == "https://api.sms-gate.app/3rdparty/v1/message"
