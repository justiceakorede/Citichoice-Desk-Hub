"""Staff UI: provisioning recovery, channels and team members, WiseCP reconciliation, health, and local staff accounts."""
import re

from fastapi import APIRouter, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth.break_glass import hash_password, verify_password
from ..config import get_settings
from ..db import get_db
from ..models import ProvisioningJob, StaffLocalUser, Tenant, TenantChannel, TenantMember, now, uid
from ..schemas import ChannelCreate
from ..services import channels as chs
from ..services import jobs as jobs_svc
from ..services import ops as ops_svc
from ..services import tenants as ts
from . import ui

router = APIRouter()
render, staff, check_csrf = ui.render, ui.staff, ui.check_csrf

CHANNEL_TYPES = ("whatsapp", "instagram", "messenger", "tiktok", "telegram", "email", "web_chat", "other")

T_TENANT_OPS = """<h2>Provisioning</h2><div class="card">
{% if not jobs %}<p class="muted">No jobs yet.</p>{% else %}<div class="tablewrap"><table><tr><th>When</th><th>Job</th><th>Status</th><th>Tries</th><th>Steps</th><th>Last error</th><th></th></tr>
{% for j in jobs %}<tr><td>{{ j.created_at.strftime('%Y-%m-%d %H:%M') }}</td><td>{{ j.operation }}</td><td><span class="pill {{ 'active' if j.status=='succeeded' else ('suspended' if j.status in ('dead','blocked') else 'pending') }}">{{ j.status }}</span></td>
<td>{{ j.attempts }}/{{ j.max_attempts }}</td><td class="muted">{{ (j.result or {}).items()|map('join', '=')|join(', ') }}</td><td class="muted">{{ j.last_error or '' }}</td>
<td>{% if j.status in ('dead','blocked') %}{% include "job_retry" %}{% endif %}</td></tr>{% endfor %}</table></div>{% endif %}
<p class="muted">A failed job can be retried once the cause is fixed (Chatwoot reachable, token valid). If the workspace was created in Chatwoot but the hub never heard back, enter its account or user id to adopt it instead of creating a second one.</p></div>
<h2>Channels</h2><div class="card">
<div class="tablewrap"><table><tr><th>Type</th><th>Name</th><th>Number / id</th><th>Inbox</th><th>Status</th><th></th></tr>
{% for c in channels %}<tr><td>{{ c.channel_type }}</td><td>{{ c.display_name }}</td><td>{{ c.phone_number or c.external_id or '' }}</td><td>{{ c.chatwoot_inbox_id or '' }}</td>
<td><form class="inline" method="post" action="/ui/tenants/{{ t.id }}/channels/{{ c.id }}/status" style="margin:0"><input type="hidden" name="csrf" value="{{ csrf }}"><select name="status" onchange="this.form.submit()">{% for st in ('pending','connected','disconnected','error') %}<option {{ 'selected' if st==c.status }}>{{ st }}</option>{% endfor %}</select></form></td>
<td><form method="post" action="/ui/tenants/{{ t.id }}/channels/{{ c.id }}/remove" onsubmit="return confirm('Remove this channel from the tenant?')" style="margin:0"><input type="hidden" name="csrf" value="{{ csrf }}"><button class="ghost">Remove</button></form></td></tr>
{% else %}<tr><td colspan="6" class="muted">No channels.</td></tr>{% endfor %}</table></div>
<form method="post" action="/ui/tenants/{{ t.id }}/channels"><input type="hidden" name="csrf" value="{{ csrf }}"><div class="grid2">
<div><label>Type</label><select name="channel_type">{% for ct in channel_types %}<option>{{ ct }}</option>{% endfor %}</select></div>
<div><label>Name</label><input name="display_name" required maxlength="200"></div>
<div><label>Phone number (digits)</label><input name="phone_number" maxlength="32"></div>
<div><label>External id (e.g. WhatsApp phone_number_id)</label><input name="external_id" maxlength="100"></div>
<div><label>WABA / account id</label><input name="external_account_id" maxlength="100"></div>
<div><label>Chatwoot inbox id</label><input name="chatwoot_inbox_id" inputmode="numeric"></div>
<div><button>Add channel</button></div></div>
<p class="muted">Limit: {{ s.channels.used }} of {{ s.channels.limit }} messaging channels used (web chat is free). The Chatwoot inbox itself is created in Chatwoot; this records it against the tenant.</p></form></div>
<h2>Team members</h2><div class="card">
<div class="tablewrap"><table><tr><th>Email</th><th>Role</th><th>Status</th><th>Signed in before</th><th></th></tr>
{% for m in members %}<tr><td>{{ m.email }}</td><td>{{ m.role }}</td><td>{{ m.status }}</td><td>{{ 'yes' if m.subject else 'not yet' }}</td>
<td>{% if m.status != 'revoked' %}<form method="post" action="/ui/tenants/{{ t.id }}/members/{{ m.id }}/revoke" onsubmit="return confirm('Revoke this person\\'s access?')" style="margin:0"><input type="hidden" name="csrf" value="{{ csrf }}"><button class="ghost">Revoke</button></form>{% endif %}</td></tr>
{% else %}<tr><td colspan="5" class="muted">No members.</td></tr>{% endfor %}</table></div>
<form class="inline" method="post" action="/ui/tenants/{{ t.id }}/members"><input type="hidden" name="csrf" value="{{ csrf }}"><input name="email" type="email" placeholder="Email" required><select name="role">{% for r in ('owner','admin','billing','member') %}<option {{ 'selected' if r=='member' }}>{{ r }}</option>{% endfor %}</select><button>Add / update member</button></form>
<p class="muted">Members decide who may see this tenant when they sign in with single sign-on. Adding someone again changes their role and re-activates them.</p></div>
"""

