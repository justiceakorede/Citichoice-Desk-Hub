"""Staff admin UI (HTTP Basic) and the customer's read-only usage page (signed link)."""
import datetime as dt
import re
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from itsdangerous import BadSignature, URLSafeTimedSerializer
from jinja2 import DictLoader, Environment, select_autoescape
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import branding, money
from ..auth import staff as staff_auth
from ..config import get_settings
from ..db import get_db
from ..models import AdjustmentRequest, AuditLog, FxRate, LedgerEntry, NotificationLog, NotifyTemplate, RateCard, Tenant, now, uid
from .admin import get_chatwoot
from ..services import tenants as ts
from ..services import wallet as wl
from ..services import adjustments as adj_svc, fx as fx_svc, jobs, lifecycle as lc, rates as rates_svc

router = APIRouter()

BASE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"><title>{{ title }}</title><style>
:root{--bg:#F5F8FB;--card:#fff;--ink:#001A32;--muted:#46596E;--line:#D8E2EC;--head:#fff;--accent:#D6336C;--on-accent:#fff;--accent-soft:#FCEFF3;--ring:rgba(214,51,108,.2);--ok:#E8F6EE;--okt:#15803D;--bad:#FDECEC;--badt:#DC2626;--warn:#FEF3DC;--warnt:#B45309;--subtle:#F5F8FB;--border-strong:#B9C8D8;--shadow:0 1px 2px rgba(0,26,50,.08)}
@media(prefers-color-scheme:dark){:root{--bg:#001A32;--card:#0B2540;--ink:#F5F8FB;--muted:#B9C8D8;--line:#1F4268;--head:#0B2540;--accent:#DC5181;--on-accent:#001A32;--accent-soft:#23233F;--ring:rgba(220,81,129,.28);--ok:#0E3326;--okt:#4ADE80;--bad:#3F1417;--badt:#F87171;--warn:#3A2A08;--warnt:#FBBF24;--subtle:#00152A;--border-strong:#2D5784;--shadow:0 1px 2px rgba(0,0,0,.4)}}
*{box-sizing:border-box}body{font:14px/1.55 'Plus Jakarta Sans',ui-sans-serif,system-ui,-apple-system,Segoe UI,sans-serif;margin:0;background:var(--bg);color:var(--ink);-webkit-font-smoothing:antialiased}
header{background:var(--head);color:var(--ink);padding:10px clamp(14px,3vw,32px);display:flex;gap:6px 18px;align-items:center;flex-wrap:wrap;position:sticky;top:0;z-index:5;border-bottom:1px solid var(--line);box-shadow:var(--shadow)}
header b{margin-right:8px;color:var(--ink);font-weight:800;letter-spacing:-.03em}header b .brand{color:var(--accent)}header a{color:var(--muted);text-decoration:none;padding:7px 10px;border-radius:10px;font-weight:600}header a:hover{background:var(--accent-soft);color:var(--accent)}
main{max-width:1280px;margin:24px auto;padding:0 24px 48px}h2{font-size:21px;line-height:1.3;letter-spacing:-.02em;font-weight:700;margin:24px 0 12px}
.tablewrap,main>table{display:block;overflow-x:auto;-webkit-overflow-scrolling:touch}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:14px;overflow:hidden}
th,td{padding:10px 12px;text-align:left;border-bottom:1px solid var(--line);white-space:nowrap}td{white-space:normal}th{font-size:11px;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);background:var(--subtle)}
tr:last-child td{border-bottom:0}a{color:var(--accent)}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin:0 0 16px;box-shadow:var(--shadow)}
.row{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}.row>.card{margin:0}
.big{font-size:26px;font-weight:700;letter-spacing:-.02em}.muted{color:var(--muted)}
.pill{display:inline-flex;align-items:center;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:700;background:var(--subtle);color:var(--muted);border:1px solid var(--line)}
.active{background:var(--ok);color:var(--okt)}.suspended,.cancelled{background:var(--bad);color:var(--badt)}.pending{background:var(--warn);color:var(--warnt)}
.zero,.critical{color:var(--badt)}.low{color:var(--warnt)}
input,select,button,textarea{font:500 14px 'Plus Jakarta Sans',ui-sans-serif,system-ui,sans-serif;padding:8px 11px;border:1px solid var(--border-strong);border-radius:10px;background:var(--card);color:var(--ink);max-width:100%}
input:focus,select:focus,textarea:focus{outline:0;border-color:var(--accent);box-shadow:0 0 0 3px var(--ring)}
button{background:var(--accent);border-color:var(--accent);color:var(--on-accent);cursor:pointer;font-weight:700;transition:filter .2s,transform .12s}button:hover{filter:brightness(1.08)}button:active{transform:scale(.98)}button.ghost{background:transparent;color:var(--ink);border-color:var(--line)}
form.inline{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:6px 0}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;align-items:end}.grid2 label{display:block;font-size:12px;color:var(--muted);margin-bottom:3px}.grid2 input,.grid2 select{width:100%}
@media(max-width:640px){main{margin-top:12px}.big{font-size:22px}th,td{padding:8px}}
header .links{display:flex;gap:4px 8px;align-items:center;flex-wrap:wrap;flex:1}header .who{margin-left:auto;color:var(--muted);font-size:13px}
.navtoggle{display:none}.burger{display:none;margin-left:auto;font-size:24px;line-height:1;cursor:pointer;padding:2px 10px;border-radius:8px;color:var(--ink)}.burger:hover{background:var(--accent-soft);color:var(--accent)}
@media(max-width:980px){.burger{display:block}header .links{display:none;flex-direction:column;align-items:stretch;width:100%;flex:none;gap:2px;padding:6px 0}.navtoggle:checked ~ .links{display:flex}
header .links a{padding:10px 12px}header .who{margin:6px 12px}header .links form{margin:4px 12px !important}main{padding:0 14px 40px}}
@media(max-width:480px){.row{grid-template-columns:1fr}h2{font-size:18px}.card{padding:14px}}
.kpi{font-size:28px;font-weight:700;letter-spacing:-.025em}.kpi small{font-size:13px;font-weight:500;color:var(--muted)}
@media(max-width:480px){main{padding-left:12px;padding-right:12px}.card{padding:14px}}
</style></head><body><header><a href="/ui" aria-label="Citichoice Desk" style="padding:0;margin-right:8px;display:flex">{{ logo|safe }}</a>{% if staff %}<input type="checkbox" id="navtoggle" class="navtoggle" aria-label="Menu"><label for="navtoggle" class="burger" title="Menu">&#9776;</label>
<nav class="links"><a href="/ui/overview">Overview</a><a href="/ui">Tenants</a><a href="/ui/plans">Plans</a><a href="/ui/rates">Rates &amp; FX</a><a href="/ui/adjustments">Adjustments</a><a href="/ui/notifications">Notifications</a><a href="/ui/templates">Templates</a><a href="/ui/audit">Audit</a><a href="/ui/jobs">Jobs</a><a href="/ui/wisecp">WiseCP</a><a href="/ui/health">Health</a><a href="/ui/account">Account</a>
<span class="who">{{ me }}</span><form method="post" action="/auth/logout" style="margin:0"><input type="hidden" name="csrf" value="{{ me_csrf }}"><button class="ghost">Sign out</button></form></nav>{% endif %}</header>
<main>{% block body %}{% endblock %}</main></body></html>"""

T_BROKEN = """{% extends "base" %}{% block body %}<h2>{{ t.name }} <span class="pill {{ t.status }}">{{ t.status }}</span></h2>
<div class="card"><b>This tenant's details could not be loaded.</b><p class="muted">{{ err }}</p><p>The hub log has the full error. You can still remove the tenant below.</p></div>
<h2>Delete tenant</h2><div class="card"><form method="post" action="/ui/tenants/{{ t.id }}/delete" onsubmit="return confirm('Permanently delete this tenant?')"><input type="hidden" name="csrf" value="{{ csrf }}"><div class="grid2">
<div><label>Type the slug <b>{{ t.slug }}</b></label><input name="confirm" autocomplete="off" required></div><div><label>Type DELETE-HISTORY to erase credit and money history too</label><input name="purge" autocomplete="off"></div>
<div><button style="background:#c0392b;border-color:#c0392b">Delete permanently</button></div></div></form></div>{% endblock %}"""

T_NOTES = """{% extends "base" %}{% block body %}<h2>Notifications sent</h2>
<div class="card"><form class="inline" method="get" action="/ui/notifications"><select name="tenant"><option value="">All customers</option>{% for tid, nm in names %}<option value="{{ tid }}" {{ 'selected' if tid==tenant }}>{{ nm }}</option>{% endfor %}</select>
<select name="kind"><option value="">All kinds</option>{% for k, lbl in (("daily_report","Daily report"),("weekly_report","Weekly report"),("monthly_report","Monthly report"),("report_on_demand","Sent on demand"),("low_balance","Low balance"),("test","Template tests")) %}<option value="{{ k }}" {{ 'selected' if kind==k }}>{{ lbl }}</option>{% endfor %}</select>
<select name="channel"><option value="">WhatsApp and email</option><option value="whatsapp" {{ 'selected' if channel=='whatsapp' }}>WhatsApp</option><option value="email" {{ 'selected' if channel=='email' }}>Email</option></select>
<select name="status"><option value="">Any result</option><option value="sent" {{ 'selected' if status=='sent' }}>Sent</option><option value="failed" {{ 'selected' if status=='failed' }}>Failed</option></select>
<select name="per">{% for o in ('20','50','100') %}<option value="{{ o }}" {{ 'selected' if o==per }}>{{ o }} per page</option>{% endfor %}</select><button class="ghost">Apply</button>
<span class="muted">{{ total }} record(s){% if pages > 1 %} &middot; page {{ page }} of {{ pages }}{% endif %}</span>
{% if page > 1 %}<a href="{{ base }}&page={{ page-1 }}">&laquo; Newer</a>{% endif %}{% if page < pages %}<a href="{{ base }}&page={{ page+1 }}">Older &raquo;</a>{% endif %}</form></div>
<div class="tablewrap"><table><tr><th>When</th><th>Customer</th><th>Kind</th><th>Channel</th><th>To</th><th>Result</th><th></th></tr>
{% for n in rows %}<tr><td>{{ n.created_at.strftime('%Y-%m-%d %H:%M') }}</td><td>{{ lookup.get(n.tenant_id, n.tenant_id) }}</td><td>{{ n.kind }}</td><td>{{ n.channel }}</td><td>{{ n.recipient }}</td>
<td><span class="pill {{ 'active' if n.status=='sent' else 'suspended' }}">{{ n.status }}</span> <span class="muted">{{ n.detail or '' }}</span></td><td><a href="/ui/notifications/{{ n.id }}">View</a></td></tr>
{% else %}<tr><td colspan="7" class="muted">Nothing here yet. Reports and alerts appear after notify-run sends them.</td></tr>{% endfor %}</table></div>{% endblock %}"""

T_TEMPLATES = """{% extends "base" %}{% block body %}<h2>Notification templates</h2>
<div class="card"><b>Placeholders</b> <span class="muted">(write them with double braces, for example {{ '{{business}}' }})</span>
<div class="tablewrap"><table>{% for k, d in ph.items() %}<tr><td><code>{{ '{{' ~ k ~ '}}' }}</code></td><td class="muted">{{ d }}</td></tr>{% endfor %}</table></div>
<p class="muted">Email: HTML is sent together with the plain-text version. Values are escaped in the HTML automatically, except the ones ending in <code>_html</code>. WhatsApp: the wording itself is fixed by Meta's approved template. Here you choose the template name and what goes into each numbered variable.</p></div>
{% for key, title in (('report','Report (daily, weekly, monthly and on demand)'),('low_balance','Low-balance alert')) %}{% set tp = tpls[key] %}
<h2>{{ title }} {% if tp.customised %}<span class="pill active">customised</span>{% else %}<span class="pill">default</span>{% endif %}</h2>
<div class="card"><form method="post" action="/ui/templates/{{ key }}"><input type="hidden" name="csrf" value="{{ csrf }}">
<label>Email subject</label><input name="email_subject" value="{{ tp.email_subject }}" style="width:100%">
<label>Email HTML</label><textarea name="email_html" rows="12" style="width:100%;font-family:ui-monospace,monospace;font-size:12px">{{ tp.email_html }}</textarea>
<label>Email plain text</label><textarea name="email_text" rows="8" style="width:100%;font-family:ui-monospace,monospace;font-size:12px">{{ tp.email_text }}</textarea>
<div class="grid2" style="margin-top:8px"><div><label>WhatsApp template name (as approved in Meta)</label><input name="wa_template" value="{{ tp.wa_template }}"></div>
<div><label>Template language</label><input name="wa_language" value="{{ tp.wa_language }}" style="width:100px"></div></div>
<label>WhatsApp variables, one per line: line 1 fills {{ '{{1}}' }}, line 2 fills {{ '{{2}}' }}, and so on</label><textarea name="wa_params" rows="5" style="width:100%;font-family:ui-monospace,monospace;font-size:12px">{{ tp.wa_params|join('\n') }}</textarea>
<label>Approved WhatsApp wording (only for previews and the log; must match what Meta approved)</label><textarea name="wa_wording" rows="3" style="width:100%">{{ tp.wa_wording }}</textarea>
<p style="margin-top:10px"><button>Save</button> <button class="ghost" formaction="/ui/templates/{{ key }}/preview" formtarget="_blank">Preview</button></p></form>
<form class="inline" method="post" action="/ui/templates/{{ key }}/test"><input type="hidden" name="csrf" value="{{ csrf }}"><input name="email" placeholder="Send a test to this email"><input name="whatsapp" placeholder="or this WhatsApp number"><button class="ghost">Send test (saved version)</button></form>
{% if tp.customised %}<form method="post" action="/ui/templates/{{ key }}/reset" onsubmit="return confirm('Go back to the built-in wording?')" style="margin-top:6px"><input type="hidden" name="csrf" value="{{ csrf }}"><button class="ghost">Reset to default</button></form>{% endif %}</div>
{% endfor %}{% endblock %}"""

T_PREVIEW = """{% extends "base" %}{% block body %}<h2>Preview ({{ title }})</h2><p class="muted">Sample figures. Nothing was sent or saved.</p>
<div class="card"><b>Email</b><p class="muted">Subject: <b>{{ r.subject }}</b></p><iframe sandbox srcdoc="{{ r.html }}" style="width:100%;height:600px;border:1px solid var(--line);border-radius:10px;background:#fff"></iframe>
<p class="muted">Plain-text version:</p><pre style="white-space:pre-wrap">{{ r.text }}</pre></div>
<div class="card"><b>WhatsApp</b><p class="muted">Template: {{ wa_template }} ({{ wa_language }})</p><div style="background:#dcf8c6;color:#111;padding:12px 14px;border-radius:12px;max-width:420px;white-space:pre-wrap">{{ r.wa_wording }}</div>
<p class="muted">Values sent: {{ r.wa_params|join(' | ') }}</p></div>{% endblock %}"""

T_NOTE = """{% extends "base" %}{% block body %}<h2>Notification</h2>
<div class="card"><div class="grid2"><div><div class="muted">When</div>{{ n.created_at.strftime('%Y-%m-%d %H:%M:%S') }} UTC</div><div><div class="muted">Customer</div>{{ who }}</div><div><div class="muted">Kind</div>{{ n.kind }}</div>
<div><div class="muted">Channel</div>{{ n.channel }}</div><div><div class="muted">To</div>{{ n.recipient }}</div><div><div class="muted">Result</div><span class="pill {{ 'active' if n.status=='sent' else 'suspended' }}">{{ n.status }}</span> {{ n.detail or '' }}</div></div></div>
{% if n.channel == 'email' %}<div class="card"><b>Subject:</b> {{ n.subject }}<br><br>{% if n.content_html %}<iframe sandbox srcdoc="{{ n.content_html }}" style="width:100%;height:600px;border:1px solid var(--line);border-radius:10px;background:#fff"></iframe>{% endif %}
{% if n.content_text %}<p class="muted">Plain-text version sent with it:</p><pre style="white-space:pre-wrap">{{ n.content_text }}</pre>{% else %}<p class="muted">The content was not recorded for this older entry (it was sent before content logging existed).</p>{% endif %}</div>
{% else %}<div class="card"><b>WhatsApp template:</b> {{ n.wa_template }}<br><br>{% if n.content_text %}<div style="background:#dcf8c6;color:#111;padding:12px 14px;border-radius:12px;max-width:420px;white-space:pre-wrap">{{ n.content_text }}</div>
<p class="muted">Values sent: {{ (n.wa_params or [])|join(' | ') }}</p>{% else %}<p class="muted">The content was not recorded for this older entry (it was sent before content logging existed).</p>{% endif %}</div>{% endif %}
<p><a href="javascript:history.back()">&laquo; Back</a></p>{% endblock %}"""

T_OVERVIEW = """{% extends "base" %}{% block body %}<h2>Overview</h2>
<div class="row">
<div class="card"><div class="muted">Customers</div><div class="kpi">{{ counts.get('active', 0) }} <small>active</small></div><div class="muted">{{ counts.get('suspended', 0) }} suspended &middot; {{ counts.get('cancelling', 0) + counts.get('cancelled', 0) }} cancelled &middot; {{ counts.get('provisioning_failed', 0) + counts.get('pending', 0) }} need attention</div></div>
<div class="card"><div class="muted">Messages this month</div><div class="kpi">{{ '{:,}'.format(msgs) }}</div><div class="muted">billed WhatsApp messages (all customers)</div></div>
<div class="card"><div class="muted">Waiting for you</div><div class="kpi">{{ pending_adj + bad_jobs }}</div><div class="muted"><a href="/ui/adjustments">{{ pending_adj }} adjustment(s)</a> &middot; {{ bad_jobs }} stuck job(s)</div></div>
<div class="card"><div class="muted">Last runs</div><div>FX rates: <b>{{ fx_at }}</b></div><div>Meta billing: <b>{{ meta_at }}</b></div></div>
</div>
<h2>Customer wallets</h2><div class="tablewrap"><table><tr><th>Currency</th><th>Customers</th><th>Total credit</th><th>Total owed</th><th>Spent this month</th></tr>
{% for r in wallets %}<tr><td>{{ r.cur }}</td><td>{{ r.n }}</td><td>{{ r.balance }}</td><td>{{ r.owed }}</td><td>{{ r.spent }}</td></tr>{% else %}<tr><td colspan="5" class="muted">No wallets yet.</td></tr>{% endfor %}</table></div>
<h2>Needs attention</h2><div class="tablewrap"><table><tr><th>Customer</th><th>Status</th><th>Credit</th><th>Alert</th></tr>
{% for r in attention %}<tr><td><a href="/ui/tenants/{{ r.id }}">{{ r.name }}</a></td><td><span class="pill {{ r.status }}">{{ r.status }}</span></td><td>{{ r.balance }}</td><td class="{{ r.alert }}">{{ r.alert }}</td></tr>{% else %}<tr><td colspan="4" class="muted">Everyone is fine.</td></tr>{% endfor %}</table></div>{% endblock %}"""

T_PLANS = """{% extends "base" %}{% block body %}<h2>Plans</h2>
<p class="muted">What each plan allows. Changing a plan applies to every customer on it who has no custom override, and updates their Chatwoot limits within a minute. Leave a number blank only if every customer on that plan has an override.</p>
{% for p in plans %}<div class="card"><form method="post" action="/ui/plans/{{ p.code }}">
<input type="hidden" name="csrf" value="{{ csrf }}"><div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:10px"><b>{{ p.code }}</b><span class="muted">{{ counts.get(p.id, 0) }} customer(s) on this plan{% if not p.active %} &middot; <span class="pill suspended">inactive</span>{% endif %}</span></div>
<div class="grid2"><div><label>Display name</label><input name="name" value="{{ p.name }}" required></div>
<div><label>Seats (agents)</label><input name="seats" inputmode="numeric" value="{{ p.seats if p.seats is not none else '' }}"></div>
<div><label>Channels</label><input name="channels" inputmode="numeric" value="{{ p.channels if p.channels is not none else '' }}"></div>
<div><label>AI replies / month</label><input name="ai_replies" inputmode="numeric" value="{{ p.ai_replies if p.ai_replies is not none else '' }}"></div>
<div><label>Default markup (x)</label><input name="default_markup" inputmode="decimal" value="{{ p.default_markup if p.default_markup is not none else '' }}" placeholder="e.g. 1.25"></div>
<div><label>Knowledge base level</label><select name="kb_level">{% for k in ('basic','standard','advanced') %}<option {{ 'selected' if p.kb_level==k }}>{{ k }}</option>{% endfor %}</select></div>
<div><label>Status</label><select name="active"><option value="1" {{ 'selected' if p.active }}>Active</option><option value="0" {{ 'selected' if not p.active }}>Inactive</option></select></div>
<div><button>Save {{ p.code }}</button></div></div></form></div>{% endfor %}
<h2>New plan</h2><div class="card"><form method="post" action="/ui/plans"><input type="hidden" name="csrf" value="{{ csrf }}">
<div class="grid2"><div><label>Code (lowercase)</label><input name="code" pattern="[a-z0-9_-]{2,40}" required placeholder="enterprise"></div><div><label>Display name</label><input name="name" required></div>
<div><label>Seats</label><input name="seats" inputmode="numeric"></div><div><label>Channels</label><input name="channels" inputmode="numeric"></div><div><label>AI replies / month</label><input name="ai_replies" inputmode="numeric"></div>
<div><label>Default markup (x)</label><input name="default_markup" inputmode="decimal"></div><div><button>Create plan</button></div></div></form></div>{% endblock %}"""

T_NEW = """{% extends "base" %}{% block body %}<h2>New tenant</h2>
<div class="card"><form method="post" action="/ui/tenants"><input type="hidden" name="csrf" value="{{ csrf }}"><div class="grid2">
<div><label>Business / workspace name</label><input name="name" required maxlength="200"></div>
<div><label>Owner email</label><input name="owner_email" type="email" required></div>
<div><label>Owner name</label><input name="owner_name" maxlength="200"></div>
<div><label>Plan</label><select name="plan" required>{% for p in plans %}<option value="{{ p.code }}">{{ p.name }} ({{ p.code }})</option>{% endfor %}</select></div>
<div><label>Billing currency (cannot be changed later)</label><select name="billing_currency" required>{% for c in currencies %}<option value="{{ c.code }}" {{ 'selected' if c.code=='NGN' }}>{{ c.code }} - {{ c.name }}</option>{% endfor %}</select></div>
<div><label>WiseCP service ID (optional, link later)</label><input name="wisecp_service_id" maxlength="64" placeholder="leave blank for now"></div>
<div><label>Existing Chatwoot account ID (optional)</label><input name="chatwoot_account_id" inputmode="numeric" placeholder="adopt an existing workspace"></div>
<div><label><input type="checkbox" name="create_owner_user" value="1" checked> Create the owner's Chatwoot login</label></div>
<div><button>Create tenant</button></div></div>
<p class="muted">The workspace is created in Chatwoot in the background and the tenant shows as pending until then. Add funds, change limits and link the WiseCP service from the tenant page afterwards.</p></form></div>{% endblock %}"""

T_LINK = """{% extends "base" %}{% block body %}<h2>Sign-in link for {{ t.name }}</h2>
<div class="card"><p>One-time link to the customer's workspace. It is shown once and is not stored.</p><p><a href="{{ link }}" rel="noopener noreferrer">{{ link }}</a></p><p><a href="/ui/tenants/{{ t.id }}">&laquo; Back to tenant</a></p></div>{% endblock %}"""

