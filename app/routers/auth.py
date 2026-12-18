import datetime as dt
import hashlib
import hmac
import logging
import secrets

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import staff
from ..auth.break_glass import hash_password, totp_counter, verify_password
from ..auth.oidc import OidcClient, OidcError, get_oidc, pkce_pair
from ..config import get_settings
from ..db import get_db
from ..models import StaffLocalUser, StaffLoginAttempt, now
from ..security import client_ip
from ..services import tenants as ts

_DUMMY_HASH = hash_password("dummy-password-for-timing-only")
from .. import branding

router = APIRouter(prefix="/auth")
log = logging.getLogger("hub.auth")

PAGE = ("<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<meta name='color-scheme' content='light dark'><title>Citichoice Desk</title><style>"
        ":root{color-scheme:light dark;--bg:#F5F8FB;--surface:#fff;--ink:#001A32;--muted:#46596E;--line:#D8E2EC;--brand:#D6336C;--soft:#FCEFF3}"
        "@media(prefers-color-scheme:dark){:root{--bg:#001A32;--surface:#0B2540;--ink:#F5F8FB;--muted:#B9C8D8;--line:#1F4268;--brand:#DC5181;--soft:#23233F}}"
        "*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;background:var(--bg);color:var(--ink);"
        "font:15px/1.6 'Plus Jakarta Sans',ui-sans-serif,system-ui,sans-serif;-webkit-font-smoothing:antialiased}"
        ".panel{width:min(100%,440px);padding:32px;border:1px solid var(--line);border-radius:20px;background:var(--surface);box-shadow:0 12px 32px rgba(0,26,50,.10)}"
        ".brand{margin:0 0 28px;font-weight:800;letter-spacing:-.04em;font-size:19px}.brand span{color:var(--brand)}"
        "h1{font-size:23px;letter-spacing:-.025em;line-height:1.3;margin:0 0 8px}p{margin:0 0 14px;color:var(--muted)}"
        "a{color:var(--brand);font-weight:700;text-decoration:none}a:hover{text-decoration:underline}"
        "button{min-height:40px;padding:0 16px;border:0;border-radius:10px;background:var(--brand);color:#fff;"
        "font:700 14px/1.2 'Plus Jakarta Sans',ui-sans-serif,system-ui,sans-serif}"
        "</style><body><main class='panel'><div class='brand'>" + branding.logo_svg(44) + "</div>"
        "<h1>@@heading@@</h1><p>@@message@@</p>@@actions@@</main></body></html>")


def _auth_page(heading: str, message: str, actions: str) -> str:
    return (PAGE.replace("@@heading@@", heading)
            .replace("@@message@@", message)
            .replace("@@actions@@", actions))


def _login_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt="oidc-login")


def _break_glass_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt="break-glass-login")


def _safe_next(n: str | None) -> str:
    return n if n and n.startswith("/ui") and "//" not in n and "\\" not in n else "/ui"


def _set(response, name: str, value: str, max_age: int):
    response.set_cookie(name, value, max_age=max_age, path="/", secure=True, httponly=True, samesite="lax")


def _break_glass_page(message: str = "", status: int = 200) -> HTMLResponse:
    totp_field = (
        "<label>Authenticator code<input name='totp' inputmode='numeric' autocomplete='one-time-code' "
        "pattern='[0-9]{6}' maxlength='6' required></label>"
    ) if (get_settings().break_glass_requires_totp and not get_settings().local_login_enabled) else ""
    token = secrets.token_urlsafe(32)
    notice = f"<p role='alert'>{message}</p>" if message else ""
    html = ("<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<meta name='color-scheme' content='light dark'><title>Emergency sign-in · Citichoice Desk</title><style>"
            ":root{color-scheme:light dark;--bg:#F5F8FB;--surface:#fff;--ink:#001A32;--muted:#46596E;--line:#D8E2EC;--brand:#D6336C;--soft:#FCEFF3;--ring:rgba(214,51,108,.2)}"
            "@media(prefers-color-scheme:dark){:root{--bg:#001A32;--surface:#0B2540;--ink:#F5F8FB;--muted:#B9C8D8;--line:#1F4268;--brand:#DC5181;--soft:#23233F;--ring:rgba(220,81,129,.28)}}"
            "*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;background:var(--bg);color:var(--ink);"
            "font:15px/1.6 'Plus Jakarta Sans',ui-sans-serif,system-ui,sans-serif;-webkit-font-smoothing:antialiased}"
            ".panel{width:min(100%,460px);padding:32px;border:1px solid var(--line);border-radius:20px;background:var(--surface);box-shadow:0 12px 32px rgba(0,26,50,.10)}"
            ".brand{margin:0 0 28px;font-weight:800;letter-spacing:-.04em;font-size:19px}.brand span{color:var(--brand)}"
            "h1{font-size:23px;letter-spacing:-.025em;line-height:1.3;margin:0 0 8px}p{margin:0 0 14px;color:var(--muted)}"
            "a{color:var(--brand);font-weight:700;text-decoration:none}a:hover{text-decoration:underline}"
            "label{display:block;margin:16px 0 0;font-weight:600;font-size:13px}input{display:block;width:100%;height:42px;margin-top:6px;padding:0 12px;"
            "border:1px solid var(--line);border-radius:10px;background:var(--surface);color:var(--ink);"
            "font:500 14px/1.4 'Plus Jakarta Sans',ui-sans-serif,system-ui,sans-serif}"
            "input:focus{outline:0;border-color:var(--brand);box-shadow:0 0 0 3px var(--ring)}"
            "button{width:100%;height:42px;margin-top:20px;border:0;border-radius:10px;background:var(--brand);color:#fff;"
            "font:700 14px/1.2 'Plus Jakarta Sans',ui-sans-serif,system-ui,sans-serif;cursor:pointer}"
            ".notice{padding:10px 12px;border-radius:10px;background:var(--soft);color:var(--brand);font-weight:600}"
            "</style><body><main class='panel'><div class='brand'>" + branding.logo_svg(44) + "</div>"
            "<h1>Emergency staff sign-in</h1>"
            "<p>Use this only when Zitadel is unavailable. Access is logged and rate-limited.</p>"
            f"{notice}<form method='post' action='/auth/break-glass'>"
            f"<input type='hidden' name='csrf' value='{token}'>"
            "<label>Username<input name='username' autocomplete='username' required></label>"
            "<label>Password<input type='password' name='password' autocomplete='current-password' required></label>"
            f"{totp_field}"
            "<button type='submit'>Sign in</button></form><p style='margin:20px 0 0'><a href='/auth/login'>Back to Zitadel sign-in</a></p>"
            "</main></body></html>")
    response = HTMLResponse(html, status_code=status)
    _set(response, staff.BREAK_GLASS_COOKIE, _break_glass_serializer().dumps({"csrf": token}), 600)
    return response


