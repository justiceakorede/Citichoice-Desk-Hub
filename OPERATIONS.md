# Operations

## What runs
- `hub`: web app and staff UI. `worker`: provisioning jobs, billing settlement, health alerts. `db`: Postgres. `backup`: daily dumps.

## Health
- Staff UI: **Health** page (worker, failed jobs, stuck queue, failed notifications). **Jobs** page lists failed jobs with a Retry button.
- Email alerts: set `OPS_ALERT_EMAIL` and the `SMTP_*` variables on the worker. You get one email when a problem appears and a reminder every 6 hours while it persists.
- A stopped worker cannot email you. Point an uptime monitor at `https://<hub host>/healthz/worker` (200 = worker alive, 503 = silent) and at `/healthz` (database reachable).

## Backups
- The `backup` service writes `/backups/deskhub-YYYYMMDD-HHMMSS.sql.gz` once a day (and once at start-up) and deletes dumps older than `BACKUP_KEEP_DAYS` (default 14).
- The dumps live in the `backups` Docker volume on the same server. Copy them elsewhere regularly (object storage, another machine). A backup on the same disk does not survive losing the disk.
- Check it ran: `docker compose logs backup` should show "backup written".

## Restore
1. Stop the app: `docker compose stop hub worker`.
2. Copy the dump out of the volume if needed, then load it into an empty database:
   `docker compose exec -T db psql -U hub -d postgres -c "DROP DATABASE deskhub;" -c "CREATE DATABASE deskhub OWNER hub;"`
   `gunzip -c deskhub-YYYYMMDD-HHMMSS.sql.gz | docker compose exec -T db psql -U hub -d deskhub`
3. Start again: `docker compose up -d hub worker` (migrations run on start).
4. Practise this once on a copy before you need it.

## Staff logins
- First login: `python -m app.cli create-local-user NAME` in the hub container. After that, use **Account** in the UI to change your password and add more logins.
- When Zitadel is live: set `LOCAL_LOGIN_ENABLED=false` and `BREAK_GLASS_SELF_APPROVAL=false`.