T_LIST = """{% extends "base" %}{% block body %}<h2>Tenants <a href="/ui/tenants/new" style="font-size:14px;margin-left:10px">+ New tenant</a></h2>
<div class="card"><form class="inline" method="get" action="/ui"><input name="q" value="{{ q }}" placeholder="Search name, slug or email" style="min-width:240px">
<select name="status"><option value="">All statuses</option>{% for st in ('active','suspended','pending','provisioning_failed','cancelling','cancelled','terminated') %}<option value="{{ st }}" {{ 'selected' if st==status }}>{{ st }}</option>{% endfor %}</select>
<select name="per">{% for o in ('10','20','50','100','all') %}<option value="{{ o }}" {{ 'selected' if o==per }}>{{ 'All' if o=='all' else o ~ ' per page' }}</option>{% endfor %}</select><button class="ghost">Apply</button>
<span class="muted">{{ total }} tenant(s){% if pages > 1 %} &middot; page {{ page }} of {{ pages }}{% endif %}</span>
{% if page > 1 %}<a href="/ui?q={{ q|urlencode }}&status={{ status }}&per={{ per }}&page={{ page-1 }}">&laquo; Prev</a>{% endif %}{% if page < pages %}<a href="/ui?q={{ q|urlencode }}&status={{ status }}&per={{ per }}&page={{ page+1 }}">Next &raquo;</a>{% endif %}</form></div>
<div class="tablewrap"><table><tr><th>Name</th><th>Plan</th><th>Status</th><th>Wallet</th><th>AI</th><th>Seats</th><th>Channels</th></tr>
{% for s in rows %}<tr><td><a href="/ui/tenants/{{ s.id }}">{{ s.name }}</a></td><td>{{ s.plan }}</td><td><span class="pill {{ s.status }}">{{ s.status }}{% if s.suspend_mode!='none' %} / {{ s.suspend_mode }}{% endif %}</span></td>
<td class="{{ s.wallet.alert or '' }}">{{ fmt(s.wallet.balance_micro, s.wallet.currency) }}</td><td>{{ s.ai_replies.used }}/{{ s.ai_replies.limit }}</td><td>{{ s.seats.used }}/{{ s.seats.limit }}</td><td>{{ s.channels.used }}/{{ s.channels.limit }}</td></tr>
{% else %}<tr><td colspan="7" class="muted">No tenants match.</td></tr>{% endfor %}</table></div>{% endblock %}"""

