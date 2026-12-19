"""Operations health: worker heartbeat, stuck/failed jobs, and an emailed alert when something needs a human."""
import datetime as dt
import hashlib
import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import NotificationLog, OpsState, ProvisioningJob, Tenant, now

log = logging.getLogger("deskhub.ops")
HEARTBEAT_STALE_SECONDS = 180
QUEUE_OVERDUE_MINUTES = 10
ALERT_REPEAT_HOURS = 6


def _aware(d):
    return d if d is None or d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def heartbeat(db: Session, worker_id: str) -> None:
    row = db.get(OpsState, "worker_heartbeat")
    if row is None:
        db.add(OpsState(key="worker_heartbeat", value={"worker": worker_id}))
    else:
        row.value, row.updated_at = {"worker": worker_id}, now()
    db.commit()


def worker_age_seconds(db: Session) -> float | None:
    row = db.get(OpsState, "worker_heartbeat")
    return None if row is None else (now() - _aware(row.updated_at)).total_seconds()


def worker_alive(db: Session) -> bool:
    age = worker_age_seconds(db)
    return age is not None and age <= HEARTBEAT_STALE_SECONDS


def checks(db: Session) -> list[dict]:
    """Each check: {key, ok, title, detail, link}. `ok` False means a person should look."""
    out = []
    age = worker_age_seconds(db)
    out.append(dict(key="worker", ok=age is not None and age <= HEARTBEAT_STALE_SECONDS, title="Background worker",
                    detail="never reported in" if age is None else (f"last seen {int(age)}s ago" if age <= HEARTBEAT_STALE_SECONDS
                                                                  else f"silent for {int(age // 60)} min: provisioning and billing jobs are not running"),
                    link=""))
    dead = db.scalar(select(func.count()).select_from(ProvisioningJob).where(ProvisioningJob.status.in_(("dead", "blocked")))) or 0
    out.append(dict(key="jobs_failed", ok=dead == 0, title="Failed provisioning jobs",
                    detail="none" if not dead else f"{dead} job(s) need a retry or a look", link="/ui/jobs"))
    cutoff = now() - dt.timedelta(minutes=QUEUE_OVERDUE_MINUTES)
    overdue = db.scalar(select(func.count()).select_from(ProvisioningJob).where(
        ProvisioningJob.status == "queued", ProvisioningJob.next_attempt_at < cutoff)) or 0
    out.append(dict(key="jobs_overdue", ok=overdue == 0, title="Queued jobs waiting too long",
                    detail="none" if not overdue else f"{overdue} job(s) have waited over {QUEUE_OVERDUE_MINUTES} min", link="/ui/jobs"))
    broken = db.scalar(select(func.count()).select_from(Tenant).where(Tenant.status == "provisioning_failed")) or 0
    out.append(dict(key="tenants_failed", ok=broken == 0, title="Tenants that failed to provision",
                    detail="none" if not broken else f"{broken} tenant(s)", link="/ui?status=provisioning_failed"))
    day = now() - dt.timedelta(hours=24)
    failed = db.scalar(select(func.count()).select_from(NotificationLog).where(NotificationLog.status == "failed", NotificationLog.created_at >= day)) or 0
    out.append(dict(key="notify_failed", ok=failed == 0, title="Failed customer notifications (24h)",
                    detail="none" if not failed else f"{failed} failed", link="/ui/notifications?status=failed"))
    return out


def problems(db: Session) -> list[dict]:
    return [c for c in checks(db) if not c["ok"]]


def alert_if_needed(db: Session) -> bool:
    """Emails OPS_ALERT_EMAIL when the set of problems changes, and again every few hours while it persists."""
    s = get_settings()
    probs = [c for c in problems(db) if c["key"] != "worker"]       # a dead worker cannot send; an external monitor watches /healthz/worker
    row = db.get(OpsState, "last_alert")
    finger = hashlib.sha256("|".join(f"{c['key']}:{c['detail']}" for c in probs).encode()).hexdigest()[:16]
    if not probs:
        if row is not None and (row.value or {}).get("fingerprint"):
            row.value = {"fingerprint": ""}
            db.commit()
        return False
    if not (s.ops_alert_email and s.smtp_host):
        return False
    last = row.value if row is not None else {}
    recent = row is not None and (now() - _aware(row.updated_at)) < dt.timedelta(hours=ALERT_REPEAT_HOURS)
    if recent and (last or {}).get("fingerprint") == finger:
        return False
    from . import notify
    body = "Citichoice Desk Hub needs attention:\n\n" + "\n".join(f"- {c['title']}: {c['detail']}" for c in probs) + f"\n\nOpen {s.public_url}/ui/health"
    ok, detail = notify.send_email(s.ops_alert_email, "Desk Hub: attention needed", body)
    if not ok:
        log.warning("ops alert email failed: %s", detail[:120])
        return False
    if row is None:
        db.add(OpsState(key="last_alert", value={"fingerprint": finger}))
    else:
        row.value, row.updated_at = {"fingerprint": finger}, now()
    db.commit()
    return True