T_JOB_RETRY = """<form method="post" action="/ui/jobs/{{ j.id }}/retry" style="margin:0;display:flex;gap:6px;flex-wrap:wrap;align-items:center"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="next" value="{{ next_url }}">
<input name="chatwoot_account_id" inputmode="numeric" placeholder="adopt account id" style="width:130px"><input name="chatwoot_user_id" inputmode="numeric" placeholder="adopt user id" style="width:120px">
<label style="white-space:nowrap"><input type="checkbox" name="confirm_not_created" value="1"> not created</label><button>Retry</button></form>"""

T_JOBS = """{% extends "base" %}{% block body %}<h2>Background jobs</h2>
<div class="card"><form class="inline" method="get" action="/ui/jobs"><select name="status" onchange="this.form.submit()">{% for st in ('problems','queued','running','succeeded','dead','blocked','all') %}<option value="{{ st }}" {{ 'selected' if st==status }}>{{ st }}</option>{% endfor %}</select>
<span class="muted">{{ rows|length }} shown (latest 200). “problems” = dead or blocked.</span></form></div>
<div class="tablewrap"><table><tr><th>When</th><th>Tenant</th><th>Job</th><th>Status</th><th>Tries</th><th>Last error</th><th></th></tr>
{% for j in rows %}<tr><td>{{ j.created_at.strftime('%Y-%m-%d %H:%M') }}</td><td><a href="/ui/tenants/{{ j.tenant_id }}">{{ names.get(j.tenant_id, j.tenant_id) }}</a></td><td>{{ j.operation }}</td>
<td><span class="pill {{ 'active' if j.status=='succeeded' else ('suspended' if j.status in ('dead','blocked') else 'pending') }}">{{ j.status }}</span></td><td>{{ j.attempts }}/{{ j.max_attempts }}</td><td class="muted">{{ j.last_error or '' }}</td>
<td>{% if j.status in ('dead','blocked') %}{% include "job_retry" %}{% endif %}</td></tr>{% else %}<tr><td colspan="7" class="muted">Nothing here.</td></tr>{% endfor %}</table></div>{% endblock %}"""

