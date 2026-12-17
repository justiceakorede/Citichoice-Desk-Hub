# Customer authentication: what is known

## Inspected
- A web search for `account.citichoice.co` returned nothing about it (only unrelated bank sites).
- The sandbox cannot reach your network, so no discovery document, JWKS or login page was inspected.
- Only your own project notes exist: a self-hosted OIDC/OAuth2 hub, Logto preferred with Authentik as the alternative, already used for WordPress, WHMCS and Magento at the protocol level.

## Therefore NOT verified
Whether the IdP is deployed, its issuer URL, the audience/client the hub should use, which claims it issues (`sub`, `email`, `email_verified`), the token type (JWT or opaque), and how sessions reach a separate dashboard.

## What exists in the hub
- `app/auth/identity.py`: an `IdentityProvider` interface and an `Identity(subject, email, email_verified)` value.
- A development/test-only header adapter. In production the customer API answers 503 `sso_not_configured`. Tested.
- `tenant_members`: the server-side record of which IdP subject may see which tenant. `/customer/tenants` and `/customer/tenants/{id}` derive access from it and ignore any tenant id the browser supplies. A non-member gets the same 404 as a missing tenant. Customer responses omit markup, Chatwoot ids and WiseCP ids.
- First sign-in links an invitation to a subject only when the IdP says the email is verified.

## Emergency staff sign-in (optional)

If Zitadel is unavailable, an optional break-glass account can sign in at
`https://<STAFF_UI_HOST>/auth/break-glass`. If OIDC discovery fails at `/auth/login`,
the error page also links to it. This account receives the same administrator role
and server-side session checks as a Zitadel administrator; successful and failed
attempts are audited, limited to five failures per client address per 15 minutes
(and fifty failures globally per 15 minutes), and accepted TOTP codes cannot be reused.

1. Run `python -m app.cli break-glass-setup <username>` in a trusted terminal. Choose
   a unique password of at least 16 characters and enroll the printed URI/secret in
   an authenticator app. The command works without the database or Zitadel.
2. Put all three generated values (`BREAK_GLASS_USERNAME`,
   `BREAK_GLASS_PASSWORD_HASH`, `BREAK_GLASS_TOTP_SECRET`) in protected deployment
   secrets and redeploy. Leaving all three empty disables the feature; production
   refuses partial or malformed configuration.
3. Store the authenticator and recovery access separately from the server. Treat
   this credential as a full administrator account; rotate it after use and remove
   the three environment values when the emergency is over.

Do not use this as a routine login or share the account. The password itself is not
stored by the hub; the environment contains a salted scrypt hash and the TOTP secret.
The break-glass path still requires the staff UI host, HTTPS, the database, and a
valid server session configuration.

## To finish (needs the real IdP)
1. Confirm issuer, discovery URL and which client/audience the hub validates.
2. Write an adapter that verifies signature (JWKS), `iss`, `aud`, `exp`/`nbf`, and requires `email_verified` before linking an invite.
3. Decide token transport (Bearer from the dashboard backend, or cookie session) and CORS accordingly.
4. Keep service credentials (admin/internal keys) separate; they are never accepted on `/customer`.
