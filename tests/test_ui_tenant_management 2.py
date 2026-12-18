from sqlalchemy import select

from app import db as database
from app.models import AuditLog, Tenant, Wallet
from tests.conftest import ADMIN, H, csrf_of, run_jobs


def test_create_tenant_in_ui_without_wisecp_then_fund_link_and_change_plan(client, cw, staff_client):
    page = staff_client.get("/ui/tenants/new")
    assert page.status_code == 200 and "New tenant" in page.text
    r = staff_client.post("/ui/tenants", data={"name": "Hub Only Ltd", "owner_email": "owner@example.com", "plan": "growth",
                                                "billing_currency": "NGN", "create_owner_user": "1", "csrf": csrf_of(staff_client)},
                          follow_redirects=False)
    assert r.status_code == 303
    tid = r.headers["location"].rsplit("/", 1)[1]
    run_jobs(cw)
    with database.SessionLocal() as db:
        t = db.get(Tenant, tid)
        assert t.wisecp_service_id is None and t.status == "active"

    csrf = csrf_of(staff_client)
    f = staff_client.post(f"/ui/tenants/{tid}/add-funds", data={"amount": "5000", "reference": "bank transfer 123", "key": "k1", "csrf": csrf},
                          follow_redirects=False)
    assert f.status_code == 303
    again = staff_client.post(f"/ui/tenants/{tid}/add-funds", data={"amount": "5000", "reference": "bank transfer 123", "key": "k1", "csrf": csrf},
                              follow_redirects=False)       # a double-submit must not credit twice
    assert again.status_code == 303
    with database.SessionLocal() as db:
        assert db.get(Wallet, tid).balance_micro == 5000 * 1_000_000
        assert db.scalars(select(AuditLog).where(AuditLog.action == "wallet.manual_credit")).all().__len__() == 1

    assert staff_client.post(f"/ui/tenants/{tid}/wisecp-link", data={"wisecp_service_id": "svc-77", "csrf": csrf}, follow_redirects=False).status_code == 303
    with database.SessionLocal() as db:
        assert db.get(Tenant, tid).wisecp_service_id == "svc-77"
    # the WiseCP module now finds it, and a repeat create from WiseCP adopts instead of duplicating
    found = client.get("/admin/tenants", params={"wisecp_service_id": "svc-77"}, headers=H(ADMIN))
    assert found.status_code == 200 and found.json()["items"][0]["id"] == tid
    again_create = client.post("/admin/tenants", headers=H(ADMIN), json={"wisecp_service_id": "svc-77", "billing_currency": "NGN", "name": "Hub Only Ltd",
                                                                          "owner_email": "owner@example.com", "plan": "growth"})
    assert again_create.status_code == 200 and again_create.json()["created"] is False

    p = staff_client.post(f"/ui/tenants/{tid}/plan", data={"plan": "growth", "seats": "9", "channels": "", "ai_replies": "", "csrf": csrf}, follow_redirects=False)
    assert p.status_code == 303
    assert staff_client.get(f"/ui/tenants/{tid}").status_code == 200


def test_wisecp_link_must_be_unique_and_bad_input_is_rejected(client, cw, staff_client):
    csrf = csrf_of(staff_client)
    ids = []
    for n in ("A Co", "B Co"):
        r = staff_client.post("/ui/tenants", data={"name": n, "owner_email": f"{n[0]}@example.com", "plan": "growth", "billing_currency": "NGN", "csrf": csrf},
                              follow_redirects=False)
        ids.append(r.headers["location"].rsplit("/", 1)[1])
    assert staff_client.post(f"/ui/tenants/{ids[0]}/wisecp-link", data={"wisecp_service_id": "svc-9", "csrf": csrf}, follow_redirects=False).status_code == 303
    assert staff_client.post(f"/ui/tenants/{ids[1]}/wisecp-link", data={"wisecp_service_id": "svc-9", "csrf": csrf}, follow_redirects=False).status_code == 409
    bad = staff_client.post("/ui/tenants", data={"name": "X", "owner_email": "not-an-email", "plan": "growth", "billing_currency": "NGN", "csrf": csrf})
    assert bad.status_code == 422
    nope = staff_client.post("/ui/tenants", data={"name": "X", "owner_email": "x@example.com", "plan": "no-such-plan", "billing_currency": "NGN", "csrf": csrf})
    assert nope.status_code == 422


def _active_tenant(staff_client, cw, email="owner@example.com"):
    r = staff_client.post("/ui/tenants", data={"name": "Pw Co", "owner_email": email, "plan": "growth", "billing_currency": "NGN",
                                                "create_owner_user": "1", "csrf": csrf_of(staff_client)}, follow_redirects=False)
    tid = r.headers["location"].rsplit("/", 1)[1]
    run_jobs(cw)
    return tid


def test_owner_password_is_sent_to_chatwoot_and_never_stored(client, cw, staff_client):
    tid = _active_tenant(staff_client, cw)
    assert "Owner password" in staff_client.get(f"/ui/tenants/{tid}").text
    secret = "Correct-Horse-9!"
    r = staff_client.post(f"/ui/tenants/{tid}/owner-password", data={"password": secret, "confirm": secret, "csrf": csrf_of(staff_client)}, follow_redirects=False)
    assert r.status_code == 303 and cw.count("set_user_password") == 1
    with database.SessionLocal() as db:
        rows = db.scalars(select(AuditLog).where(AuditLog.action == "tenant.owner_password_set")).all()
        assert len(rows) == 1 and secret not in str(rows[0].__dict__)


def test_owner_password_rejects_mismatch_short_and_inactive(client, cw, staff_client):
    tid = _active_tenant(staff_client, cw)
    csrf = csrf_of(staff_client)
    assert staff_client.post(f"/ui/tenants/{tid}/owner-password", data={"password": "Abcdefg1!", "confirm": "different1!", "csrf": csrf}).status_code == 422
    assert staff_client.post(f"/ui/tenants/{tid}/owner-password", data={"password": "Ab1!", "confirm": "Ab1!", "csrf": csrf}).status_code == 422
    assert cw.count("set_user_password") == 0
    with database.SessionLocal() as db:
        db.get(Tenant, tid).status = "suspended"; db.commit()
    assert staff_client.post(f"/ui/tenants/{tid}/owner-password", data={"password": "Abcdefg1!", "confirm": "Abcdefg1!", "csrf": csrf}).status_code == 409


def test_owner_password_chatwoot_refusal_is_reported_not_hidden(client, cw, staff_client):
    tid = _active_tenant(staff_client, cw)
    cw.fail["set_user_password"] = [(False, False)]
    r = staff_client.post(f"/ui/tenants/{tid}/owner-password", data={"password": "Abcdefg1!", "confirm": "Abcdefg1!", "csrf": csrf_of(staff_client)})
    assert r.status_code == 502
    with database.SessionLocal() as db:
        row = db.scalars(select(AuditLog).where(AuditLog.action == "tenant.owner_password_set")).one()
        assert row.outcome == "failure" and "Abcdefg1" not in str(row.__dict__)