def _address_hash(address: str) -> str:
    return hmac.new(get_settings().secret_key.encode(), address.encode(), hashlib.sha256).hexdigest()


def _rate_limited(db: Session, address_hash: str) -> bool:
    cutoff = now() - dt.timedelta(minutes=15)
    failed = select(func.count()).select_from(StaffLoginAttempt).where(
        StaffLoginAttempt.succeeded.is_(False), StaffLoginAttempt.occurred_at >= cutoff)
    from_address = db.scalar(failed.where(StaffLoginAttempt.address_hash == address_hash)) or 0
    total = db.scalar(failed) or 0
    return from_address >= 5 or total >= 50


def _record_failed_login(db: Session, address_hash: str, reason: str) -> None:
    db.add(StaffLoginAttempt(address_hash=address_hash, succeeded=False))
    ts.audit(db, "anonymous", "staff.break_glass.login", None, {"reason": reason}, "failure")
    db.commit()


@router.get("/login")
def login(next: str | None = None, oidc: OidcClient = Depends(get_oidc)):
    settings = get_settings()
    if not all((settings.oidc_issuer, settings.oidc_client_id, settings.oidc_client_secret,
                settings.oidc_redirect_uri, settings.oidc_project_id)):
        fallback = ("<p><a href='/auth/break-glass'>Use emergency staff sign-in</a></p>"
                    if settings.break_glass_enabled else "")
        return HTMLResponse(_auth_page("Sign-in unavailable", "Zitadel sign-in is not configured.", fallback), 503)
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    verifier, challenge = pkce_pair()
    try:
        url = oidc.authorization_url(state, nonce, challenge)
    except OidcError as e:
        log.error("oidc discovery problem: %s", e)
        fallback = ("<p><a href='/auth/break-glass'>Use emergency staff sign-in</a></p>"
                    if settings.break_glass_enabled else "")
        return HTMLResponse(_auth_page("Sign-in unavailable", "The identity provider could not be reached.", fallback), 503)
    r = RedirectResponse(url, status_code=303)
    _set(r, staff.LOGIN_COOKIE, _login_serializer().dumps({"s": state, "n": nonce, "v": verifier, "next": _safe_next(next)}), 600)
    return r


@router.get("/break-glass", response_class=HTMLResponse)
def break_glass_form():
    if not get_settings().break_glass_enabled:
        raise HTTPException(404, "not found")
    return _break_glass_page()