T_HEALTH = """{% extends "base" %}{% block body %}<h2>Health</h2>
<div class="tablewrap"><table><tr><th>Check</th><th>Status</th><th>Detail</th></tr>
{% for c in checks %}<tr><td>{% if c.link %}<a href="{{ c.link }}">{{ c.title }}</a>{% else %}{{ c.title }}{% endif %}</td><td><span class="pill {{ 'active' if c.ok else 'suspended' }}">{{ 'OK' if c.ok else 'Attention' }}</span></td><td>{{ c.detail }}</td></tr>{% endfor %}</table></div>
<div class="card"><b>Alerts and monitoring</b><ul>
<li>Email alerts for failed or stuck jobs: <b>{{ 'on, sent to ' ~ alert_email if alerts_on else 'off' }}</b>{% if not alerts_on %} <span class="muted">(set OPS_ALERT_EMAIL and the SMTP_* settings on the worker)</span>{% endif %}</li>
<li>A stopped worker cannot email you. Point an uptime monitor (Coolify, Uptime Kuma, UptimeRobot) at <code>{{ public_url }}/healthz/worker</code>: it answers 200 while the worker reports in and 503 when it goes silent.</li>
<li>WiseCP API credentials: <b>{{ 'configured' if wisecp_ok else 'not set' }}</b></li></ul>
<p class="muted">Database backups run daily from the <code>backup</code> service (see OPERATIONS.md); copy the files off the server regularly.</p></div>{% endblock %}"""

T_WISECP = """{% extends "base" %}{% block body %}<h2>WiseCP sync</h2>
<div class="row"><div class="card"><div class="muted">Linked to WiseCP</div><div class="big">{{ linked|length }}</div></div><div class="card"><div class="muted">Not linked yet</div><div class="big">{{ unlinked|length }}</div></div></div>
{% if result %}<div class="card"><b>Reconciliation result</b>
{% if result.can_link %}<p>These WiseCP services match an unlinked tenant by owner email:</p><form method="post" action="/ui/wisecp/apply"><input type="hidden" name="csrf" value="{{ csrf }}">
<table><tr><th></th><th>WiseCP service</th><th>Hub tenant</th><th>Email</th></tr>{% for p in result.can_link %}<tr><td><input type="checkbox" name="pair" value="{{ p.tid }}|{{ p.sid }}" checked></td><td>{{ p.sid }}</td><td><a href="/ui/tenants/{{ p.tid }}">{{ p.name }}</a></td><td>{{ p.email }}</td></tr>{% endfor %}</table><p><button>Link selected</button></p></form>{% endif %}
{% if result.ok %}<p class="muted">Already linked correctly: {{ result.ok|join(', ') }}</p>{% endif %}
{% if result.unknown %}<p><b>In WiseCP but not in the hub</b> (no tenant or no matching email; activating these in WiseCP will create the tenant, or create it here first): {{ result.unknown|join(', ') }}</p>{% endif %}
{% if result.conflict %}<p class="critical"><b>Conflicts</b> (service id already linked to a different tenant): {{ result.conflict|join(', ') }}</p>{% endif %}
{% if result.hub_only %}<p><b>Linked in the hub but not in your WiseCP list</b>: {% for t in result.hub_only %}<a href="/ui/tenants/{{ t.id }}">{{ t.name }}</a> ({{ t.wisecp_service_id }}){{ ', ' if not loop.last }}{% endfor %}</p>{% endif %}</div>{% endif %}
<div class="card"><b>Reconcile with WiseCP</b><p class="muted">Paste your WiseCP services, one per line, as <code>service_id,client_email</code> (the email is optional but lets the hub match unlinked tenants). Nothing changes until you confirm the matches.</p>
<form method="post" action="/ui/wisecp/reconcile"><input type="hidden" name="csrf" value="{{ csrf }}"><textarea name="lines" rows="6" style="width:100%" placeholder="1042,owner@example.com">{{ pasted }}</textarea><p><button>Compare</button></p></form></div>
<h2>Not linked</h2><div class="tablewrap"><table><tr><th>Tenant</th><th>Owner email</th><th>Status</th><th>Link to WiseCP service</th></tr>
{% for t in unlinked %}<tr><td><a href="/ui/tenants/{{ t.id }}">{{ t.name }}</a></td><td>{{ t.owner_email }}</td><td>{{ t.status }}</td><td><form class="inline" method="post" action="/ui/tenants/{{ t.id }}/wisecp-link" style="margin:0"><input type="hidden" name="csrf" value="{{ csrf }}"><input name="wisecp_service_id" placeholder="service id" style="width:120px"><button class="ghost">Link</button></form></td></tr>
{% else %}<tr><td colspan="4" class="muted">Every tenant is linked.</td></tr>{% endfor %}</table></div>
<h2>Linked</h2><div class="tablewrap"><table><tr><th>Tenant</th><th>WiseCP service</th><th>Owner email</th><th>Status</th></tr>
{% for t in linked %}<tr><td><a href="/ui/tenants/{{ t.id }}">{{ t.name }}</a></td><td>{{ t.wisecp_service_id }}</td><td>{{ t.owner_email }}</td><td>{{ t.status }}</td></tr>{% else %}<tr><td colspan="4" class="muted">None yet.</td></tr>{% endfor %}</table></div>{% endblock %}"""

