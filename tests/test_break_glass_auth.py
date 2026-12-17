import base64
import hashlib
import hmac
import re
import struct
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import db as database
from app.auth import staff
from app.auth.break_glass import hash_password, totp_counter, verify_password
from app.auth.oidc import OidcError, get_oidc
from app.config import get_settings
from app.main import app
from app.models import AuditLog, StaffLoginAttempt, StaffSession

USERNAME = "emergency-admin"
PASSWORD = "a very long emergency password"
TOTP_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"


def code_at(secret, counter):
    key = base64.b32decode(secret)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 15
    number = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7fffffff) % 1_000_000
    return f"{number:06d}"


def configure(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "break_glass_username", USERNAME)
    monkeypatch.setattr(settings, "break_glass_password_hash", hash_password(PASSWORD))
    monkeypatch.setattr(settings, "break_glass_totp_secret", TOTP_SECRET)


@pytest.fixture()
def browser(client):
    return TestClient(app, base_url="https://deskhub.test")


def form_token(response):
    return re.search(r"""name=['"]csrf['"] value=['"]([^'"]+)['"]""", response.text).group(1)


def test_password_hash_and_totp_follow_expected_formats():
    encoded = hash_password(PASSWORD)
    assert verify_password(PASSWORD, encoded)
    assert not verify_password("wrong password", encoded)
    assert totp_counter("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", "287082", timestamp=59) == 1
    assert totp_counter(TOTP_SECRET, "287083", timestamp=59) is None


def test_break_glass_session_is_admin_audited_and_totp_cannot_be_replayed(client, browser, monkeypatch):
    configure(monkeypatch)
    counter = int(time.time() // 30)
    page = browser.get("/auth/break-glass")
    assert page.status_code == 200 and "Emergency staff sign-in" in page.text
    form = {"csrf": form_token(page), "username": USERNAME, "password": PASSWORD,
            "totp": code_at(TOTP_SECRET, counter)}
    preauth_cookie = browser.cookies.get(staff.BREAK_GLASS_COOKIE)
    response = browser.post("/auth/break-glass", data=form, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/ui"
    assert browser.get("/ui").status_code == 200
    with database.SessionLocal() as db:
        session = db.scalars(select(StaffSession)).one()
        audit = db.scalars(select(AuditLog).where(AuditLog.action == "staff.break_glass.login")).one()
        assert session.sub == f"break-glass:{USERNAME}" and session.roles == ["administrator"]
        assert audit.actor == f"break-glass:{USERNAME}" and audit.outcome == "success"
        assert db.scalars(select(StaffLoginAttempt).where(StaffLoginAttempt.succeeded.is_(True))).one().totp_counter == counter

    browser.cookies.set(staff.BREAK_GLASS_COOKIE, preauth_cookie, domain="deskhub.test")
    replay = browser.post("/auth/break-glass", data=form, follow_redirects=False)
    assert replay.status_code == 401
    with database.SessionLocal() as db:
        assert len(db.scalars(select(StaffSession)).all()) == 1


def test_bad_password_is_generic_audited_and_rate_limited(client, browser, monkeypatch):
    configure(monkeypatch)
    counter = int(time.time() // 30)
    statuses = []
    for _ in range(6):
        page = browser.get("/auth/break-glass")
        response = browser.post("/auth/break-glass", data={
            "csrf": form_token(page), "username": USERNAME, "password": "incorrect password",
            "totp": code_at(TOTP_SECRET, counter),
        })
        statuses.append(response.status_code)
    assert statuses == [401, 401, 401, 401, 401, 429]
    with database.SessionLocal() as db:
        assert db.scalars(select(AuditLog).where(AuditLog.action == "staff.break_glass.login",
                                                AuditLog.outcome == "failure")).all()
        assert db.scalars(select(StaffSession)).all() == []


def test_break_glass_is_hidden_when_not_configured(client, browser):
    assert browser.get("/auth/break-glass").status_code == 404
    assert browser.post("/auth/break-glass", data={}).status_code == 404


def test_oidc_outage_page_links_to_enabled_fallback(client, browser, monkeypatch):
    configure(monkeypatch)
    class UnavailableOidc:
        def authorization_url(self, *args):
            raise OidcError("offline")

    app.dependency_overrides[get_oidc] = UnavailableOidc
    try:
        response = browser.get("/auth/login")
    finally:
        app.dependency_overrides.pop(get_oidc, None)
    assert response.status_code == 503
    assert "/auth/break-glass" in response.text


def test_login_shows_break_glass_if_zitadel_config_is_missing(client, browser, monkeypatch):
    configure(monkeypatch)
    settings = get_settings()
    for name in ("oidc_issuer", "oidc_client_id", "oidc_client_secret", "oidc_redirect_uri", "oidc_project_id"):
        monkeypatch.setattr(settings, name, "")
    response = browser.get("/auth/login")
    assert response.status_code == 503
    assert "Zitadel sign-in is not configured" in response.text
    assert "/auth/break-glass" in response.text


def test_local_user_logs_in_with_password_only(client, browser, monkeypatch):
    from app.models import StaffLocalUser
    settings = get_settings()
    monkeypatch.setattr(settings, "local_login_enabled", True)
    with database.SessionLocal() as db:
        db.add(StaffLocalUser(username="justice", password_hash=hash_password("my chosen password", min_length=12)))
        db.commit()
    page = browser.get("/auth/break-glass")
    assert page.status_code == 200 and "Authenticator code" not in page.text
    bad = browser.post("/auth/break-glass", data={"csrf": form_token(page), "username": "justice", "password": "wrong"},
                       follow_redirects=False)
    assert bad.status_code == 401
    page = browser.get("/auth/break-glass")
    ok = browser.post("/auth/break-glass", data={"csrf": form_token(page), "username": "justice",
                                                  "password": "my chosen password"}, follow_redirects=False)
    assert ok.status_code == 303 and ok.headers["location"] == "/ui"
    assert browser.get("/ui").status_code == 200
    unknown = browser.get("/auth/break-glass")
    nope = browser.post("/auth/break-glass", data={"csrf": form_token(unknown), "username": "ghost",
                                                    "password": "my chosen password"}, follow_redirects=False)
    assert nope.status_code == 401