T_TENANT = """{% extends "base" %}{% block body %}<h2>{{ t.name }} <span class="pill {{ s.status }}">{{ s.status }}</span></h2>
<p class="muted">{{ t.owner_email }} &middot; WiseCP service {{ t.wisecp_service_id or "not linked" }} &middot; plan {{ t.plan }} &middot; markup {{ t.markup }}x &middot; Chatwoot account {{ t.chatwoot_account_id or '-' }}</p>
<div class="row"><div class="card"><div class="muted">Wallet funds</div><div class="big {{ s.wallet.alert or '' }}">{{ fmt(s.wallet.balance_micro, s.wallet.currency) }}</div>
<div class="muted">Held for sends: {{ fmt(s.wallet.reserved_micro, s.wallet.currency) }} &middot; Credit limit: {{ s.wallet.credit_limit }}</div>
{% if s.wallet.receivable_micro %}<div class="critical"><b>Owes: {{ s.wallet.receivable }}</b></div>{% endif %}</div>
<div class="card"><div class="muted">AI replies this month</div><div class="big">{{ s.ai_replies.used }} / {{ s.ai_replies.limit }}</div></div>
<div class="card"><div class="muted">Seats / channels</div><div class="big">{{ s.seats.used }}/{{ s.seats.limit }} &middot; {{ s.channels.used }}/{{ s.channels.limit }}</div></div></div>
<div class="card"><b>Propose a money adjustment</b> <span class="muted">(a different staff member must approve it)</span>
<form class="inline" method="post" action="/ui/tenants/{{ t.id }}/adjustments"><input type="hidden" name="csrf" value="{{ csrf }}">
<select name="kind"><option value="wallet_credit">Credit funds</option><option value="wallet_debit">Take funds back</option><option value="receivable_writeoff">Write off debt</option><option value="manual_charge">Add a missed charge</option><option value="usage_reversal">Reverse one message charge</option></select>
<input name="amount" type="text" inputmode="decimal" placeholder="Amount in {{ s.wallet.currency }}"><input name="usage_id" placeholder="Message id (reversal only)">
<input name="reason" placeholder="Reason" required style="min-width:200px"><input name="evidence" placeholder="Evidence: ticket/invoice/email id" required style="min-width:200px"><button>Submit for approval</button></form></div>
<h2>Manage</h2>
<div class="card"><b>Add funds</b> <span class="muted">(recorded in the ledger and audit; clears any debt first)</span>
<form class="inline" method="post" action="/ui/tenants/{{ t.id }}/add-funds"><input type="hidden" name="csrf" value="{{ csrf }}"><input type="hidden" name="key" value="{{ key }}">
<input name="amount" inputmode="decimal" placeholder="Amount in {{ s.wallet.currency }}" required><input name="reference" placeholder="Note, e.g. bank transfer ref" required style="min-width:240px"><button>Add funds</button></form>
<form class="inline" method="post" action="/ui/tenants/{{ t.id }}/credit-limit"><input type="hidden" name="csrf" value="{{ csrf }}"><input name="amount" inputmode="decimal" placeholder="Credit limit in {{ s.wallet.currency }} (0 = off)" style="min-width:260px" required><button class="ghost">Set credit limit</button></form></div>
<div class="card"><b>Plan and limits</b> <span class="muted">(blank limits keep the plan's value; changing the plan clears old overrides)</span>
<form method="post" action="/ui/tenants/{{ t.id }}/plan"><input type="hidden" name="csrf" value="{{ csrf }}"><div class="grid2">
<div><label>Plan</label><select name="plan">{% for p in plans %}<option value="{{ p.code }}" {{ 'selected' if p.code==t.plan }}>{{ p.name }} ({{ p.code }})</option>{% endfor %}</select></div>
<div><label>Seats</label><input name="seats" inputmode="numeric" placeholder="{{ s.seats.limit }}"></div><div><label>Channels</label><input name="channels" inputmode="numeric" placeholder="{{ s.channels.limit }}"></div>
<div><label>AI replies / month</label><input name="ai_replies" inputmode="numeric" placeholder="{{ s.ai_replies.limit }}"></div></div>
<p class="muted" style="margin:12px 0 6px"><b>Add-ons</b>: the totals to have from now on (type 0 to remove, blank keeps the current value). Extra = paid add-ons; Free = gifts that are not billed. Limits above are the plan plus these.</p><div class="grid2">
<div><label>Extra seats</label><input name="extra_seats" inputmode="numeric" placeholder="{{ t.entitlement.extra_seats }}"></div>
<div><label>Extra channels</label><input name="extra_channels" inputmode="numeric" placeholder="{{ t.entitlement.extra_channels }}"></div>
<div><label>Extra AI-reply packs (+{{ pack }} replies/month each)</label><input name="extra_ai_packs" inputmode="numeric" placeholder="{{ t.entitlement.extra_ai_packs }}"></div>
<div><label>Free seats</label><input name="grant_seats" inputmode="numeric" placeholder="{{ t.entitlement.grant_seats }}"></div>
<div><label>Free channels</label><input name="grant_channels" inputmode="numeric" placeholder="{{ t.entitlement.grant_channels }}"></div>
<div><button>Save plan and add-ons</button></div></div></form></div>
<div class="card"><b>WiseCP link</b> <span class="muted">Currently: {{ t.wisecp_service_id or "not linked" }}. Link the WiseCP service ID here before activating that service in WiseCP, and the module adopts this tenant instead of creating a new one.</span>
<form class="inline" method="post" action="/ui/tenants/{{ t.id }}/wisecp-link"><input type="hidden" name="csrf" value="{{ csrf }}"><input name="wisecp_service_id" value="{{ t.wisecp_service_id or '' }}" placeholder="WiseCP service ID (blank to unlink)" maxlength="64"><button class="ghost">Save link</button></form></div>
<div class="card">{% if t.status=='active' and t.chatwoot_user_id %}<form class="inline" method="post" action="/ui/tenants/{{ t.id }}/sign-in-link"><input type="hidden" name="csrf" value="{{ csrf }}"><button class="ghost">Get a one-time sign-in link</button></form>{% endif %}
{% if t.status in ('pending','active','suspended','provisioning_failed') %}<form class="inline" method="post" action="/ui/tenants/{{ t.id }}/cancel" onsubmit="return confirm('Cancel this tenant? The workspace is locked and the data is kept.')"><input type="hidden" name="csrf" value="{{ csrf }}"><button class="ghost">Cancel subscription (lock, keep data)</button></form>{% endif %}</div>
{% if t.status=='active' and t.chatwoot_user_id %}<div class="card"><b>Owner password</b> <span class="muted">Sets the Chatwoot password of the owner login the hub created. It goes to Chatwoot once and is never stored or logged here. Chatwoot only lets the hub change users that the hub created itself; for an existing user, change it inside Chatwoot.</span>
<form class="inline" method="post" action="/ui/tenants/{{ t.id }}/owner-password" autocomplete="off"><input type="hidden" name="csrf" value="{{ csrf }}"><input name="password" type="password" minlength="8" maxlength="128" placeholder="New password" required autocomplete="new-password"><input name="confirm" type="password" minlength="8" maxlength="128" placeholder="Repeat password" required autocomplete="new-password"><button class="ghost">Set password</button></form></div>{% endif %}
<div class="card">
{% if t.status in ('active','suspended') %}<form class="inline" method="post" action="/ui/tenants/{{ t.id }}/{{ 'unsuspend' if t.status=='suspended' else 'suspend' }}"><input type="hidden" name="csrf" value="{{ csrf }}">
{% if t.status=='active' %}<select name="mode"><option value="pause_outbound">Pause outbound + AI</option><option value="lock">Lock workspace</option></select><button>Suspend</button>{% else %}<button>Unsuspend</button>{% endif %}</form>{% else %}<p class="muted">Status {{ t.status }}: lifecycle actions are handled through the admin API.</p>{% endif %}</div>
{% include "tenant_ops" %}
<div class="card"><b>This month</b><table><tr><th>Category</th><th>Messages</th><th>Provider cost</th><th>FX buffer</th><th>Service fee</th><th>Charged</th></tr>
{% for c,v in s.month_usage.items() %}<tr><td>{{ c }}</td><td>{{ v.messages }}</td><td>{{ fmt(v.provider_cost_micro, s.wallet.currency) }}</td><td>{{ fmt(v.fx_buffer_micro, s.wallet.currency) }}</td><td>{{ fmt(v.service_fee_micro, s.wallet.currency) }}</td><td>{{ fmt(v.charge_micro, s.wallet.currency) }}</td></tr>{% endfor %}</table></div>
<div class="card"><b>Ledger</b> <span class="muted">({{ ltotal }} entries)</span> &middot; <a href="/ui/tenants/{{ t.id }}/ledger.csv">Download CSV</a>
<form class="inline" method="get" action="/ui/tenants/{{ t.id }}"><select name="lper" onchange="this.form.submit()">{% for o in ('10','20','50','100') %}<option value="{{ o }}" {{ 'selected' if o==lper }}>{{ o }} per page</option>{% endfor %}</select>
<span class="muted">page {{ lpage }} of {{ lpages }}</span>{% if lpage > 1 %}<a href="/ui/tenants/{{ t.id }}?lper={{ lper }}&lpage={{ lpage-1 }}">&laquo; Newer</a>{% endif %}{% if lpage < lpages %}<a href="/ui/tenants/{{ t.id }}?lper={{ lper }}&lpage={{ lpage+1 }}">Older &raquo;</a>{% endif %}</form>
<div class="tablewrap"><table><tr><th>When</th><th>Type</th><th>Amount</th><th>Balance</th><th>Reference</th></tr>
{% for e in ledger %}<tr><td>{{ e.created_at.strftime('%Y-%m-%d %H:%M') }}</td><td>{{ e.kind }}</td><td>{{ fmt(e.amount_micro, e.currency) }}</td><td>{{ fmt(e.balance_after_micro, e.currency) }}</td><td>{{ e.reference or '' }}</td></tr>{% endfor %}</table></div></div><h2>WhatsApp usage: manual correction</h2><div class="card"><form method="post" action="/ui/tenants/{{ t.id }}/manual-usage"><input type="hidden" name="csrf" value="{{ csrf }}"><div class="grid2">
<div><label>Messages (+ add, - take back)</label><input name="messages" inputmode="numeric" placeholder="+25 or -10" required></div>
<div><label>Category</label><select name="category"><option>service</option><option>utility</option><option>marketing</option><option>authentication</option></select></div>
<div><label>Country (blank = default)</label><input name="country" maxlength="2" placeholder="NG" style="text-transform:uppercase"></div>
<div><label>Reason</label><input name="reason" required></div><div><button>Apply</button></div></div>
<p class="muted">Prices the messages like automatic billing, then debits (or refunds) the wallet and adds (or removes) the messages and their cost in the totals. Automatic billing keeps adding on top.</p></form></div>
<h2>AI replies: manual correction</h2><div class="card"><form class="inline" method="post" action="/ui/tenants/{{ t.id }}/ai-adjust"><input type="hidden" name="csrf" value="{{ csrf }}">
<input name="delta" inputmode="numeric" placeholder="+50 or -20" required style="width:130px"><input name="reason" placeholder="Reason (kept in the audit)" required style="min-width:260px"><button>Apply</button></form>
<p class="muted">Adds to (or with a minus sign gives back) this month's AI-reply count. New replies keep counting normally on top of it.</p></div>
<h2>Recent notifications</h2><div class="card"><div class="tablewrap"><table><tr><th>When</th><th>Kind</th><th>Channel</th><th>To</th><th>Result</th><th></th></tr>
{% for n in notes %}<tr><td>{{ n.created_at.strftime('%Y-%m-%d %H:%M') }}</td><td>{{ n.kind }}</td><td>{{ n.channel }}</td><td>{{ n.recipient }}</td><td><span class="pill {{ 'active' if n.status=='sent' else 'suspended' }}">{{ n.status }}</span> <span class="muted">{{ n.detail or '' }}</span></td><td><a href="/ui/notifications/{{ n.id }}">View</a></td></tr>
{% else %}<tr><td colspan="6" class="muted">Nothing sent yet.</td></tr>{% endfor %}</table></div><p class="muted"><a href="/ui/notifications?tenant={{ t.id }}">See all for this customer</a></p></div>
<h2>Customer notifications</h2><div class="card"><form method="post" action="/ui/tenants/{{ t.id }}/notify">{% set n = t.notify or {} %}
<input type="hidden" name="csrf" value="{{ csrf }}"><div class="grid2">
<div><label><input type="checkbox" name="report" value="1" {{ 'checked' if n.get('report_enabled') }}> Scheduled reports on</label></div>
<div><label><input type="checkbox" name="low" value="1" {{ 'checked' if n.get('low_balance_enabled') }}> Low-balance alert</label></div>
<div><label>Alert when credit is below (USD, 0 = automatic)</label><input name="low_usd" inputmode="decimal" value="{{ n.get('low_threshold_usd') or 0 }}"></div>
<div><label>Then remind every (hours, 0 = once)</label><input name="low_repeat" inputmode="numeric" value="{{ n.get('low_repeat_hours') if n.get('low_repeat_hours') is not none else 24 }}"></div>
<div><label>WhatsApp report</label><select name="wa_freq">{% for f in ('off','daily','weekly','monthly') %}<option value="{{ f }}" {{ 'selected' if (n.get('whatsapp_freq') or 'weekly')==f }}>{{ f|capitalize }}</option>{% endfor %}</select></div>
<div><label>Email report</label><select name="email_freq">{% for f in ('off','daily','weekly','monthly') %}<option value="{{ f }}" {{ 'selected' if (n.get('email_freq') or 'weekly')==f }}>{{ f|capitalize }}</option>{% endfor %}</select></div>
<div><label>Send at (Lagos time)</label><select name="hour">{% for h in range(24) %}<option value="{{ h }}" {{ 'selected' if (n.get('hour') if n.get('hour') is not none else 8)==h }}>{{ '%02d:00' % h }}</option>{% endfor %}</select></div>
<div><label>Weekly reports go out on</label><select name="weekday">{% for d in ('Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday') %}<option value="{{ loop.index0 }}" {{ 'selected' if (n.get('weekday') or 0)==loop.index0 }}>{{ d }}</option>{% endfor %}</select></div>
<div><label>WhatsApp numbers (digits, comma separated)</label><input name="whatsapp" value="{{ (n.get('whatsapp') or [])|join(', ') }}" placeholder="2348012345678"></div>
<div><label>Emails (comma separated)</label><input name="email" value="{{ (n.get('email') or [])|join(', ') }}"></div>
<div><button>Save notifications</button></div></div>
<p class="muted">Daily covers yesterday, weekly the 7 days before the send day, monthly the previous calendar month. Each channel is sent once per period. Only add numbers and emails that agreed to receive these. Sent from your own WhatsApp number.</p></form></div>
<h2>Send a report now</h2><div class="card"><form method="post" action="/ui/tenants/{{ t.id }}/send-report" onsubmit="return confirm('Send this report now?')"><input type="hidden" name="csrf" value="{{ csrf }}"><div class="grid2">
<div><label>Period</label><select name="period"><option value="yesterday">Yesterday</option><option value="last7">Last 7 days</option><option value="last30">Last 30 days</option><option value="mtd">This month so far</option><option value="custom">Custom dates</option></select></div>
<div><label>From (custom)</label><input type="date" name="date_from"></div><div><label>To (custom, inclusive)</label><input type="date" name="date_to"></div>
<div><label><input type="checkbox" name="ch_whatsapp" value="1" checked> WhatsApp</label><br><label><input type="checkbox" name="ch_email" value="1" checked> Email</label></div>
<div><label>Also send once to WhatsApp (digits)</label><input name="extra_whatsapp" placeholder="optional"></div><div><label>Also send once to email</label><input name="extra_email" placeholder="optional"></div>
<div><button>Send now</button></div></div>
<p class="muted">Goes to the saved recipients above plus any one-off address. It does not change the schedule. The result shows on the Notifications page.</p></form></div>
<h2>Delete tenant</h2><div class="card"><form method="post" action="/ui/tenants/{{ t.id }}/delete" onsubmit="return confirm('Permanently delete this tenant?')">
<input type="hidden" name="csrf" value="{{ csrf }}"><div class="grid2"><div><label>Type the slug <b>{{ t.slug }}</b> to confirm</label><input name="confirm" autocomplete="off" required></div><div><label>Only if it has money history (test tenants): type DELETE-HISTORY</label><input name="purge" autocomplete="off"></div><div><button style="background:#c0392b;border-color:#c0392b">Delete permanently</button></div></div>
<p class="muted">Removes this tenant, its wallet, channels and settings. Refused if it has money history (kept for accounting) unless you type DELETE-HISTORY, which erases that history too. The Chatwoot account is not deleted. The audit trail is kept.</p></form></div>
{% endblock %}"""