T_ACCOUNT = """{% extends "base" %}{% block body %}<h2>My account</h2>
{% if not is_local %}<div class="card"><p class="muted">You are signed in with single sign-on (or the environment-configured emergency login). Change your password with your identity provider, or with <code>python -m app.cli create-local-user</code>.</p></div>{% else %}
<div class="card"><b>Change my password</b> <span class="muted">({{ me }})</span><form method="post" action="/ui/account/password" autocomplete="off"><input type="hidden" name="csrf" value="{{ csrf }}"><div class="grid2">
<div><label>Current password</label><input name="current" type="password" required autocomplete="current-password"></div>
<div><label>New password (12+ characters)</label><input name="new" type="password" minlength="12" required autocomplete="new-password"></div>
<div><label>Repeat new password</label><input name="confirm" type="password" minlength="12" required autocomplete="new-password"></div><div><button>Change password</button></div></div></form></div>{% endif %}
{% if local_enabled %}<h2>Staff logins</h2><div class="card"><div class="tablewrap"><table><tr><th>Username</th><th>Created</th><th></th></tr>
{% for u in users %}<tr><td>{{ u.username }}</td><td>{{ u.created_at.strftime('%Y-%m-%d') }}</td><td>{% if u.username != me %}<form method="post" action="/ui/account/users/{{ u.username }}/delete" onsubmit="return confirm('Delete this login?')" style="margin:0"><input type="hidden" name="csrf" value="{{ csrf }}"><button class="ghost">Delete</button></form>{% else %}<span class="muted">you</span>{% endif %}</td></tr>{% endfor %}</table></div>
<form method="post" action="/ui/account/users" autocomplete="off"><input type="hidden" name="csrf" value="{{ csrf }}"><div class="grid2"><div><label>New username</label><input name="username" required maxlength="88"></div>
<div><label>Password (12+ characters)</label><input name="password" type="password" minlength="12" required autocomplete="new-password"></div><div><button>Add staff login</button></div></div></form>
<p class="muted">A second login lets one person propose an adjustment and the other approve it.</p></div>{% endif %}{% endblock %}"""

ui.env.loader.mapping.update({"tenant_ops": T_TENANT_OPS, "job_retry": T_JOB_RETRY, "jobs": T_JOBS, "health": T_HEALTH,
                              "wisecp_sync": T_WISECP, "account": T_ACCOUNT})
ui.env.globals["channel_types"] = CHANNEL_TYPES


def _tenant(db: Session, tid: str) -> Tenant:
    return db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))


def tenant_ctx(db: Session, t: Tenant) -> dict:
    return dict(
        jobs=db.scalars(select(ProvisioningJob).where(ProvisioningJob.tenant_id == t.id).order_by(ProvisioningJob.created_at.desc()).limit(6)).all(),
        channels=db.scalars(select(TenantChannel).where(TenantChannel.tenant_id == t.id, TenantChannel.status != "removed").order_by(TenantChannel.created_at)).all(),
        members=db.scalars(select(TenantMember).where(TenantMember.tenant_id == t.id).order_by(TenantMember.created_at)).all(),
        next_url=f"/ui/tenants/{t.id}")


