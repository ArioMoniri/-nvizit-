Recorded Keycloak 26 admin API responses (realm "ops"), values replaced with synthetic ones.
Used by tests/stubs.py:IssuerDouble as templates for the WebAuthn credential lookup.
  token.json        POST /realms/ops/protocol/openid-connect/token (client_credentials)
  credentials.json  GET  /admin/realms/ops/users/{id}/credentials (password + one WebAuthn key)
  events.json       GET  /admin/realms/ops/events?user={id}&type=LOGIN (newest first)
