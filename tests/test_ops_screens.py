from sqlalchemy import select
from starlette.testclient import TestClient

from app import db as database
from app.main import app
from app.models import AuditLog, OpsState, ProvisioningJob, StaffLocalUser, Tenant, TenantChannel, TenantMember
from app.services import ops
from tests.conftest import csrf_of, login_as, run_jobs


def _new_tenant(staff_client, cw, email="ops@example.com", name="Ops Co", run=True):
    r = staff_client.post("/ui/tenants", data={"name": name, "owner_email": email, "plan": "growth", "billing_currency": "NGN",
                                                "create_owner_user": "1", "csrf": csrf_of(staff_client)}, follow_redirects=False)
    tid = r.headers["location"].rsplit("/", 1)[1]
    if run:
        run_jobs(cw)
    return tid


def test_failed_provisioning_can_be_retried_from_the_ui(client, cw, staff_client):
    cw.fail["create_account"] = [(False, False)] * 5          # Chatwoot refuses every attempt
    tid = _new_tenant(staff_client, cw, run=False)
    for _ in range(8):
        run_jobs(cw)
        with database.SessionLocal() as db:
            for j in db.scalars(select(ProvisioningJob)):
                j.next_attempt_at = j.created_at
            db.commit()
    with database.SessionLocal() as db:
        job = db.scalars(select(ProvisioningJob).where(ProvisioningJob.tenant_id == tid)).first()
        assert job.status == "dead" and db.get(Tenant, tid).status == "provisioning_failed"
        jid = job.id
    assert jid in staff_client.get("/ui/jobs").text or "Retry" in staff_client.get("/ui/jobs").text
    assert "Retry" in staff_client.get(f"/ui/tenants/{tid}").text
    cw.fail.clear()
    r = staff_client.post(f"/ui/jobs/{jid}/retry", data={"csrf": csrf_of(staff_client), "next": f"/ui/tenants/{tid}"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/ui/tenants/{tid}"
    run_jobs(cw)
    with database.SessionLocal() as db:
        assert db.get(Tenant, tid).status == "active"
        assert db.scalars(select(AuditLog).where(AuditLog.action == "job.retry")).first() is not None
    # a job that is not dead cannot be retried
    assert staff_client.post(f"/ui/jobs/{jid}/retry", data={"csrf": csrf_of(staff_client)}).status_code == 409


def test_channels_and_members_are_managed_from_the_ui(client, cw, staff_client):
    tid = _new_tenant(staff_client, cw)
    csrf = csrf_of(staff_client)
    r = staff_client.post(f"/ui/tenants/{tid}/channels", data={"channel_type": "whatsapp", "display_name": "Main line", "phone_number": "+234 801 234 5678",
                                                              "external_id": "pn-1", "csrf": csrf}, follow_redirects=False)
    assert r.status_code == 303
    with database.SessionLocal() as db:
        ch = db.scalars(select(TenantChannel).where(TenantChannel.tenant_id == tid)).one()
        assert ch.phone_number == "2348012345678" and ch.status == "pending"
        cid = ch.id
    dup = staff_client.post(f"/ui/tenants/{tid}/channels", data={"channel_type": "whatsapp", "display_name": "Dup", "external_id": "pn-1", "csrf": csrf})
    assert dup.status_code == 409
    assert "Main line" in staff_client.get(f"/ui/tenants/{tid}").text
    assert staff_client.post(f"/ui/tenants/{tid}/channels/{cid}/status", data={"status": "connected", "csrf": csrf}, follow_redirects=False).status_code == 303
    assert staff_client.post(f"/ui/tenants/{tid}/channels/{cid}/remove", data={"csrf": csrf}, follow_redirects=False).status_code == 303
    with database.SessionLocal() as db:
        assert db.get(TenantChannel, cid).status == "removed"

    assert staff_client.post(f"/ui/tenants/{tid}/members", data={"email": "Boss@Example.com", "role": "admin", "csrf": csrf}, follow_redirects=False).status_code == 303
    assert staff_client.post(f"/ui/tenants/{tid}/members", data={"email": "nope", "role": "admin", "csrf": csrf}).status_code == 422
    with database.SessionLocal() as db:
        m = db.scalars(select(TenantMember).where(TenantMember.tenant_id == tid)).one()
        assert m.email == "boss@example.com" and m.role == "admin"
        mid = m.id
    assert staff_client.post(f"/ui/tenants/{tid}/members/{mid}/revoke", data={"csrf": csrf}, follow_redirects=False).status_code == 303
    with database.SessionLocal() as db:
        assert db.get(TenantMember, mid).status == "revoked"


def test_wisecp_reconcile_matches_by_email_and_links_only_what_is_confirmed(client, cw, staff_client):
    a = _new_tenant(staff_client, cw, "a@example.com", "A Co")
    b = _new_tenant(staff_client, cw, "b@example.com", "B Co")
    csrf = csrf_of(staff_client)
    assert staff_client.get("/ui/wisecp").status_code == 200
    page = staff_client.post("/ui/wisecp/reconcile", data={"lines": "501,a@example.com\n502,b@example.com\n503,stranger@example.com", "csrf": csrf})
    assert page.status_code == 200 and f"{a}|501" in page.text and f"{b}|502" in page.text and "503" in page.text
    staff_client.post("/ui/wisecp/apply", data={"pair": [f"{a}|501"], "csrf": csrf}, follow_redirects=False)
    with database.SessionLocal() as db:
        assert db.get(Tenant, a).wisecp_service_id == "501" and db.get(Tenant, b).wisecp_service_id is None
    staff_client.post("/ui/wisecp/apply", data={"pair": [f"{b}|501"], "csrf": csrf}, follow_redirects=False)   # 501 is taken: refused
    with database.SessionLocal() as db:
        assert db.get(Tenant, b).wisecp_service_id is None


def test_health_page_and_worker_probe(client, cw, staff_client):
    anon = TestClient(app, base_url="https://hub.test")
    assert anon.get("/healthz/worker").status_code == 503              # no heartbeat yet
    with database.SessionLocal() as db:
        ops.heartbeat(db, "worker-test")
    assert anon.get("/healthz/worker").status_code == 200
    page = staff_client.get("/ui/health")
    assert page.status_code == 200 and "Background worker" in page.text and "healthz/worker" in page.text


def test_ops_alert_emails_once_per_problem(client, cw, staff_client, monkeypatch):
    from app.config import get_settings
    from app.services import notify
    sent = []
    monkeypatch.setattr(notify, "send_email", lambda to, subj, text, html=None: (sent.append((to, subj, text)) or (True, "ok")))
    st = get_settings()
    monkeypatch.setattr(st, "ops_alert_email", "ops@citichoice.test")
    monkeypatch.setattr(st, "smtp_host", "smtp.test")
    tid = _new_tenant(staff_client, cw)
    with database.SessionLocal() as db:
        assert ops.alert_if_needed(db) is False                     # all healthy
        db.add(ProvisioningJob(tenant_id=tid, operation="sync_limits", status="dead", idempotency_key="dead-1", last_error="boom"))
        db.commit()
        assert ops.alert_if_needed(db) is True and len(sent) == 1
        assert ops.alert_if_needed(db) is False and len(sent) == 1  # same problem, not repeated straight away


def test_staff_can_change_password_and_add_a_second_login(client, staff_client, monkeypatch):
    from app.auth.break_glass import hash_password, verify_password
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "local_login_enabled", True)
    me = TestClient(app, base_url="https://deskhub.test")
    login_as(me, sub="break-glass:justice", email="justice")
    with database.SessionLocal() as db:
        db.add(StaffLocalUser(username="justice", password_hash=hash_password("old password 123", min_length=12)))
        db.commit()
    csrf = csrf_of(me)
    assert "Change my password" in me.get("/ui/account").text
    assert me.post("/ui/account/password", data={"current": "wrong", "new": "brand new password", "confirm": "brand new password", "csrf": csrf}).status_code == 403
    assert me.post("/ui/account/password", data={"current": "old password 123", "new": "short", "confirm": "short", "csrf": csrf}).status_code == 422
    assert me.post("/ui/account/password", data={"current": "old password 123", "new": "brand new password", "confirm": "brand new password", "csrf": csrf},
                   follow_redirects=False).status_code == 303
    with database.SessionLocal() as db:
        assert verify_password("brand new password", db.get(StaffLocalUser, "justice").password_hash)
    assert me.post("/ui/account/users", data={"username": "second", "password": "another long password", "csrf": csrf}, follow_redirects=False).status_code == 303
    assert me.post("/ui/account/users/justice/delete", data={"csrf": csrf}).status_code == 409     # cannot delete yourself
    assert me.post("/ui/account/users/second/delete", data={"csrf": csrf}, follow_redirects=False).status_code == 303