# ------------------------------------------------------------------------------------------------ jobs
@router.get("/ui/jobs", response_class=HTMLResponse)
def ui_jobs(status: str = "problems", user=Depends(staff), db: Session = Depends(get_db)):
    q = select(ProvisioningJob).order_by(ProvisioningJob.created_at.desc()).limit(200)
    if status == "problems":
        q = q.where(ProvisioningJob.status.in_(("dead", "blocked")))
    elif status != "all":
        q = q.where(ProvisioningJob.status == status)
    rows = db.scalars(q).all()
    names = {t.id: t.name for t in db.scalars(select(Tenant).where(Tenant.id.in_({j.tenant_id for j in rows} or {""})))}
    return render("jobs", user, staff=True, rows=rows, names=names, status=status, csrf=user.csrf, next_url="/ui/jobs")


def _opt_int(v: str, name: str):
    v = (v or "").strip()
    if not v:
        return None
    if not v.isdigit():
        raise HTTPException(422, f"{name} must be a whole number")
    return int(v)


@router.post("/ui/jobs/{jid}/retry")
def ui_job_retry(jid: str, chatwoot_account_id: str = Form(""), chatwoot_user_id: str = Form(""), confirm_not_created: str = Form(""),
                 next: str = Form("/ui/jobs"), csrf: str = Form(...), user=Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    j = db.get(ProvisioningJob, jid) or (_ for _ in ()).throw(HTTPException(404))
    acc, usr = _opt_int(chatwoot_account_id, "account id"), _opt_int(chatwoot_user_id, "user id")
    try:
        jobs_svc.requeue(db, j, acc, usr, bool(confirm_not_created))
    except ValueError as e:
        db.rollback()
        raise HTTPException(409, str(e))
    ts.audit(db, str(user), "job.retry", j.tenant_id, {"job": j.id, "adopted_account": acc, "adopted_user": usr})
    db.commit()
    return RedirectResponse(next if next.startswith("/ui/") else "/ui/jobs", status_code=303)


# ------------------------------------------------------------------------------------------------ channels and members
@router.post("/ui/tenants/{tid}/channels")
def ui_channel_add(tid: str, channel_type: str = Form(...), display_name: str = Form(...), phone_number: str = Form(""), external_id: str = Form(""),
                   external_account_id: str = Form(""), chatwoot_inbox_id: str = Form(""), csrf: str = Form(...), user=Depends(staff),
                   db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    t = _tenant(db, tid)
    try:
        body = ChannelCreate(channel_type=channel_type, display_name=display_name.strip(), phone_number=re.sub(r"\D", "", phone_number) or None,
                             external_id=external_id.strip() or None, external_account_id=external_account_id.strip() or None,
                             chatwoot_inbox_id=_opt_int(chatwoot_inbox_id, "inbox id"))
    except ValidationError as e:
        raise HTTPException(422, "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()))
    try:
        ch = chs.create_channel(db, t.id, body.model_dump())
    except HTTPException as e:
        db.rollback()
        raise HTTPException(e.status_code, (e.detail or {}).get("message", "could not add the channel") if isinstance(e.detail, dict) else str(e.detail))
    ts.audit(db, str(user), "channel.create", tid, {"channel": ch.id, "type": ch.channel_type})
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


def _chan(db: Session, tid: str, cid: str) -> TenantChannel:
    c = db.get(TenantChannel, cid)
    if not c or c.tenant_id != tid or c.status == "removed":
        raise HTTPException(404)
    return c


@router.post("/ui/tenants/{tid}/channels/{cid}/status")
def ui_channel_status(tid: str, cid: str, status: str = Form(...), csrf: str = Form(...), user=Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    if status not in ("pending", "connected", "disconnected", "error"):
        raise HTTPException(422, "unknown status")
    c = _chan(db, tid, cid)
    before, c.status = c.status, status
    ts.audit(db, str(user), "channel.update", tid, {"channel": c.id, "status": [before, status]})
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


@router.post("/ui/tenants/{tid}/channels/{cid}/remove")
def ui_channel_remove(tid: str, cid: str, csrf: str = Form(...), user=Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    c = _chan(db, tid, cid)
    c.status = "removed"
    ts.audit(db, str(user), "channel.remove", tid, {"channel": c.id})
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


@router.post("/ui/tenants/{tid}/members")
def ui_member_add(tid: str, email: str = Form(...), role: str = Form("member"), csrf: str = Form(...), user=Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    _tenant(db, tid)
    email = email.strip().lower()
    if role not in ("owner", "admin", "billing", "member") or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "enter a valid email and role")
    m = db.scalar(select(TenantMember).where(TenantMember.tenant_id == tid, TenantMember.email == email))
    if m:
        m.role, m.status = role, "active"
    else:
        db.add(TenantMember(tenant_id=tid, email=email, role=role, status="active"))
    ts.audit(db, str(user), "member.upsert", tid, {"email": email, "role": role})
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


@router.post("/ui/tenants/{tid}/members/{mid}/revoke")
def ui_member_revoke(tid: str, mid: str, csrf: str = Form(...), user=Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    m = db.get(TenantMember, mid)
    if not m or m.tenant_id != tid:
        raise HTTPException(404)
    m.status = "revoked"
    ts.audit(db, str(user), "member.revoke", tid, {"email": m.email})
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


# ------------------------------------------------------------------------------------------------ WiseCP sync
def _wisecp_page(db: Session, user, result=None, pasted=""):
    rows = db.scalars(select(Tenant).where(Tenant.status.notin_(("terminated",))).order_by(Tenant.name)).unique().all()
    return render("wisecp_sync", user, staff=True, linked=[t for t in rows if t.wisecp_service_id], unlinked=[t for t in rows if not t.wisecp_service_id],
                  result=result, pasted=pasted, csrf=user.csrf)


@router.get("/ui/wisecp", response_class=HTMLResponse)
def ui_wisecp(user=Depends(staff), db: Session = Depends(get_db)):
    return _wisecp_page(db, user)


@router.post("/ui/wisecp/reconcile", response_class=HTMLResponse)
def ui_wisecp_reconcile(lines: str = Form(""), csrf: str = Form(...), user=Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    listed: dict[str, str] = {}
    for raw in lines.splitlines()[:5000]:
        parts = [p.strip() for p in re.split(r"[,;\t ]+", raw.strip()) if p.strip()]
        if parts:
            listed[parts[0][:64]] = (parts[1].lower() if len(parts) > 1 else "")
    tenants = db.scalars(select(Tenant).where(Tenant.status != "terminated")).unique().all()
    by_sid = {t.wisecp_service_id: t for t in tenants if t.wisecp_service_id}
    unlinked_by_email: dict[str, list[Tenant]] = {}
    for t in tenants:
        if not t.wisecp_service_id:
            unlinked_by_email.setdefault(t.owner_email.lower(), []).append(t)
    res = dict(ok=[], can_link=[], unknown=[], conflict=[], hub_only=[])
    claimed: set[str] = set()
    for sid, email in listed.items():
        if sid in by_sid:
            res["ok"].append(sid)
            continue
        cands = [t for t in unlinked_by_email.get(email, []) if t.id not in claimed] if email else []
        if len(cands) == 1:
            claimed.add(cands[0].id)
            res["can_link"].append(dict(sid=sid, tid=cands[0].id, name=cands[0].name, email=cands[0].owner_email))
        else:
            res["unknown"].append(sid + (" (several tenants share that email)" if len(cands) > 1 else ""))
    res["hub_only"] = [t for sid, t in by_sid.items() if sid not in listed] if listed else []
    return _wisecp_page(db, user, res, lines)


@router.post("/ui/wisecp/apply")
def ui_wisecp_apply(pair: list[str] = Form(default=[]), csrf: str = Form(...), user=Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    done = 0
    for item in pair[:500]:
        tid, _, sid = item.partition("|")
        t = db.get(Tenant, tid)
        if not t or t.wisecp_service_id or not sid or db.scalar(select(Tenant.id).where(Tenant.wisecp_service_id == sid)):
            continue                                    # changed since the comparison: skip rather than overwrite
        t.wisecp_service_id = sid
        ts.audit(db, str(user), "tenant.wisecp_link", t.id, {"before": None, "after": sid, "via": "reconcile"})
        done += 1
    db.commit()
    return RedirectResponse("/ui/wisecp", status_code=303)


# ------------------------------------------------------------------------------------------------ health
@router.get("/ui/health", response_class=HTMLResponse)
def ui_health(user=Depends(staff), db: Session = Depends(get_db)):
    s = get_settings()
    return render("health", user, staff=True, checks=ops_svc.checks(db), alerts_on=bool(s.ops_alert_email and s.smtp_host), alert_email=s.ops_alert_email,
                  public_url=s.public_url, wisecp_ok=bool(s.wisecp_api_url and s.wisecp_api_key))


# ------------------------------------------------------------------------------------------------ my account / staff logins
def _local_name(user) -> str | None:
    sub = str(getattr(user, "sub", ""))
    return sub[len("break-glass:"):] if sub.startswith("break-glass:") else None


@router.get("/ui/account", response_class=HTMLResponse)
def ui_account(user=Depends(staff), db: Session = Depends(get_db)):
    s = get_settings()
    name = _local_name(user)
    users = db.scalars(select(StaffLocalUser).order_by(StaffLocalUser.username)).all() if s.local_login_enabled else []
    return render("account", user, staff=True, is_local=bool(name and db.get(StaffLocalUser, name)), local_enabled=s.local_login_enabled,
                  users=users, csrf=user.csrf)


@router.post("/ui/account/password")
def ui_account_password(current: str = Form(...), new: str = Form(...), confirm: str = Form(...), csrf: str = Form(...), user=Depends(staff),
                        db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    name = _local_name(user)
    row = db.get(StaffLocalUser, name) if name else None
    if row is None:
        raise HTTPException(409, "this login is not managed here")
    if not verify_password(current, row.password_hash):
        ts.audit(db, str(user), "staff.password_change", None, {"error": "wrong current password"}, "failure")
        db.commit()
        raise HTTPException(403, "current password is wrong")
    if new != confirm:
        raise HTTPException(422, "the two new passwords do not match")
    try:
        row.password_hash = hash_password(new, min_length=12)
    except ValueError as e:
        raise HTTPException(422, str(e))
    row.updated_at = now()
    ts.audit(db, str(user), "staff.password_change", None)
    db.commit()
    return RedirectResponse("/ui/account", status_code=303)


@router.post("/ui/account/users")
def ui_account_user_add(username: str = Form(...), password: str = Form(...), csrf: str = Form(...),
                        user=Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    if not get_settings().local_login_enabled:
        raise HTTPException(404)
    username = username.strip()
    if not username or len(username) > 88 or re.search(r"\s", username):
        raise HTTPException(422, "username must be 1-88 characters with no spaces")
    if db.get(StaffLocalUser, username):
        raise HTTPException(409, "that username already exists")
    try:
        h = hash_password(password, min_length=12)
    except ValueError as e:
        raise HTTPException(422, str(e))
    db.add(StaffLocalUser(username=username, password_hash=h))
    ts.audit(db, str(user), "staff.user_create", None, {"username": username})
    db.commit()
    return RedirectResponse("/ui/account", status_code=303)


@router.post("/ui/account/users/{username}/delete")
def ui_account_user_delete(username: str, csrf: str = Form(...), user=Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    if username == _local_name(user):
        raise HTTPException(409, "you cannot delete the login you are using")
    row = db.get(StaffLocalUser, username) or (_ for _ in ()).throw(HTTPException(404))
    db.delete(row)
    ts.audit(db, str(user), "staff.user_delete", None, {"username": username})
    db.commit()
    return RedirectResponse("/ui/account", status_code=303)