T_RATES = """{% extends "base" %}{% block body %}<h2>Provider rate cards (what Meta charges per message)</h2>
<div class="card"><form class="inline" method="post" action="/ui/rates"><input type="hidden" name="csrf" value="{{ csrf }}">
<select name="category"><option>marketing</option><option>utility</option><option>authentication</option><option>service</option></select>
<input name="market" value="*" size="3" title="ISO country or *"><input name="currency" value="USD" size="4">
<input name="rate" type="text" inputmode="decimal" placeholder="Per message, e.g. 0.0067" required>
<input name="effective_from" type="date" required><input name="source" placeholder="Source (Meta rate card URL or file)" required style="min-width:240px"><button>Add new version</button></form>
<p class="muted">A new version closes the previous one on its start date. History is never edited and backdating is refused. Copy figures from Meta's current rate card, never from memory.</p></div>
<div class="card"><form class="inline" method="get" action="/ui/rates"><input name="q" value="{{ q }}" placeholder="Filter: market or category, e.g. NG or utility" style="min-width:260px">
<select name="per">{% for o in ('10','20','50','all') %}<option value="{{ o }}" {{ 'selected' if o==per }}>{{ 'All' if o=='all' else o ~ ' per page' }}</option>{% endfor %}</select><button class="ghost">Apply</button>
<span class="muted">{{ total }} rate version(s){% if pages > 1 %} &middot; page {{ page }} of {{ pages }}{% endif %}</span>
{% if page > 1 %}<a href="/ui/rates?q={{ q|urlencode }}&per={{ per }}&page={{ page-1 }}">&laquo; Prev</a>{% endif %}{% if page < pages %}<a href="/ui/rates?q={{ q|urlencode }}&per={{ per }}&page={{ page+1 }}">Next &raquo;</a>{% endif %}</form></div>
<table><tr><th>Category</th><th>Market</th><th>Currency</th><th>Rate</th><th>From</th><th>To</th><th>Ver</th><th>Source</th></tr>
{% for r in rates %}<tr><td>{{ r.category }}</td><td>{{ r.market }}</td><td>{{ r.currency }}</td><td>{{ r.rate_micro|rate }}</td><td>{{ r.effective_from }}</td><td>{{ r.effective_to or 'open' }}</td><td>{{ r.version }}</td><td class="muted">{{ r.source }}</td></tr>{% endfor %}</table>
<h2>Exchange rates (1 base = rate quote)</h2><div class="card"><form class="inline" method="post" action="/ui/fx"><input type="hidden" name="csrf" value="{{ csrf }}">
<input name="base" value="USD" size="4"><input name="quote" size="4" placeholder="NGN" required><input name="rate" type="text" inputmode="decimal" placeholder="Rate" required><button>Add manual rate</button></form>
<p class="muted">Normally rates come from WiseCP (fx-sync). A move over the quarantine threshold is held below until you approve it.</p></div>
<table><tr><th>When</th><th>Pair</th><th>Rate</th><th>Source</th><th>Status</th><th></th></tr>{% for f in fx %}<tr><td>{{ f.effective_from.strftime('%Y-%m-%d %H:%M') }}</td><td>{{ f.base_currency }}/{{ f.quote_currency }}</td><td>{{ f.rate }}</td><td class="muted">{{ f.source }}</td><td>{{ f.status }}</td>
<td>{% if f.status=='quarantined' and f.id not in approved %}<form method="post" action="/ui/fx/{{ f.id }}/approve" style="margin:0"><input type="hidden" name="csrf" value="{{ csrf }}"><button>Approve</button></form>{% endif %}</td></tr>{% endfor %}</table>{% endblock %}"""

