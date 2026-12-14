# Keycloak realms

Realm exports in this directory are imported at Keycloak start (`--import-realm`; existing realms are
never overwritten). Values such as client secrets and public hostnames are `${ENV}` references that
Keycloak resolves from its container environment at import time — the files contain no secrets.

| Realm | Clients | Users | Session |
|---|---|---|---|
| `booth` | `booth-device` — confidential, **client credentials only** (no browser flow). Held server-side by the patient-web BFF. Production: one client per physical booth (`booth-<site>-<n>`), so a stolen device is revoked alone. | service account with role `booth_device` | token 5 min, no refresh token |
| `staff` | `patient-web` — confidential, auth code + PKCE S256 | front-desk staff, role `booth_staff` | idle 10 min, max 1 h |
| `ops` | `ops-web` — confidential, auth code + PKCE S256 | roles `platform_operator`, `content_author`, `content_reviewer`, `auditor` (research transcripts and clips: `platform_operator` only, every read audited) | idle 15 min, max 8 h |

There is no `researcher` role (owner decision 2026-12-14: research access is the admin role). A live `ops`
realm imported before that still lists it; no service accepts it any more. To remove it there (as root on the
pod, from `/opt/onvizit/src`):

```bash
docker compose -f docker-compose.yml -f infra/compose/prod.yml --profile apps --profile prod exec -T keycloak sh -c \
  'K=/opt/keycloak/bin/kcadm.sh; C=/tmp/kcadm.config; $K config credentials --config $C --server http://localhost:8080 \
   --realm master --user "$KC_BOOTSTRAP_ADMIN_USERNAME" --password "$KC_BOOTSTRAP_ADMIN_PASSWORD" \
   && $K delete roles/researcher -r ops --config $C; rm -f $C'
```

All tokens carry the audience `onvizit-api`. All realms: brute-force lockout (5 failures, growing wait),
12+ character passwords with history, no self-registration, no password grant, `tr` default locale,
login/admin events stored 90 days.

## Login theme

`staff` and `ops` use the `onvizit` login theme (`themes/onvizit/login`): keycloak.v2 plus a CSS layer in the
product's liquid glass style, a template override for the brand mark and per-realm title ("Görevli girişi",
"İzleme merkezi girişi"), Manrope shipped inside the theme, and Turkish strings in
`messages/messages_tr.properties`. The UI is Turkish only (`supportedLocales: ["tr"]`). Compose mounts the
theme read-only at `/opt/keycloak/themes/onvizit`. Realm import does not touch existing realms, so
`infra/aws/keycloak_set_origins.py` (run on every pod boot) also re-applies `loginTheme` and the locale settings.
While editing, run Keycloak with `--spi-theme--cache-themes=false --spi-theme--cache-templates=false`.

## Ops realm: WebAuthn is mandatory

The realm's browser flow is `ops-browser-webauthn`:

```
ops-browser-webauthn                          (top level)
├── Cookie                                     ALTERNATIVE
└── ops-browser-webauthn-forms                 ALTERNATIVE
    ├── ops-loa1-password                      CONDITIONAL
    │   ├── Condition - Level of Authentication REQUIRED  (level 1, max age 8 h)
    │   └── Username Password Form             REQUIRED  (amr "pwd")
    └── ops-loa2-webauthn                      CONDITIONAL
        ├── Condition - Level of Authentication REQUIRED  (level 2, max age 8 h)
        └── WebAuthn Authenticator             REQUIRED  (amr "hwk")
```

On a fresh login both levels run. Token claims the ops console and four-eyes checks rely on:

| Claim | Source | Value after a normal ops login |
|---|---|---|
| `acr` | realm `acr.loa.map` `{"password":"1","webauthn":"2"}`, built-in `acr` client scope | `webauthn` |
| `amr` | `oidc-amr-mapper` on `ops-web`; `default.reference.value` on each execution config | `["pwd","hwk"]` |

`ops-web` sets `minimum.acr.value=webauthn` (and `default.acr.values=webauthn`), so Keycloak refuses to issue
an ops token below LoA 2 even if a client asks for `acr_values=password`. The amr/LoA max age equals the SSO
max lifespan (28800 s), so a cookie re-login inside the session keeps both values.

Credential id: stock Keycloak 26.4 does not put the WebAuthn credential id in tokens. It is recorded as
`public_key_credential_id` in the `LOGIN` event details (realm events are enabled), and the user's
credentials are listed by `GET /admin/realms/ops/users/{id}/credentials`. A token claim would need a custom
protocol-mapper SPI.

Every interactive login needs a WebAuthn assertion (platform passkey or a roaming security key) with
user verification `required`. The required action `webauthn-register` is a **default action**, so each new
operator registers an authenticator on first login before any token is issued; there is no way to skip it.
`webauthn-register-passwordless` is enabled for operators who also want a discoverable passkey. OTP is
disabled. The client has `directAccessGrantsEnabled=false`, so no flow bypasses the browser flow.

Onboarding: an existing `platform_operator` (four-eyes) creates the user, assigns roles and sends the
execute-actions e-mail (`UPDATE_PASSWORD`, `webauthn-register`). Lost authenticator: an admin removes the
credential and re-issues `webauthn-register`; the event is in the admin event log.

## Ops realm: 60-day inactivity policy

An ops account with no successful login for **60 days** is disabled. Keycloak has no native inactivity lock,
so `infra/k8s/base/files/keycloak_disable_inactive.py` enforces it daily:

- activity = stored `LOGIN` events (retained 90 days, longer than the window);
- accounts younger than 60 days are skipped (enrolment window);
- disabling writes an admin event; the script prints user ids only;
- re-enabling requires a `platform_operator` and a second approver (four-eyes), recorded in the ops audit log.

It runs as the k8s CronJob `keycloak-inactivity` (`infra/k8s/base/keycloak-inactivity.yaml`) and,
on the single-box AWS pod, as the systemd timer installed by `infra/aws/pod-userdata.sh`.

The staff realm follows the hospital's HR leaver process instead; the same script can be pointed
at them with `INACTIVITY_REALM`.

### API service account (`ops` realm)

`onvizit-api-admin` is a confidential, service-account-only client with `realm-management` roles `view-users` and `view-events`. Because the client has `fullScopeAllowed: false`, the realm also maps those two roles into its scope (`clientScopeMappings`); without that mapping the token carries no roles and the admin API answers 403. On a realm imported before this mapping existed, add it once in the admin console (Clients → onvizit-api-admin → Client scopes → dedicated scope → Scope → Assign role → realm-management: view-users, view-events). The API uses it for four-eyes: it reads the `LOGIN` event matching the token's `sid` to find which WebAuthn credential signed in, falling back to the user's only WebAuthn key. The secret is `KC_OPS_ADMIN_CLIENT_SECRET` in compose and `onvizit/k8s/api#keycloak_admin_client_secret` in OpenBao.
