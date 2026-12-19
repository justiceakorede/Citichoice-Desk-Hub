from decimal import Decimal
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)   # an empty variable counts as "not set", so defaults apply

    env: str = "development"             # development | test | production
    database_url: str = ""
    secret_key: str = ""
    public_url: str = "https://hub.citichoice.net"

    chatwoot_url: str = ""               # e.g. https://desk.citichoice.net
    chatwoot_platform_token: str = ""    # Chatwoot super admin > Platform Apps token

    # Staff sign-in (Zitadel OIDC). The Basic-auth password is gone.
    oidc_issuer: str = ""                # exactly as in discovery, e.g. https://accounts.citichoice.co
    oidc_client_id: str = ""
    oidc_client_secret: str = ""         # set in the deployment platform only, never in git or chat
    oidc_redirect_uri: str = ""          # https://deskhub.citichoice.net/auth/callback
    oidc_post_logout_uri: str = ""       # https://deskhub.citichoice.net/auth/logged-out
    oidc_project_id: str = ""            # Zitadel project that holds the role
    oidc_required_role: str = "administrator"
    oidc_role_claim: str = ""            # default: urn:zitadel:iam:org:project:{project_id}:roles (plus the generic one)
    break_glass_username: str = ""
    break_glass_password_hash: str = ""
    break_glass_totp_secret: str = ""
    break_glass_self_approval: bool = False   # lets the break-glass/local administrator approve their own adjustment requests (turn off once Zitadel is live)
    local_login_enabled: bool = False    # staff sign-in with a username/password stored in the database (see `create-local-user`)
    staff_ui_host: str = ""              # deskhub.citichoice.net: serves /ui and /auth only
    api_host: str = ""                   # hub.citichoice.net: serves /admin, /internal, /healthz only
    session_idle_minutes: int = 30
    session_absolute_hours: int = 8
    customer_api_enabled: bool = False   # customer routes stay off until a customer dashboard is approved
    wisecp_topup_url: str = ""           # where the "Top up" button sends the customer

    # Customer stats (Chatwoot reports). A dedicated "hub-reporter" Chatwoot user, added as an administrator of every tenant
    # account, supplies this token. Platform tokens cannot read account reports.
    chatwoot_report_token: str = ""
    service_messages_free: bool = False   # Meta now charges service messages (1,000 free per number per month); False = charge them like the rest
    # Meta billing (daily reconciliation from Meta's own pricing analytics; see app/services/meta_billing.py)
    meta_access_token: str = ""             # system-user token with whatsapp_business_management; set in Coolify, never in git
    meta_waba_tokens: str = ""              # optional JSON {"<waba id>": "<token>"} for WABAs the main token cannot see (other Meta businesses)
    meta_graph_version: str = "v23.0"
    meta_billing_lag_hours: int = 36        # a UTC day is billed only this long after it ends, so Meta's figures have settled
    meta_billing_start: str = ""            # YYYY-MM-DD: nothing before this date is ever billed. REQUIRED: stops history from being charged
    # Customer notifications (weekly report, low-balance alert), sent from YOUR WhatsApp number and by email
    notify_wa_phone_number_id: str = ""     # your own WhatsApp Business phone number id
    notify_wa_token: str = ""               # falls back to META_ACCESS_TOKEN
    notify_wa_report_template: str = "weekly_report"
    notify_wa_low_template: str = "low_balance_alert"
    notify_wa_language: str = "en"
    notify_topup_url: str = ""            # where the "Buy credit" button/link in reports and alerts points (your client area)
    ops_alert_email: str = ""            # where the worker emails health alerts (failed jobs, stuck queue); needs SMTP_* set
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    price_display_market: str = "NG"    # market whose per-message prices the customer Overview shows (falls back to the default market *)
    stats_cache_seconds: int = 120       # Chatwoot report results are cached this long per tenant and range
    stats_http_timeout: float = 8.0

    # WhatsApp credit bought in WiseCP (docs/WISECP_AUDIT.md, "Top-up contract")
    wisecp_topup_addon_id: str = "48"                              # the add-on that sells Desk wallet credit
    wisecp_topup_description: str = "WhatsApp Prepaid Wallet Top-Up"   # fallback match on the invoice line text
    topup_convert_currency: bool = False       # a top-up paid in another currency than the wallet's is converted at the hub's fresh WiseCP rate; False = wait for staff
    topup_review_threshold_usd: Decimal = Decimal("0")             # anomalous paid invoices above this wait for staff; 0 = all wait

    fx_buffer_pct: Decimal = Decimal("0.03")   # disclosed currency buffer
    # The delivery status that creates a charge. Meta bills per DELIVERED message, but the exact payload your Chatwoot/Meta
    # integration sends is not yet verified, so this is a setting, not a constant.
    billable_status: str = "delivered"
    # A manual money change normally needs a SECOND person to approve. A person may approve their own request only up to this
    # amount (in USD, converted at the current rate). 0 = never. Every self-approval is flagged and audited.
    adjustment_self_approval_limit_usd: Decimal = Decimal("0")
    reservation_ttl_hours: int = 72      # a hold with no outcome by then is released and flagged for reconciliation
    provider_currency: str = "USD"       # the currency Meta bills Citichoice in (per-WABA setting arrives with the channel work)
    fx_max_age_hours: int = 48           # an FX rate older than this (at the time of the message) is refused, not used
    fx_quarantine_pct: Decimal = Decimal("25")   # a move bigger than this is held for staff approval
    wisecp_api_url: str = ""             # e.g. https://billing.citichoice.co (no trailing slash)
    wisecp_api_key: str = ""             # a READ-ONLY key limited to the finance scope; set only in the deployment platform
    wisecp_base_currency: str = "USD"    # WiseCP's base currency; the hub refuses rates if WiseCP's base ever changes
    marketing_min_balance_usd: Decimal = Decimal("5")   # minimum wallet balance for marketing sends, converted to each wallet currency
    # WhatsApp gateway: Chatwoot sends every WhatsApp message through the hub (WHATSAPP_CLOUD_BASE_URL), so an empty wallet stops
    # ALL sends (agents, bot, campaigns) before Meta is contacted. See docs/WA_GATEWAY.md.
    wa_gateway_secret: str = ""              # path secret: Chatwoot base URL = https://hub.../wa/<secret>. Empty = gateway disabled
    wa_gateway_upstream: str = "https://graph.facebook.com"
    wa_gateway_unmapped: str = "allow"       # a phone_number_id no tenant owns: allow (forward untouched) | block
    wa_gateway_template_category: str = "marketing"   # templates carry no category in the send call; price them as the dearest, to be safe
    wa_gateway_timeout: float = 30.0
    # Add Funds / auto-recharge (docs/AUTO_RECHARGE.md)
    wallet_presets_json: str = '{"NGN": [10000, 25000, 50000, 100000, 250000, 500000], "USD": [10, 25, 50, 100, 250, 500]}'
    recharge_min_usd: Decimal = Decimal("5")            # smallest single top-up, in USD (converted to the wallet's currency)
    recharge_max_usd: Decimal = Decimal("2000")         # largest single top-up
    recharge_max_failures: int = 3                      # consecutive failed automatic recharges before it pauses itself
    recharge_pay_timeout_minutes: int = 30              # an automatic recharge invoice not paid by then is cancelled and counts as a failure
    recharge_min_gap_minutes: int = 10                  # no new automatic recharge sooner than this after the last one
    recharge_daily_limit: int = 3                       # at most this many automatic recharges per tenant per day
    recharge_manual_expiry_hours: int = 72              # an unpaid Add Funds invoice stops being watched after this
    ai_pack_size: int = 5000
    suspend_grace_days: int = 7
    trusted_proxy_hops: int = 1          # Traefik (Coolify) = 1; Cloudflare + Traefik = 2


    def validate_for_runtime(self, require_staff_auth: bool = True) -> None:
        """Refuse to boot production with weak or missing configuration."""
        if self.env != "production":
            return
        problems = []
        if not self.database_url.startswith(("postgres://", "postgresql://", "postgresql+psycopg://")):
            problems.append("DATABASE_URL must be PostgreSQL in production")
        if len(self.secret_key) < 32:
            problems.append("SECRET_KEY must be at least 32 characters")
        if require_staff_auth:
            for name in ("staff_ui_host", "api_host"):
                if not getattr(self, name):
                    problems.append(f"{name.upper()} is required in production")
            recovery_values = (self.break_glass_username, self.break_glass_password_hash)
            if self.break_glass_totp_secret and not all(recovery_values):
                problems.append("BREAK_GLASS_TOTP_SECRET requires BREAK_GLASS_USERNAME and BREAK_GLASS_PASSWORD_HASH")
            if any(recovery_values) and not all(recovery_values):
                problems.append("BREAK_GLASS_USERNAME and BREAK_GLASS_PASSWORD_HASH must be set together")
            if all(recovery_values):
                from .auth.break_glass import decode_totp_secret, valid_password_hash
                if len(self.break_glass_username) > 88:
                    problems.append("BREAK_GLASS_USERNAME must be at most 88 characters")
                if not valid_password_hash(self.break_glass_password_hash):
                    problems.append("BREAK_GLASS_PASSWORD_HASH must be a supported scrypt hash")
                if self.break_glass_totp_secret:      # 2FA is optional; validate only when provided
                    try:
                        decode_totp_secret(self.break_glass_totp_secret)
                    except ValueError:
                        problems.append("BREAK_GLASS_TOTP_SECRET must be a valid base32 secret of at least 160 bits")
            oidc_values = (self.oidc_issuer, self.oidc_client_id, self.oidc_client_secret,
                           self.oidc_redirect_uri, self.oidc_project_id)
            if not all(oidc_values) and not self.break_glass_enabled:
                problems.append("OIDC_ISSUER, OIDC_CLIENT_ID, OIDC_CLIENT_SECRET, OIDC_REDIRECT_URI and OIDC_PROJECT_ID are required unless break-glass or local login is configured")
            if self.oidc_issuer and not self.oidc_issuer.startswith("https://"):
                problems.append("OIDC_ISSUER must be https")
            if self.oidc_redirect_uri and self.staff_ui_host and not self.oidc_redirect_uri.startswith(f"https://{self.staff_ui_host}/"):
                problems.append("OIDC_REDIRECT_URI must be on STAFF_UI_HOST over https")
            if self.staff_ui_host and self.staff_ui_host == self.api_host:
                problems.append("STAFF_UI_HOST and API_HOST must differ")
        if not self.chatwoot_url or not self.chatwoot_platform_token:
            problems.append("CHATWOOT_URL and CHATWOOT_PLATFORM_TOKEN are required")
        if problems:
            raise RuntimeError("Unsafe production configuration: " + "; ".join(problems))

    @property
    def effective_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        if self.env == "production":
            raise RuntimeError("DATABASE_URL is required")
        return "sqlite:///./dev.db"   # development convenience only, never production

    @property
    def break_glass_enabled(self) -> bool:
        return bool(self.local_login_enabled or (self.break_glass_username and self.break_glass_password_hash))

    @property
    def break_glass_requires_totp(self) -> bool:
        return bool(self.break_glass_totp_secret)


@lru_cache
def get_settings() -> Settings:
    return Settings()