@router.post("/break-glass", response_class=HTMLResponse)
def break_glass_login(request: Request, username: str = Form(""), password: str = Form(""), totp: str = Form(""),
                      csrf: str = Form(""), db: Session = Depends(get_db)):
    settings = get_settings()
    if not settings.break_glass_enabled:
        raise HTTPException(404, "not found")
    raw = request.cookies.get(staff.BREAK_GLASS_COOKIE, "")
    try:
        saved = _break_glass_serializer().loads(raw, max_age=600)
    except BadSignature:
        raise HTTPException(400, "sign-in form expired; reload and try again")
    if not secrets.compare_digest(saved.get("csrf", ""), csrf):
        raise HTTPException(400, "sign-in form expired; reload and try again")

    address_hash = _address_hash(client_ip(request))
    cutoff = now() - dt.timedelta(days=1)
    db.query(StaffLoginAttempt).filter(StaffLoginAttempt.occurred_at < cutoff).delete(synchronize_session=False)
    if _rate_limited(db, address_hash):
        return _break_glass_page("Sign-in temporarily unavailable. Try again later.", 429)

    totp_used = False
    accepted_counter = None
    local = db.get(StaffLocalUser, username) if (settings.local_login_enabled and 0 < len(username) <= 88) else None
    if settings.local_login_enabled and local is not None:
        ok = verify_password(password, local.password_hash)
        label = local.username
    else:
        if settings.local_login_enabled and not (settings.break_glass_username and settings.break_glass_password_hash):
            verify_password(password, _DUMMY_HASH)      # keep timing similar for unknown usernames
            ok, label = False, username
        else:
            user_ok = (len(username) <= 88 and settings.break_glass_username and
                       secrets.compare_digest(username.encode("utf-8"), settings.break_glass_username.encode("utf-8")))
            password_ok = verify_password(password, settings.break_glass_password_hash)
            ok = bool(user_ok and password_ok)
            if ok and settings.break_glass_requires_totp:
                totp_used = True
                accepted_counter = totp_counter(settings.break_glass_totp_secret, totp)
                ok = accepted_counter is not None
            label = settings.break_glass_username
    if not ok:
        _record_failed_login(db, address_hash, "invalid credentials")
        return _break_glass_page("Sign-in failed. Check your credentials and try again.", 401)

    role = settings.oidc_required_role
    token = staff.create_session(db, f"break-glass:{label}", label, "Break-glass administrator", [role])
    db.add(StaffLoginAttempt(address_hash=address_hash, succeeded=True, totp_counter=accepted_counter))
    ts.audit(db, f"break-glass:{label}", "staff.break_glass.login", None, {"method": "password+totp" if totp_used else "password"})
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        constraint = getattr(getattr(e.orig, "diag", None), "constraint_name", "")
        if constraint != "uq_staff_login_totp_counter" and "staff_login_attempts.totp_counter" not in str(e.orig):
            raise
        _record_failed_login(db, address_hash, "TOTP replay")
        return _break_glass_page("Sign-in failed. Check your credentials and try again.", 401)
    response = RedirectResponse("/ui", status_code=303)
    _set(response, staff.COOKIE, token, settings.session_absolute_hours * 3600)
    response.delete_cookie(staff.BREAK_GLASS_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return response


@router.get("/callback")
def callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None,
             db: Session = Depends(get_db), oidc: OidcClient = Depends(get_oidc)):
    def deny(reason: str, status: int = 403):
        log.warning("staff login refused: %s", reason)          # reasons never include tokens or claim values
        ts.audit(db, "anonymous", "staff.login", None, {"reason": reason}, "failure")
        db.commit()
        r = HTMLResponse(_auth_page("Access denied", "You cannot sign in to Desk Hub with this account.",
                                    "<p><a href='/auth/login'>Try again</a></p>"), status)
        r.delete_cookie(staff.LOGIN_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
        return r

    raw = request.cookies.get(staff.LOGIN_COOKIE)
    if error or not code or not state or not raw:
        return deny("missing or errored callback", 400)
    try:
        saved = _login_serializer().loads(raw, max_age=600)
    except BadSignature:
        return deny("login cookie invalid or expired", 400)
    if not secrets.compare_digest(saved["s"], state):
        return deny("state mismatch", 400)
    try:
        claims = oidc.verify_id_token(oidc.exchange_code(code, saved["v"]), saved["n"])
    except OidcError as e:
        return deny(str(e))
    roles = oidc.roles(claims)
    need = get_settings().oidc_required_role
    if need not in roles:
        log.warning("role claim names present: %s", sorted(k for k in claims if k.startswith("urn:zitadel")))
        return deny("required role missing")
    token = staff.create_session(db, claims["sub"], claims.get("email"), claims.get("name"), sorted(roles))
    ts.audit(db, claims.get("email") or claims["sub"], "staff.login", None, {"sub": claims["sub"]})
    db.commit()
    r = RedirectResponse(saved["next"], status_code=303)
    _set(r, staff.COOKIE, token, get_settings().session_absolute_hours * 3600)
    r.delete_cookie(staff.LOGIN_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return r


@router.post("/logout")
def logout(request: Request, csrf: str = Form(...), user: staff.StaffUser = Depends(staff.staff_session),
           db: Session = Depends(get_db), oidc: OidcClient = Depends(get_oidc)):
    staff.check_csrf(user, csrf)
    staff.revoke(db, request.cookies[staff.COOKIE])
    ts.audit(db, str(user), "staff.logout", None, {})
    db.commit()
    try:
        target = oidc.logout_url() or "/auth/logged-out"
    except OidcError:
        target = "/auth/logged-out"
    r = RedirectResponse(target, status_code=303)
    r.delete_cookie(staff.COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return r


@router.get("/logged-out", response_class=HTMLResponse)
def logged_out():
    return _auth_page("Signed out", "You have been signed out of Desk Hub.", "<p><a href='/auth/login'>Sign in</a></p>")
