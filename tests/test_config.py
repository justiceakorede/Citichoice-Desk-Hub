import pytest
from app.config import Settings

GOOD = dict(env="production", database_url="postgresql://u:p@db/hub", secret_key="x" * 40,
            chatwoot_url="https://desk.example", chatwoot_platform_token="t",
            oidc_issuer="https://accounts.example", oidc_client_id="cid", oidc_client_secret="shh",
            oidc_redirect_uri="https://deskhub.example/auth/callback", oidc_project_id="123",
            staff_ui_host="deskhub.example", api_host="hub.example")


def prod(**kw):
    return Settings(_env_file=None, **{**GOOD, **kw})


def test_good_production_config_passes():
    prod().validate_for_runtime()


@pytest.mark.parametrize("kw", [
    dict(database_url=""), dict(database_url="sqlite:///x.db"), dict(secret_key="short"), dict(chatwoot_url=""),
    dict(oidc_issuer=""), dict(oidc_issuer="http://accounts.example"), dict(oidc_client_secret=""), dict(oidc_client_id=""),
    dict(oidc_project_id=""), dict(staff_ui_host=""), dict(api_host=""),
    dict(oidc_redirect_uri="https://elsewhere.example/auth/callback"),
    dict(oidc_redirect_uri="http://deskhub.example/auth/callback"),
    dict(api_host="deskhub.example"),
])
def test_unsafe_production_config_refuses_to_boot(kw):
    with pytest.raises(RuntimeError):
        prod(**kw).validate_for_runtime()


def test_production_has_no_sqlite_fallback():
    with pytest.raises(RuntimeError):
        prod(database_url="").effective_database_url


def test_customer_api_is_off_by_default():
    assert prod().customer_api_enabled is False


def test_break_glass_must_be_fully_configured_in_production():
    with pytest.raises(RuntimeError, match="must all be set together"):
        prod(break_glass_username="admin").validate_for_runtime()


def test_valid_break_glass_config_is_optional_and_accepted():
    from app.auth.break_glass import hash_password
    values = dict(break_glass_username="admin", break_glass_password_hash=hash_password("a very long secure password"),
                  break_glass_totp_secret="GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ")
    prod(**values).validate_for_runtime()


def test_valid_break_glass_allows_production_without_zitadel_client_config():
    from app.auth.break_glass import hash_password
    prod(oidc_issuer="", oidc_client_id="", oidc_client_secret="", oidc_redirect_uri="", oidc_project_id="",
         break_glass_username="admin", break_glass_password_hash=hash_password("a very long secure password"),
         break_glass_totp_secret="GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ").validate_for_runtime()


def test_worker_runtime_does_not_require_staff_or_zitadel_configuration():
    prod(staff_ui_host="", api_host="", oidc_issuer="", oidc_client_id="", oidc_client_secret="",
         oidc_redirect_uri="", oidc_project_id="").validate_for_runtime(require_staff_auth=False)


def test_worker_runtime_still_requires_database_and_chatwoot():
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        prod(database_url="", staff_ui_host="", api_host="", oidc_issuer="", oidc_client_id="",
             oidc_client_secret="", oidc_redirect_uri="", oidc_project_id="").validate_for_runtime(require_staff_auth=False)
    with pytest.raises(RuntimeError, match="CHATWOOT_URL"):
        prod(chatwoot_url="", staff_ui_host="", api_host="", oidc_issuer="", oidc_client_id="",
             oidc_client_secret="", oidc_redirect_uri="", oidc_project_id="").validate_for_runtime(require_staff_auth=False)