T_ADJ = """{% extends "base" %}{% block body %}<h2>Money adjustments</h2>
<p class="muted">Every manual change to a wallet or a debt needs a reason, evidence, and a second person's approval. Posted entries are never edited.</p>
<table><tr><th>Requested</th><th>Tenant</th><th>What</th><th>Amount</th><th>Reason / evidence</th><th>By</th><th>Status</th><th></th></tr>
{% for r in rows %}<tr><td>{{ r.requested_at.strftime('%Y-%m-%d %H:%M') }}</td><td><a href="/ui/tenants/{{ r.tenant_id }}">{{ names[r.tenant_id] }}</a></td><td>{{ kinds[r.kind] }}</td><td>{{ fmt(r.amount_micro, r.currency) }}</td>
<td>{{ r.reason }}<div class="muted">{{ r.evidence_ref }}</div></td><td>{{ r.requested_by }}</td>
<td>{{ r.status }}{% if r.decided_by %}<div class="muted">{{ r.decided_by }}{% if r.self_approved %} (self-approved, within the small-amount limit){% endif %}</div>{% endif %}</td>
<td>{% if r.status == 'pending' %}<form method="post" action="/ui/adjustments/{{ r.id }}/approve" style="display:inline"><input type="hidden" name="csrf" value="{{ csrf }}"><button>Approve</button></form>
<form method="post" action="/ui/adjustments/{{ r.id }}/reject" style="display:inline"><input type="hidden" name="csrf" value="{{ csrf }}"><input name="note" placeholder="Why rejected"><button>Reject</button></form>{% endif %}</td></tr>{% endfor %}</table>{% endblock %}"""

T_AUDIT = """{% extends "base" %}{% block body %}<h2>Audit log</h2>
<div class="card"><form class="inline" method="get" action="/ui/audit"><input name="q" value="{{ q }}" placeholder="Filter by action, e.g. topup or adjustment" style="min-width:260px">
<select name="per">{% for o in ('50','100','200') %}<option value="{{ o }}" {{ 'selected' if o==per }}>{{ o }} per page</option>{% endfor %}</select><button class="ghost">Apply</button>
<span class="muted">{{ total }} entries{% if pages > 1 %} &middot; page {{ page }} of {{ pages }}{% endif %}</span>
{% if page > 1 %}<a href="/ui/audit?q={{ q|urlencode }}&per={{ per }}&page={{ page-1 }}">&laquo; Newer</a>{% endif %}{% if page < pages %}<a href="/ui/audit?q={{ q|urlencode }}&per={{ per }}&page={{ page+1 }}">Older &raquo;</a>{% endif %}</form></div>
<div class="tablewrap"><table><tr><th>When</th><th>Actor</th><th>Action</th><th>Tenant</th><th>Detail</th></tr>
{% for a in rows %}<tr><td>{{ a.created_at.strftime('%Y-%m-%d %H:%M') }}</td><td>{{ a.actor }}</td><td>{{ a.action }}</td><td>{{ a.tenant_id or '' }}</td><td class="muted">{{ a.detail }}</td></tr>{% endfor %}</table></div>{% endblock %}"""

T_USAGE = """{% extends "base" %}{% block body %}<h2>{{ t.name }}: messaging wallet</h2>
<div class="row"><div class="card"><div class="muted">Balance</div><div class="big {{ s.wallet.alert or '' }}">{{ fmt(s.wallet.balance_micro, s.wallet.currency) }}</div>
{% if topup %}<p><a href="{{ topup }}"><button>Top up</button></a></p>{% endif %}</div>
<div class="card"><div class="muted">AI replies this month</div><div class="big">{{ s.ai_replies.used }} / {{ s.ai_replies.limit }}</div></div></div>
{% if s.status!='active' %}<div class="card">Your workspace is suspended. Pay the open invoice to restore it.</div>{% endif %}
<div class="card"><b>This month</b><table><tr><th>Category</th><th>Messages</th><th>Provider cost</th><th>FX buffer</th><th>Service fee</th><th>Total</th></tr>
{% for c,v in s.month_usage.items() %}<tr><td>{{ c }}</td><td>{{ v.messages }}</td><td>{{ fmt(v.provider_cost_micro, s.wallet.currency) }}</td><td>{{ fmt(v.fx_buffer_micro, s.wallet.currency) }}</td><td>{{ fmt(v.service_fee_micro, s.wallet.currency) }}</td><td>{{ fmt(v.charge_micro, s.wallet.currency) }}</td></tr>{% endfor %}</table></div>
<div class="card"><b>Recent activity</b><table><tr><th>When</th><th>Type</th><th>Amount</th><th>Balance</th></tr>
{% for e in ledger %}<tr><td>{{ e.created_at.strftime('%Y-%m-%d %H:%M') }}</td><td>{{ e.kind }}</td><td>{{ fmt(e.amount_micro, e.currency) }}</td><td>{{ fmt(e.balance_after_micro, e.currency) }}</td></tr>{% endfor %}</table></div>{% endblock %}"""

def _rate_txt(micro) -> str:
    t = f"{Decimal(int(micro or 0)) / Decimal(1_000_000):f}".rstrip("0").rstrip(".")
    return t or "0"


env = Environment(loader=DictLoader({"base": BASE, "list": T_LIST, "tenant": T_TENANT, "rates": T_RATES, "plans": T_PLANS, "overview": T_OVERVIEW, "templates": T_TEMPLATES, "preview": T_PREVIEW, "note": T_NOTE, "notifications": T_NOTES, "tenant_broken": T_BROKEN, "tenant_new": T_NEW, "signin_link": T_LINK,
                                     "audit": T_AUDIT, "usage": T_USAGE, "adj": T_ADJ}),
                  autoescape=select_autoescape(default=True, default_for_string=True))
env.filters["rate"] = _rate_txt


def _page_params(per: str, page: int, total: int, allowed=("10", "20", "50", "100", "all"), default="20") -> tuple[str, int, int, int]:
    per = per if per in allowed else default
    size = max(total, 1) if per == "all" else int(per)
    pages = max(1, -(-total // size)) if total else 1
    page = min(max(1, page), pages)
    return per, size, pages, page


env.globals["fmt"] = money.format_micro
env.globals["logo"] = branding.logo_svg(32)


def render(name: str, user=None, **ctx) -> HTMLResponse:
    me = dict(me=str(user), me_csrf=user.csrf) if user is not None else {}
    return HTMLResponse(env.get_template(name).render(title="Citichoice Desk Hub", **me, **ctx))


staff = staff_auth.staff_session          # every /ui route: valid session AND the administrator role


def csrf_token(user) -> str:
    return user.csrf


def check_csrf(user, token: str) -> None:
    staff_auth.check_csrf(user, token)


def customer_api_only():
    if not get_settings().customer_api_enabled:
        raise HTTPException(404)


@router.get("/ui", response_class=HTMLResponse)
def ui_home(q: str = "", status: str = "", per: str = "20", page: int = 1, user: str = Depends(staff), db: Session = Depends(get_db)):
    base = select(Tenant)
    qq = q.strip()
    if qq:
        like = f"%{qq.lower()}%"
        base = base.where(or_(func.lower(Tenant.name).like(like), func.lower(Tenant.slug).like(like), func.lower(Tenant.owner_email).like(like)))
    if status:
        base = base.where(Tenant.status == status)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    per, size, pages, page = _page_params(per, page, total)
    rows = [ts.summary(db, t) for t in db.scalars(base.order_by(Tenant.name).offset((page - 1) * size).limit(size))]
    return render("list", user, staff=True, rows=rows, q=qq, status=status, per=per, page=page, pages=pages, total=total)


def _active_plans(db):
    from ..models import Plan
    return db.scalars(select(Plan).where(Plan.active.is_(True)).order_by(Plan.code)).all()


@router.get("/ui/tenants/new", response_class=HTMLResponse)
def ui_tenant_new(user: str = Depends(staff), db: Session = Depends(get_db)):
    from ..models import Currency, Plan
    plans = db.scalars(select(Plan).where(Plan.active.is_(True)).order_by(Plan.code)).all()
    currencies = db.scalars(select(Currency).where(Currency.billing_enabled.is_(True)).order_by(Currency.code)).all()
    return render("tenant_new", user, staff=True, plans=plans, currencies=currencies, csrf=csrf_token(user))


@router.post("/ui/tenants")
def ui_tenant_create(name: str = Form(...), owner_email: str = Form(...), owner_name: str = Form(""), plan: str = Form(...),
                     billing_currency: str = Form(...), wisecp_service_id: str = Form(""), chatwoot_account_id: str = Form(""),
                     create_owner_user: str = Form(""), csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    from pydantic import ValidationError
    from ..schemas import TenantCreate
    check_csrf(user, csrf)
    try:
        body = TenantCreate(wisecp_service_id=wisecp_service_id.strip() or None, billing_currency=billing_currency.strip().upper(),
                            name=name.strip(), owner_email=owner_email.strip(), owner_name=owner_name.strip() or None, plan=plan.strip(),
                            create_owner_user=bool(create_owner_user),
                            chatwoot_account_id=_int_or_none(chatwoot_account_id, "Chatwoot account id"))
        if not body.name:
            raise HTTPException(422, "name is required")
        t, created = ts.create_tenant(db, str(user), body)
    except ValidationError as e:
        raise HTTPException(422, "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()))
    except ts.TenantCreateError as e:
        db.rollback()
        raise HTTPException(e.status, str(e))
    except HTTPException:
        raise
    except Exception as e:                       # unknown plan etc.
        db.rollback()
        raise HTTPException(422, f"{type(e).__name__}: {str(e)[:300]}")
    db.commit()
    return RedirectResponse(f"/ui/tenants/{t.id}", status_code=303)


@router.get("/ui/tenants/{tid}", response_class=HTMLResponse)
def ui_tenant(tid: str, lpage: int = 1, lper: str = "20", user: str = Depends(staff), db: Session = Depends(get_db)):
    import logging
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    try:
        ltotal = db.scalar(select(func.count()).select_from(LedgerEntry).where(LedgerEntry.tenant_id == tid)) or 0
        lper, size, lpages, lpage = _page_params(lper, lpage, ltotal, allowed=("10", "20", "50", "100"))
        led = db.scalars(select(LedgerEntry).where(LedgerEntry.tenant_id == tid).order_by(LedgerEntry.created_at.desc()).offset((lpage - 1) * size).limit(size)).all()
        notes = db.scalars(select(NotificationLog).where(NotificationLog.tenant_id == tid).order_by(NotificationLog.created_at.desc()).limit(8)).all()
        return render("tenant", user, staff=True, t=t, s=ts.summary(db, t), ledger=led, ltotal=ltotal, lper=lper, lpage=lpage, lpages=lpages, notes=notes,
                      csrf=csrf_token(user), key=uuid.uuid4().hex, plans=_active_plans(db), pack=get_settings().ai_pack_size, **ui_ops.tenant_ctx(db, t))
    except Exception as e:                                      # a damaged tenant must never lock you out of removing it
        logging.getLogger("deskhub.ui").exception("tenant page failed for %s", tid)
        db.rollback()
        return render("tenant_broken", user, staff=True, t=t, err=f"{type(e).__name__}: {str(e)[:300]}", csrf=csrf_token(user))


@router.get("/ui/tenants/{tid}/ledger.csv")
def ui_ledger_csv(tid: str, user: str = Depends(staff), db: Session = Depends(get_db)):
    import csv
    import io
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["when_utc", "type", "currency", "amount", "balance_after", "reference"])
    for e in db.scalars(select(LedgerEntry).where(LedgerEntry.tenant_id == tid).order_by(LedgerEntry.created_at)):
        exp = money.exponent_of(e.currency)
        w.writerow([e.created_at.strftime("%Y-%m-%d %H:%M:%S"), e.kind, e.currency, f"{Decimal(e.amount_micro) / Decimal(1_000_000):.{exp}f}",
                    f"{Decimal(e.balance_after_micro) / Decimal(1_000_000):.{exp}f}", e.reference or ""])
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{t.slug}-ledger.csv"'})


@router.post("/ui/tenants/{tid}/notify")
def ui_tenant_notify(tid: str, report: str = Form(""), low: str = Form(""), whatsapp: str = Form(""), email: str = Form(""), wa_freq: str = Form("weekly"),
                     email_freq: str = Form("weekly"), hour: str = Form("8"), weekday: str = Form("0"), low_usd: str = Form("0"), low_repeat: str = Form("24"), csrf: str = Form(...),
                     user: str = Depends(staff), db: Session = Depends(get_db)):
    from ..services import notify as nf
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    try:
        nf.set_conf(t, report=report == "1", low=low == "1", whatsapp=[x for x in whatsapp.split(",") if x.strip()], email=[x for x in email.split(",") if x.strip()],
                    whatsapp_freq=wa_freq, email_freq=email_freq, hour=int(hour), weekday=weekday,
                    low_threshold_usd=float(low_usd or 0), low_repeat_hours=int(low_repeat or 0))
    except ValueError as e:
        raise HTTPException(422, str(e))
    n = t.notify
    ts.audit(db, user, "tenant.notify_set", t.id, {"report": n["report_enabled"], "low": n["low_balance_enabled"], "whatsapp": len(n["whatsapp"]), "email": len(n["email"]),
                                                   "whatsapp_freq": n["whatsapp_freq"], "email_freq": n["email_freq"], "hour": n["hour"], "weekday": n["weekday"],
                                                   "low_threshold_usd": n["low_threshold_usd"], "low_repeat_hours": n["low_repeat_hours"]})
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


@router.post("/ui/tenants/{tid}/send-report")
def ui_send_report(tid: str, period: str = Form("yesterday"), date_from: str = Form(""), date_to: str = Form(""), ch_whatsapp: str = Form(""), ch_email: str = Form(""),
                   extra_whatsapp: str = Form(""), extra_email: str = Form(""), csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    from ..services import notify as nf
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    chans = tuple(c for c, on in (("whatsapp", ch_whatsapp), ("email", ch_email)) if on)
    try:
        nf.send_report_now(db, t, user, period, chans, date_from, date_to, extra_whatsapp, extra_email)
    except ValueError as e:
        db.rollback()
        raise HTTPException(422, str(e))
    db.commit()
    return RedirectResponse(f"/ui/notifications?tenant={tid}", status_code=303)

@router.post("/ui/tenants/{tid}/delete")
def ui_tenant_delete(tid: str, confirm: str = Form(""), purge: str = Form(""), csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    import logging
    try:
        ts.delete_tenant(db, t, user, confirm.strip(), purge_history=purge.strip() == "DELETE-HISTORY")
    except ValueError as e:
        db.rollback()
        raise HTTPException(409, str(e))
    except Exception as e:                                       # show the real reason instead of a bare "Internal Server Error"
        logging.getLogger("deskhub.ui").exception("tenant delete failed for %s", tid)
        db.rollback()
        raise HTTPException(409, f"delete failed: {type(e).__name__}: {str(e)[:400]}")
    db.commit()
    return RedirectResponse("/ui", status_code=303)


@router.post("/ui/tenants/{tid}/ai-adjust")
def ui_ai_adjust(tid: str, delta: str = Form(...), reason: str = Form(...), csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    from ..services import ai_allowance
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    try:
        d = int(delta.strip().replace("+", ""))
    except ValueError:
        raise HTTPException(422, "delta must be a whole number such as 50 or -20")
    if d == 0 or abs(d) > 1_000_000:
        raise HTTPException(422, "delta must be between -1,000,000 and 1,000,000 and not zero")
    try:
        c, created, used = ai_allowance.adjust(db, t.id, d, f"ui:{uid()}", reason.strip()[:200])
    except ValueError as e:
        raise HTTPException(409, str(e))
    ts.audit(db, user, "ai.adjust", t.id, {"delta": d, "reason": reason.strip()[:200], "period": c.period, "used": used})
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


@router.get("/ui/overview", response_class=HTMLResponse)
def ui_overview(user: str = Depends(staff), db: Session = Depends(get_db)):
    import datetime as dt_
    from sqlalchemy import func
    from .. import money
    from ..models import AdjustmentRequest, ProvisioningJob, UsageRecord, Wallet
    from ..services import tenants as ts_
    from ..services.periods import period_start_utc
    counts = dict(db.execute(select(Tenant.status, func.count()).group_by(Tenant.status)).all())
    start = period_start_utc(now())
    msgs = int(db.scalar(select(func.coalesce(func.sum(UsageRecord.quantity), 0)).where(UsageRecord.created_at >= start)) or 0)
    spent = dict(db.execute(select(UsageRecord.customer_currency, func.coalesce(func.sum(UsageRecord.charge_micro), 0)).where(UsageRecord.created_at >= start)
                            .group_by(UsageRecord.customer_currency)).all())
    wallets = []
    for cur, n, bal, owed in db.execute(select(Wallet.currency, func.count(), func.coalesce(func.sum(Wallet.balance_micro), 0), func.coalesce(func.sum(Wallet.receivable_micro), 0))
                                         .group_by(Wallet.currency)).all():
        wallets.append({"cur": cur, "n": n, "balance": money.format_micro(int(bal), cur), "owed": money.format_micro(int(owed), cur),
                        "spent": money.format_micro(int(spent.get(cur, 0)), cur)})
    attention = []
    for t in db.scalars(select(Tenant).where(Tenant.status.not_in(("terminated", "cancelled")))).all():
        try:
            w = ts_.customer_view(db, t)["wallet"]
        except Exception:
            continue
        if t.status != "active" or (w["alert"] or "ok") != "ok":
            attention.append({"id": t.id, "name": t.name, "status": t.status, "balance": w["balance"], "alert": w["alert"] or "ok"})
    fx_row = db.scalar(select(AuditLog).where(AuditLog.action == "fx.sync").order_by(AuditLog.created_at.desc()).limit(1))
    mb_row = db.scalar(select(AuditLog).where(AuditLog.action == "meta.billing_sync").order_by(AuditLog.created_at.desc()).limit(1))
    fmt = lambda r: r.created_at.strftime("%Y-%m-%d %H:%M UTC") if r else "never"
    return render("overview", user, staff=True, counts=counts, msgs=msgs, wallets=wallets, attention=attention, fx_at=fmt(fx_row), meta_at=fmt(mb_row),
                  pending_adj=db.scalar(select(func.count()).select_from(AdjustmentRequest).where(AdjustmentRequest.status == "pending")) or 0,
                  bad_jobs=db.scalar(select(func.count()).select_from(ProvisioningJob).where(ProvisioningJob.status.in_(("blocked", "dead")))) or 0)


@router.post("/ui/tenants/{tid}/manual-usage")
def ui_manual_usage(tid: str, messages: str = Form(...), category: str = Form(...), country: str = Form(""), reason: str = Form(...), csrf: str = Form(...),
                    user: str = Depends(staff), db: Session = Depends(get_db)):
    from ..services import manual_usage
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    try:
        n = int(messages.strip().replace("+", ""))
        manual_usage.record(db, t, user, n, category, country, reason)
    except ValueError as e:
        raise HTTPException(422, str(e))
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


@router.get("/ui/notifications", response_class=HTMLResponse)
def ui_notifications(tenant: str = "", kind: str = "", channel: str = "", status: str = "", per: str = "20", page: int = 1,
                     user: str = Depends(staff), db: Session = Depends(get_db)):
    from urllib.parse import urlencode
    q = select(NotificationLog)
    for col, val in ((NotificationLog.tenant_id, tenant), (NotificationLog.kind, kind), (NotificationLog.channel, channel), (NotificationLog.status, status)):
        if val:
            q = q.where(col == val)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    per, size, pages, page = _page_params(per, page, total, allowed=("20", "50", "100"))
    rows = db.scalars(q.order_by(NotificationLog.created_at.desc()).offset((page - 1) * size).limit(size)).all()
    names = [(t.id, t.name) for t in db.scalars(select(Tenant).order_by(Tenant.name))]
    base = "/ui/notifications?" + urlencode({"tenant": tenant, "kind": kind, "channel": channel, "status": status, "per": per})
    return render("notifications", user, staff=True, rows=rows, names=names, lookup=dict(names), tenant=tenant, kind=kind, channel=channel, status=status,
                  per=per, page=page, pages=pages, total=total, base=base)


def _tpl_from_form(email_subject, email_html, email_text, wa_template, wa_language, wa_params, wa_wording) -> dict:
    from ..services import notify as nf
    params = [x.strip() for x in wa_params.replace("\r", "").split("\n") if x.strip()]
    if not email_subject.strip() or not email_html.strip() or not email_text.strip():
        raise HTTPException(422, "subject, HTML and plain text are all required")
    if not 1 <= len(params) <= 10:
        raise HTTPException(422, "WhatsApp variables: give between 1 and 10 lines")
    nums = {int(m) for m in re.findall(r"\{\{\s*(\d+)\s*\}\}", wa_wording)}
    if nums != set(range(1, len(params) + 1)):
        raise HTTPException(422, f"the wording uses variables {sorted(nums)} but you gave {len(params)} lines: they must match exactly, as in Meta's template")
    if not re.fullmatch(r"[a-z0-9_]{1,200}", wa_template.strip()) or not re.fullmatch(r"[a-zA-Z_]{2,10}", wa_language.strip()):
        raise HTTPException(422, "template name: lowercase letters, digits and _ only; language like en or en_US")
    bad = nf.unknown_placeholders(email_subject, email_html, email_text, *params)
    if bad:
        raise HTTPException(422, "unknown placeholder(s): " + ", ".join("{{" + b + "}}" for b in sorted(bad)))
    return {"email_subject": email_subject.strip(), "email_html": email_html, "email_text": email_text, "wa_template": wa_template.strip(),
            "wa_language": wa_language.strip(), "wa_params": params, "wa_wording": wa_wording.strip()}


@router.get("/ui/templates", response_class=HTMLResponse)
def ui_templates(user: str = Depends(staff), db: Session = Depends(get_db)):
    from ..services import notify as nf
    return render("templates", user, staff=True, ph=nf.PLACEHOLDERS, tpls={k: nf.get_template(db, k) for k in ("report", "low_balance")}, csrf=csrf_token(user))


@router.post("/ui/templates/{key}")
def ui_template_save(key: str, email_subject: str = Form(...), email_html: str = Form(...), email_text: str = Form(...), wa_template: str = Form(...),
                     wa_language: str = Form("en"), wa_params: str = Form(...), wa_wording: str = Form(...), csrf: str = Form(...),
                     user: str = Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    if key not in ("report", "low_balance"):
        raise HTTPException(404)
    d = _tpl_from_form(email_subject, email_html, email_text, wa_template, wa_language, wa_params, wa_wording)
    row = db.get(NotifyTemplate, key) or NotifyTemplate(key=key)
    row.email_subject, row.email_html, row.email_text, row.wa_template, row.wa_language, row.wa_params, row.wa_wording = (
        d["email_subject"], d["email_html"], d["email_text"], d["wa_template"], d["wa_language"], d["wa_params"], d["wa_wording"])
    row.updated_by = user
    db.add(row)
    ts.audit(db, user, "notify.template_save", None, {"template": key, "wa_template": d["wa_template"]})
    db.commit()
    return RedirectResponse("/ui/templates", status_code=303)


@router.post("/ui/templates/{key}/reset")
def ui_template_reset(key: str, csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    row = db.get(NotifyTemplate, key)
    if row:
        db.delete(row)
        ts.audit(db, user, "notify.template_reset", None, {"template": key})
        db.commit()
    return RedirectResponse("/ui/templates", status_code=303)


@router.post("/ui/templates/{key}/preview", response_class=HTMLResponse)
def ui_template_preview(key: str, email_subject: str = Form(...), email_html: str = Form(...), email_text: str = Form(...), wa_template: str = Form(...),
                        wa_language: str = Form("en"), wa_params: str = Form(...), wa_wording: str = Form(...), csrf: str = Form(...),
                        user: str = Depends(staff), db: Session = Depends(get_db)):
    from ..services import notify as nf
    check_csrf(user, csrf)
    d = _tpl_from_form(email_subject, email_html, email_text, wa_template, wa_language, wa_params, wa_wording)
    ctx = nf.sample_report_ctx() if key == "report" else nf.sample_low_ctx()
    return render("preview", user, staff=True, title="report" if key == "report" else "low-balance alert", r=nf.render_all(d, ctx), wa_template=d["wa_template"], wa_language=d["wa_language"])


@router.post("/ui/templates/{key}/test")
def ui_template_test(key: str, email: str = Form(""), whatsapp: str = Form(""), csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    from ..services import notify as nf
    check_csrf(user, csrf)
    if key not in ("report", "low_balance"):
        raise HTTPException(404)
    try:
        nf.send_test(db, key, user, email, whatsapp)
    except ValueError as e:
        db.rollback()
        raise HTTPException(422, str(e))
    db.commit()
    return RedirectResponse("/ui/notifications?kind=test", status_code=303)


@router.get("/ui/notifications/{nid}", response_class=HTMLResponse)
def ui_notification(nid: str, user: str = Depends(staff), db: Session = Depends(get_db)):
    n = db.get(NotificationLog, nid) or (_ for _ in ()).throw(HTTPException(404))
    t = db.get(Tenant, n.tenant_id)
    return render("note", user, staff=True, n=n, who=(t.name if t else ("(test)" if n.tenant_id == "test" else n.tenant_id)))


KIND_LABELS = {"wallet_credit": "Credit funds", "wallet_debit": "Take funds back", "receivable_writeoff": "Write off debt",
               "manual_charge": "Add a missed charge", "usage_reversal": "Reverse one message charge"}


@router.get("/ui/adjustments", response_class=HTMLResponse)
def ui_adjustments(user: str = Depends(staff), db: Session = Depends(get_db)):
    rows = db.scalars(select(AdjustmentRequest).order_by((AdjustmentRequest.status == "pending").desc(), AdjustmentRequest.requested_at.desc()).limit(200)).all()
    names = {t.id: t.name for t in db.scalars(select(Tenant).where(Tenant.id.in_({r.tenant_id for r in rows})))} if rows else {}
    return render("adj", user, staff=True, rows=rows, names=names, kinds=KIND_LABELS, csrf=csrf_token(user))


def _adj_error(e: adj_svc.AdjustmentError):
    return HTTPException(409 if e.code in ("not_pending", "needs_second_approver", "insufficient_funds", "exceeds_debt", "already_reversed",
                                           "currency_mismatch") else 422, {"code": e.code, "message": str(e)})


@router.post("/ui/tenants/{tid}/adjustments")
def ui_propose_adjustment(tid: str, kind: str = Form(...), amount: str = Form(""), usage_id: str = Form(""), reason: str = Form(""),
                          evidence: str = Form(""), csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    try:
        adj_svc.propose(db, t, kind=kind, amount=amount.strip() or None, usage_external_id=usage_id.strip() or None,
                        reason=reason, evidence_ref=evidence, actor=str(user))
    except adj_svc.AdjustmentError as e:
        raise _adj_error(e)
    db.commit()
    return RedirectResponse("/ui/adjustments", status_code=303)


def _may_self_approve(user) -> bool:
    """The break-glass / local-login administrator may approve their own requests while Zitadel is not live."""
    return bool(get_settings().break_glass_self_approval and str(getattr(user, "sub", "")).startswith("break-glass:"))


@router.post("/ui/adjustments/{rid}/approve")
def ui_approve_adjustment(rid: str, csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    try:
        adj_svc.decide(db, rid, str(user), True, allow_self=_may_self_approve(user))
    except adj_svc.AdjustmentError as e:
        db.rollback()
        raise _adj_error(e)
    db.commit()
    return RedirectResponse("/ui/adjustments", status_code=303)


@router.post("/ui/adjustments/{rid}/reject")
def ui_reject_adjustment(rid: str, note: str = Form(""), csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    try:
        adj_svc.decide(db, rid, str(user), False, note)
    except adj_svc.AdjustmentError as e:
        db.rollback()
        raise _adj_error(e)
    db.commit()
    return RedirectResponse("/ui/adjustments", status_code=303)


@router.post("/ui/tenants/{tid}/add-funds")
def ui_add_funds(tid: str, amount: str = Form(...), reference: str = Form(...), key: str = Form(...), csrf: str = Form(...),
                 user: str = Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    if t.status in ("cancelled", "terminated"):
        raise HTTPException(409, "tenant is closed")
    try:
        micro = money.input_to_micro(amount.strip(), t.billing_currency)
        if micro <= 0:
            raise ValueError("amount must be positive")
        p = wl.credit(db, t.id, micro, f"ui-credit:{t.id}:{key[:60]}", reference=f"manual: {reference.strip()[:200]}", currency=t.billing_currency)
    except (money.MoneyError, ValueError, TypeError) as e:
        raise HTTPException(422, str(e))
    if p.created:
        ts.audit(db, str(user), "wallet.manual_credit", t.id, {"amount_micro": micro, "currency": t.billing_currency,
                                                              "reference": reference.strip()[:200], "debt_cleared_micro": p.settled_micro})
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


@router.post("/ui/tenants/{tid}/credit-limit")
def ui_credit_limit(tid: str, amount: str = Form(...), csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    try:
        micro = money.input_to_micro(amount.strip() or "0", t.billing_currency) if amount.strip() not in ("", "0") else 0
    except (money.MoneyError, TypeError) as e:
        raise HTTPException(422, str(e))
    if micro < 0:
        raise HTTPException(422, "credit limit cannot be negative")
    w = wl.lock_wallet(db, t.id)
    before, w.credit_limit_micro = w.credit_limit_micro, micro
    ts.audit(db, str(user), "wallet.credit_limit", t.id, {"before_micro": before, "after_micro": micro, "currency": w.currency})
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


@router.post("/ui/tenants/{tid}/plan")
def ui_tenant_plan(tid: str, plan: str = Form(...), seats: str = Form(""), channels: str = Form(""), ai_replies: str = Form(""),
                   extra_seats: str = Form(""), extra_channels: str = Form(""), extra_ai_packs: str = Form(""),
                   grant_seats: str = Form(""), grant_channels: str = Form(""), csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    from ..services import entitlements as ent
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    if t.status in ("cancelled", "terminated"):
        raise HTTPException(409, "tenant is closed")
    change = {"plan": plan.strip(), "seats": _int_or_none(seats, "seats"), "channels": _int_or_none(channels, "channels"),
              "ai_replies": _int_or_none(ai_replies, "AI replies"),
              "extra_seats": _int_or_none(extra_seats, "extra seats"), "extra_channels": _int_or_none(extra_channels, "extra channels"),
              "extra_ai_packs": _int_or_none(extra_ai_packs, "extra AI packs"), "grant_seats": _int_or_none(grant_seats, "free seats"),
              "grant_channels": _int_or_none(grant_channels, "free channels")}
    try:
        before, after = ent.apply_change(db, t, change)
    except Exception as e:
        db.rollback()
        raise HTTPException(422, f"{type(e).__name__}: {str(e)[:300]}")
    ts.audit(db, str(user), "tenant.entitlement_change", t.id, {"before": before, "after": after})
    jobs.enqueue(db, t.id, "sync_limits", f"sync-limits:{t.id}:{uid()}")
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


@router.post("/ui/tenants/{tid}/wisecp-link")
def ui_wisecp_link(tid: str, wisecp_service_id: str = Form(""), csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    new = wisecp_service_id.strip() or None
    if new:
        other = db.scalar(select(Tenant).where(Tenant.wisecp_service_id == new, Tenant.id != t.id))
        if other:
            raise HTTPException(409, f"WiseCP service {new} is already linked to {other.name}")
    before, t.wisecp_service_id = t.wisecp_service_id, new
    ts.audit(db, str(user), "tenant.wisecp_link", t.id, {"before": before, "after": new})
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


@router.post("/ui/tenants/{tid}/cancel")
def ui_tenant_cancel(tid: str, csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    try:
        needs_lock = lc.cancel(t)
    except lc.InvalidTransition as e:
        raise HTTPException(409, str(e))
    ts.audit(db, str(user), "tenant.cancel", t.id, {"status": t.status})
    if needs_lock:
        jobs.enqueue(db, tid, "sync_chatwoot_status", f"cw-status:{tid}:{uid()}")
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


@router.post("/ui/tenants/{tid}/sign-in-link", response_class=HTMLResponse)
def ui_sign_in_link(tid: str, csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    from ..services.chatwoot import ChatwootClient, ProvisioningError
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    if t.status != "active" or not t.chatwoot_user_id:
        raise HTTPException(409, "tenant must be active with an owner user")
    st = get_settings()
    try:
        link = ChatwootClient(st.chatwoot_url, st.chatwoot_platform_token).login_link(t.chatwoot_user_id)
    except ProvisioningError as e:
        raise HTTPException(502, str(e))
    ts.audit(db, str(user), "tenant.invite_link", t.id)
    db.commit()
    return render("signin_link", user, staff=True, t=t, link=link)


@router.post("/ui/tenants/{tid}/owner-password")
def ui_owner_password(tid: str, password: str = Form(...), confirm: str = Form(...), csrf: str = Form(...), user: str = Depends(staff),
                      db: Session = Depends(get_db), cw=Depends(get_chatwoot)):
    """Sets the owner's Chatwoot password. The password is passed straight to Chatwoot: it is never saved, audited or logged here."""
    from ..services.chatwoot import ProvisioningError
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    if t.status != "active" or not t.chatwoot_user_id:
        raise HTTPException(409, "tenant must be active with an owner user")
    if password != confirm:
        raise HTTPException(422, "the two passwords do not match")
    if not 8 <= len(password) <= 128:
        raise HTTPException(422, "the password must be 8 to 128 characters")
    try:
        cw.set_user_password(t.chatwoot_user_id, password)
    except ProvisioningError as e:
        ts.audit(db, str(user), "tenant.owner_password_set", t.id, {"error": "chatwoot_refused"}, "failure")
        db.commit()
        raise HTTPException(502, f"Chatwoot did not accept the password change: {e}")
    ts.audit(db, str(user), "tenant.owner_password_set", t.id)
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


@router.post("/ui/tenants/{tid}/suspend")
def ui_suspend(tid: str, mode: str = Form("pause_outbound"), csrf: str = Form(...), user: str = Depends(staff),
               db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    if mode not in ("pause_outbound", "lock"):
        raise HTTPException(422)
    was = lc.chatwoot_locked(t)
    try:
        lc.suspend(t, mode, f"set by {user}")
    except lc.InvalidTransition as e:
        raise HTTPException(409, str(e))
    ts.audit(db, user, "tenant.ui_suspend", tid, {"mode": mode})
    if lc.chatwoot_locked(t) != was:
        jobs.enqueue(db, tid, "sync_chatwoot_status", f"cw-status:{tid}:{uid()}")
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


@router.post("/ui/tenants/{tid}/unsuspend")
def ui_unsuspend(tid: str, csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    was = lc.chatwoot_locked(t)
    try:
        lc.unsuspend(t)
    except lc.InvalidTransition as e:
        raise HTTPException(409, str(e))
    ts.audit(db, user, "tenant.ui_unsuspend", tid)
    if was:
        jobs.enqueue(db, tid, "sync_chatwoot_status", f"cw-status:{tid}:{uid()}")
    db.commit()
    return RedirectResponse(f"/ui/tenants/{tid}", status_code=303)


@router.get("/ui/rates", response_class=HTMLResponse)
def ui_rates(q: str = "", per: str = "20", page: int = 1, user: str = Depends(staff), db: Session = Depends(get_db)):
    from sqlalchemy import func, or_
    fx_rows = db.scalars(select(FxRate).order_by(FxRate.effective_from.desc()).limit(200)).all()
    approved = {f.approves_id for f in fx_rows if f.approves_id}
    base = select(RateCard)
    qq = q.strip()
    if qq:
        base = base.where(or_(RateCard.market == qq.upper(), RateCard.category == qq.lower()))
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    per = per if per in ("10", "20", "50", "all") else "20"
    size = total or 1 if per == "all" else int(per)
    pages = max(1, -(-total // size)) if total else 1
    page = min(max(1, page), pages)
    rows = db.scalars(base.order_by(RateCard.category, RateCard.market, RateCard.effective_from.desc()).offset((page - 1) * size).limit(size)).all()
    return render("rates", user, staff=True, csrf=csrf_token(user), approved=approved, fx=fx_rows, rates=rows, q=qq, per=per, page=page,
                  pages=pages, total=total)


@router.post("/ui/rates")
def ui_add_rate(category: str = Form(...), market: str = Form("*"), currency: str = Form(...), rate: str = Form(...),
                effective_from: str = Form(...), source: str = Form(...), csrf: str = Form(...),
                user: str = Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    try:
        card = rates_svc.add_rate(db, category=category, market=market, currency=currency, rate=Decimal(rate.strip()),
                                  effective_from=dt.date.fromisoformat(effective_from), source=source, actor=str(user))
    except (rates_svc.RateError, ArithmeticError, ValueError) as e:
        raise HTTPException(422, str(e))
    ts.audit(db, user, "rate.add", None, {"id": card.id, "category": card.category, "market": card.market,
                                          "currency": card.currency, "rate_micro": card.rate_micro, "version": card.version})
    db.commit()
    return RedirectResponse("/ui/rates", status_code=303)


@router.post("/ui/fx")
def ui_add_fx(base: str = Form("USD"), quote: str = Form(...), rate: str = Form(...), csrf: str = Form(...),
              user: str = Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    try:
        q = fx_svc.Quote(base.upper(), quote.upper(), Decimal(rate.strip()), "manual", now())
    except ArithmeticError:
        raise HTTPException(422, "bad rate")
    res = fx_svc.record_quotes(db, [q], str(user))
    ts.audit(db, user, "fx.add", None, {"pair": f"{q.base}/{q.quote}", "rate": str(q.rate), **res})
    db.commit()
    return RedirectResponse("/ui/rates", status_code=303)


@router.post("/ui/fx/{fx_id}/approve")
def ui_approve_fx(fx_id: str, csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    check_csrf(user, csrf)
    try:
        row = fx_svc.approve(db, fx_id, str(user))
    except fx_svc.FxError as e:
        raise HTTPException(409, str(e))
    ts.audit(db, user, "fx.approve", None, {"approved": fx_id, "new_row": row.id})
    db.commit()
    return RedirectResponse("/ui/rates", status_code=303)


def _int_or_none(v: str, name: str):
    v = (v or "").strip()
    if v == "":
        return None
    if not v.isdigit() or int(v) > 10_000_000:
        raise HTTPException(422, f"{name} must be a whole number, or blank")
    return int(v)


def _markup_or_none(v: str):
    v = (v or "").strip()
    if v == "":
        return None
    try:
        d = Decimal(v)
    except ArithmeticError:
        raise HTTPException(422, "markup must be a number such as 1.25")
    if not (Decimal("1") <= d <= Decimal("50")):
        raise HTTPException(422, "markup must be between 1 and 50")
    return d


@router.get("/ui/plans", response_class=HTMLResponse)
def ui_plans(user: str = Depends(staff), db: Session = Depends(get_db)):
    from sqlalchemy import func
    from ..models import Plan, TenantEntitlement
    plans = db.scalars(select(Plan).order_by(Plan.created_at)).all()
    counts = dict(db.execute(select(TenantEntitlement.plan_id, func.count()).group_by(TenantEntitlement.plan_id)).all())
    return render("plans", user, staff=True, plans=plans, counts=counts, csrf=csrf_token(user))


@router.post("/ui/plans/{code}")
def ui_plan_save(code: str, name: str = Form(...), seats: str = Form(""), channels: str = Form(""), ai_replies: str = Form(""),
                 default_markup: str = Form(""), kb_level: str = Form("basic"), active: str = Form("1"), csrf: str = Form(...),
                 user: str = Depends(staff), db: Session = Depends(get_db)):
    from ..models import Plan, TenantEntitlement
    check_csrf(user, csrf)
    p = db.scalar(select(Plan).where(Plan.code == code)) or (_ for _ in ()).throw(HTTPException(404))
    if kb_level not in ("basic", "standard", "advanced"):
        raise HTTPException(422, "bad knowledge base level")
    before = {"seats": p.seats, "channels": p.channels, "ai_replies": p.ai_replies, "markup": str(p.default_markup), "active": p.active}
    p.name, p.seats, p.channels = name.strip()[:100] or p.name, _int_or_none(seats, "seats"), _int_or_none(channels, "channels")
    p.ai_replies, p.default_markup, p.kb_level, p.active = _int_or_none(ai_replies, "AI replies"), _markup_or_none(default_markup), kb_level, active == "1"
    for t in db.scalars(select(Tenant).join(TenantEntitlement, TenantEntitlement.tenant_id == Tenant.id)
                        .where(TenantEntitlement.plan_id == p.id, Tenant.status.in_(("active", "suspended")))):
        jobs.enqueue(db, t.id, "sync_limits", f"sync-limits:{t.id}:{uid()}")
    ts.audit(db, user, "plan.update", None, {"code": p.code, "before": before, "after": {"seats": p.seats, "channels": p.channels,
             "ai_replies": p.ai_replies, "markup": str(p.default_markup), "active": p.active}})
    db.commit()
    return RedirectResponse("/ui/plans", status_code=303)


@router.post("/ui/plans")
def ui_plan_create(code: str = Form(...), name: str = Form(...), seats: str = Form(""), channels: str = Form(""), ai_replies: str = Form(""),
                   default_markup: str = Form(""), csrf: str = Form(...), user: str = Depends(staff), db: Session = Depends(get_db)):
    import re
    from ..models import Plan
    check_csrf(user, csrf)
    code = code.strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{2,40}", code) or db.scalar(select(Plan).where(Plan.code == code)):
        raise HTTPException(422, "plan code must be 2-40 lowercase letters, digits, - or _, and not already used")
    p = Plan(code=code, name=name.strip()[:100], seats=_int_or_none(seats, "seats"), channels=_int_or_none(channels, "channels"),
             ai_replies=_int_or_none(ai_replies, "AI replies"), default_markup=_markup_or_none(default_markup), currency="USD")
    db.add(p)
    ts.audit(db, user, "plan.create", None, {"code": code})
    db.commit()
    return RedirectResponse("/ui/plans", status_code=303)


@router.get("/ui/audit", response_class=HTMLResponse)
def ui_audit(q: str = "", per: str = "50", page: int = 1, user: str = Depends(staff), db: Session = Depends(get_db)):
    base = select(AuditLog)
    if q.strip():
        base = base.where(AuditLog.action.contains(q.strip()))
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    per, size, pages, page = _page_params(per, page, total, allowed=("50", "100", "200"), default="50")
    return render("audit", user, staff=True, rows=db.scalars(base.order_by(AuditLog.created_at.desc()).offset((page - 1) * size).limit(size)).all(),
                  q=q.strip(), per=per, page=page, pages=pages, total=total)


@router.get("/u/{token}", response_class=HTMLResponse, dependencies=[Depends(customer_api_only)])
def usage_page(token: str, db: Session = Depends(get_db)):
    s = get_settings()
    try:
        tid = URLSafeTimedSerializer(s.secret_key, salt="usage").loads(token, max_age=86400)
    except BadSignature:
        raise HTTPException(404, "link expired")
    t = db.get(Tenant, tid) or (_ for _ in ()).throw(HTTPException(404))
    led = db.scalars(select(LedgerEntry).where(LedgerEntry.tenant_id == tid).order_by(LedgerEntry.created_at.desc()).limit(30)).all()
    return render("usage", staff=False, t=t, s=ts.summary(db, t), ledger=led, topup=s.wisecp_topup_url)


from . import ui_ops          # noqa: E402  (registers its templates and routes; imported last because it builds on this module)
router.include_router(ui_ops.router)
