# AWS deployment (single-box pod)

## Constraints of the current account

The deploy IAM user can **only** launch EC2 instances through launch template
`lt-0762dc1e31cc67007` (eu-central-1) and must tag them `t3:pod=<name>`. It cannot:

- open security groups (the pod has **no inbound** ports at all),
- use ECR, RDS, ALB, ACM, Route 53, Secrets Manager or SSM Parameter Store,
- read the instance console.

So the whole platform runs on one instance with Docker Compose (the `prod` overlay), images come from
GHCR (or are built on the box), TLS and public hostnames come from a **Cloudflare Tunnel** (an outbound
connection from the box), secrets are generated on the box and kept in OpenBao, and the box reports its
own status through EC2 tags and an S3 object.

## Files

| File | Purpose |
|---|---|
| `launch-pod.sh` | Resolves the latest Canonical Ubuntu 24.04 LTS amd64 AMI (`describe-images`, owner 099720109477), renders `pod-userdata.sh` with the parameters, gzips it and calls `run-instances` with the launch template, `--image-id` override, `m7i.2xlarge`, IMDSv2, tags `t3:pod=onvizit`, `Name=<name>`. `--dry-run` validates permissions only. |
| `pod-userdata.sh` | Bootstrap: Docker Engine + compose plugin from Docker's apt repo, AWS CLI v2, clone of `https://github.com/ArioMoniri/-nvizit-` at the ref, `.env` from `infra/scripts/gen-env.sh` (random secrets, mode 600, never in git), prod compose profile, tunnel, systemd units, self-report. |
| `glitchtip-provision.sh` | Runs `infra/glitchtip/provision.py` in a one-off GlitchTip container on every deploy and boot (below, "GlitchTip"). |
| `keycloak_set_origins.py` | Re-points the `patient-web`/`ops-web` Keycloak clients at the current quick-tunnel origins (they change every boot). |
| `iam-policy-recommended.json` | The least-privilege policy to grant for a proper production setup (below). |

## Launch (the lead runs this; nothing is launched by CI)

```bash
infra/aws/launch-pod.sh --ref main --name onvizit-staging --dry-run   # permission check
infra/aws/launch-pod.sh --ref main --name onvizit-staging              # real launch
```

Named tunnel (after the owner maps the domain in Cloudflare):

```bash
infra/aws/launch-pod.sh --ref v0.1.0 --name onvizit-staging \
  --tunnel-token-file ~/cloudflare-tunnel.token --domain <owner-domain>
```

In the Cloudflare dashboard the tunnel's public hostnames map `onvizit.<domain>`, `ops.<domain>` and
`auth.<domain>` to `http://caddy:80` with **HTTP Host Header** `onvizit.internal`, `ops.internal`,
`auth.internal` respectively (Caddy routes on those canonical names).

Note: user-data is readable by anyone with `ec2:DescribeInstanceAttribute`; a tunnel token passed this
way is exposed to those principals. With the recommended policy the token moves to Secrets Manager.

## What the box does

1. **First boot** (cloud-init): packages, swap off (OpenBao requirement), clone, `.env`, systemd units.
2. **Tunnel.** Without a token: three `trycloudflare.com` quick tunnels (`onvizit`, `ops`, `auth`), each
   sending the canonical Host header to Caddy on `127.0.0.1:8080`. Their URLs are written to `.env`
   (`PUBLIC_HOST_*`, `KC_HOSTNAME`) before the stack starts. With a token: the `cloudflared` compose service
   runs the named tunnel.
3. **Stack.** `docker compose -f docker-compose.yml -f infra/compose/prod.yml --profile apps --profile prod up -d --wait`.
   Images `ghcr.io/ariomoniri/onvizit-<svc>:sha-<commit>` when `release.yml` has published them; otherwise
   they are built on the box. OpenBao runs in server mode: `openbao-init` initialises it on first start,
   keeps the unseal key and root token in `/opt/onvizit/openbao-keys` (root, 0700) and `openbao-unsealer`
   re-unseals after a container restart and keeps the service tokens renewed (see "OpenBao service tokens"). Provider keys (ElevenLabs, LLM, Lambda) are written into OpenBao kv
   and reach the services only through `infra/openbao/exec_with_secrets.py`.
4. **Report** (after the stack is healthy, then every 5 minutes):
   - EC2 tags on its own instance: `onvizit:tunnel=<booth URL>`, `onvizit:status=healthy|degraded|failed`,
     `onvizit:git_sha`;
   - `s3://intake-clips/onvizit/pod-status.json` with `{tunnel_url, tunnel_urls, git_sha, health, ...}`.
   Both are best effort (they need `ec2:CreateTags` on itself and `s3:PutObject` in the instance role);
   failures are logged in `/var/log/onvizit-pod.log` and the status stays in `/opt/onvizit/state/`.
5. **Reboot:** `onvizit-pod.service` brings everything back; quick-tunnel URLs change, so `.env` and the
   Keycloak clients are updated and the new URL is re-reported.
6. **Daily:** `onvizit-keycloak-inactivity.timer` disables ops accounts inactive for 60 days.
7. **GlitchTip** (every firstboot and boot, after the stack is up): see "GlitchTip" below.

Read the status from a workstation:

```bash
aws ec2 describe-instances --region eu-central-1 --filters Name=tag:t3:pod,Values=onvizit \
  --query 'Reservations[].Instances[].[InstanceId,State.Name,Tags[?Key==`onvizit:status`].Value|[0],Tags[?Key==`onvizit:tunnel`].Value|[0]]' \
  --output table
```

## Known limits of the single-box setup

- One instance: no high availability; the data lives on the root EBS volume (snapshot it).
- OpenBao unseal key is on the same box (no KMS). Anyone with root on the box can read every secret.
- Quick-tunnel hostnames are random and change at every boot; they are for staging and demos only.
- Docker Hub anonymous pull limits apply to the box's public IP.

## Recommended IAM policy for production (`iam-policy-recommended.json`)

Grants only what a proper deployment needs, scoped to eu-central-1 and to resources tagged
`t3:pod=onvizit` or named `onvizit-*`:

| Need | Statements |
|---|---|
| Launch/stop/terminate only our instances; tags limited to `t3:pod`, `Name`, `onvizit:*` | `Ec2LaunchOnlyTaggedOnvizit`, `Ec2LaunchSupportingResources`, `Ec2ManageOwnInstances` |
| Security groups: create tagged, edit/delete only tagged ones (ALB 443 in, app ports from ALB SG only) | `SecurityGroupsCreateTagged`, `SecurityGroupsManageTaggedOnly` |
| Private image registry instead of GHCR | `EcrPushPullOnvizitRepos`, `EcrAuthToken` (repos `onvizit-*`) |
| Managed PostgreSQL 16 with backups/PITR | `RdsPostgresTaggedOnvizit`, `RdsManageTaggedOnvizit` (`onvizit-*`) |
| ALB + ACM certificates (replaces the tunnel) | `LoadBalancerTaggedOnvizit`, `LoadBalancerManageTaggedOnvizit`, `AcmCertificatesTagged`, `AcmManageTagged` |
| DNS records for `onvizit.`, `ops.`, `auth.` and ACM validation only | `Route53OnvizitZoneRecords` |
| Secrets (tunnel token, DB master password, provider keys) out of user-data | `SecretsManagerOnvizitPrefix` (`onvizit/*`) |
| OpenBao auto-unseal with a tagged KMS key (no unseal key on disk) | `KmsAutoUnsealOpenBao` |
| Attach the pod instance role (`onvizit-pod`: `ec2:CreateTags` on itself, `s3:PutObject` to `intake-clips/onvizit/*`, `secretsmanager:GetSecretValue` on `onvizit/*`, KMS for unseal) | `PassPodInstanceRoleOnly`, `PodStatusObject` |

Nothing in the policy allows IAM user/role creation, VPC changes or access to resources not tagged/named
for Önvizit. Replace the account wildcard (`*`) in ARNs with the account id when attaching it.

## Storage on the box

The API only accepts S3 outside dev/test. The prod profile runs SeaweedFS (`objects`) as an S3 endpoint
on the compose network with SSE-S3 enabled; `objects-init` creates the `onvizit-recordings` bucket.
Credentials and key material (`OBJECT_STORE_*`) are generated into `.env` on first boot. Back up the
`objects-data` volume together with Postgres; losing `OBJECT_STORE_SSE_KEY` makes stored recordings
unreadable. On Kubernetes, use the hospital's S3 (or AWS S3 in eu-central-1) instead.

## OpenBao service tokens

`openbao-init` gives each service (api, inference) an orphan **periodic** token with a **72 h period**
(policies `onvizit-api` / `onvizit-inference`, files in the `openbao-token-<svc>` volumes). A periodic
token never reaches a maximum TTL but expires 72 h after its last renewal. Three things renew it:

- the api renews its own token (`auth/token/renew-self`) at start and every ~12 h (jittered; after a
  failure every ~5 min; `ONVIZIT_OPENBAO_RENEW_INTERVAL_S`, `ONVIZIT_OPENBAO_RETRY_INTERVAL_S`), and
  re-reads `/run/secrets/openbao/token` when OpenBao answers 403, so a re-issued token is picked up
  without a restart;
- `exec_with_secrets.py` renews the token at every service start (before it reads the kv secrets);
- `openbao-unsealer` (prod overlay) renews both tokens every hour (`OPENBAO_TOKEN_CHECK_S`) whether or
  not the services run, and re-issues a token OpenBao no longer accepts.

Signals: `/readyz` of the api has an `openbao` check (lookup-self, cached 60 s) and goes 503 when the
token is invalid (`ApiReadyzProbeFailing`); `onvizit_api_openbao_token_renewals_total{outcome}` and
`onvizit_api_openbao_token_ttl_seconds` drive `ApiOpenBaoTokenRenewFailing` (ticket) and
`ApiOpenBaoTokenTtlLow` (page, under 24 h). Logs carry `openbao_token_renew_failed status=<code>` /
`openbao_token_reloaded` only, never a token, accessor or policy.

**If a token expired anyway** (symptoms: new booth sessions return 500, `/readyz` shows
`"openbao": false`, `exec_with_secrets: ELEVENLABS_API_KEY not provisioned` at inference start):

1. Re-issue the tokens: `docker compose -f docker-compose.yml -f infra/compose/prod.yml --profile apps
   --profile prod run --rm openbao-init` (idempotent; renews valid tokens, re-issues invalid ones), or
   redeploy (`up -d --wait` re-runs it).
2. The api picks the new token up on its next OpenBao call or readiness check. Inference loads its
   provider keys only at start: `... restart inference` after step 1.
3. Check `docker compose ... logs openbao-unsealer` for `token maintenance failed` (sealed OpenBao, root
   token file missing) and fix the cause.

## GlitchTip

`pod-userdata.sh` (`bring_up` → `provision_glitchtip`) runs `infra/aws/glitchtip-provision.sh` after
`compose up`, on the first boot, on every deploy (the deploy re-runs `firstboot`) and on every reboot.
It is idempotent and never fails the deploy (a failure is logged in `/var/log/onvizit-pod.log`):

1. A one-off container of the GlitchTip image (`compose run --rm --no-deps -T glitchtip-web python
   /provision/provision.py`, `infra/glitchtip` mounted read-only) creates, if missing: a service identity
   that cannot log in (unusable password, not staff, no alert mail; not a person's account), the
   organisation `onvizit`, the projects `api`, `metrics`, `inference`, `patient-web`, `ops-web`, and one
   API token with the read scopes `project:read`, `event:read`, `org:read` only.
2. The token is written by that container straight into OpenBao (`secret/onvizit/glitchtip#api_token`).
   The OpenBao root token reaches it on stdin only. The API token is never printed, logged or written to
   `.env`. A token already stored there that GlitchTip still accepts (for example one rotated from the
   ops panel) is kept.
3. The per-service DSNs (`GLITCHTIP_DSN_API`, `_METRICS`, `_INFERENCE`, `_PATIENT_WEB`, `_OPS_WEB`, all
   `http://<key>@glitchtip-web:8000/<id>`) and `GLITCHTIP_ORG=onvizit` go into `.env` (mode 600) and
   `/opt/onvizit/env`; the app services whose env changed are recreated, and `metrics` is restarted when
   a new token was stored (it reads OpenBao at start). On a steady box nothing is restarted.

The web apps report server-side only (Next.js `onRequestError`, `src/server/errorReport.ts`), from their
containers to `glitchtip-web:8000`, so no browser traffic reaches GlitchTip and Caddy has no route to it.
GlitchTip checks the token scopes on its issue, event and project API; a few per-user endpoints
(own profile, uptime monitors) are not scope-checked by GlitchTip v5.1.

Run it by hand (as root on the box): `cd /opt/onvizit/src && infra/aws/glitchtip-provision.sh`.

## One-off: legacy TTS clip clean-up (compliance A7)

Clips rendered by `POST /tts` before session marking carry no mark, so the 30-day purge never deletes
them. `onvizit_inference.voice.purge_legacy` deletes every clip object that is neither listed in
`content/clips/manifest.json` (static clips) nor session-marked. Dry run by default; `--apply` deletes;
it prints counts only (`clips`, `static`, `session`, `legacy`, `deleted`) and refuses to run without a
non-empty manifest. Run once, four-eyes (platform operator plus a second operator watching), as root on
the box:

```bash
cd /opt/onvizit/src
C=(docker compose -f docker-compose.yml -f infra/compose/prod.yml --profile apps --profile prod)
"${C[@]}" run --rm --no-deps -T --entrypoint python -v "$PWD/content/clips:/app/clip-manifest:ro" \
  inference -m onvizit_inference.voice.purge_legacy --manifest /app/clip-manifest/manifest.json
# check the counts (static should equal the clips the booth uses), then:
"${C[@]}" run --rm --no-deps -T --entrypoint python -v "$PWD/content/clips:/app/clip-manifest:ro" \
  inference -m onvizit_inference.voice.purge_legacy --manifest /app/clip-manifest/manifest.json --apply
```
## Audit trail: write-once tables and qualified time-stamps

No S3 Object Lock bucket or other AWS resource is used: write-once (WORM) storage is enforced inside the
stack.

- **Database.** The audit, ledger and hash-chain tables (`audit_log` with `admin_audit.v1` and
  `data_access.v1`, `events`, `medlog`, `consent_ledger`, `pii_vault`, `signed_documents`, `recordings`,
  `pack_promotions`, `stats_reset`, `gpu_usage`, `audit_checkpoints`, `audit_checkpoint_timestamps`) refuse
  `UPDATE`, `DELETE` and `TRUNCATE` by trigger, and the `onvizit` role that owns them (the api and the
  migrations run as it) holds no `UPDATE`, `DELETE` or `TRUNCATE` privilege on them (migration 0007). Changing
  a row would need a deliberate DDL step (`GRANT`, `DISABLE TRIGGER`) or the Postgres superuser.
- **Daily checkpoints.** Once a day (checked hourly, `ONVIZIT_AUDIT_CHECKPOINT_INTERVAL_S`) the api writes the
  head of every chain (last id, count, head hash; for the per-session event chains one digest over all
  session heads) to `audit_checkpoints`, with the sha256 of that document. `GET /internal/ops/chains`
  (`checkpoints`) checks every checkpoint against the chains: a later rewrite of a whole chain, even a
  consistent one by the superuser, no longer matches. Metric: `onvizit_api_audit_checkpoints_total{outcome}`.
- **Qualified time-stamps (BTK / ESHS).** The checkpoint digest is sent as an RFC 3161 time-stamp query to
  `ONVIZIT_TSA_URL` and the returned token is kept in `audit_checkpoint_timestamps` (its message imprint and
  signature are checked on receipt and at every verification). This anchors the trail outside the database
  and outside AWS. The URL and, if the provider uses HTTP basic authentication, a user name and password
  come with a subscription to a time-stamp service of a Turkish electronic certificate service provider
  (ESHS) authorised by BTK. To turn it on (hand step, needs the subscription):
  1. put `ONVIZIT_TSA_URL=<provider endpoint>` in `.env`;
  2. if the provider gave credentials, put `TSA_USERNAME` / `TSA_PASSWORD` in `.env` for one `openbao-init`
     run (it stores them in `secret/onvizit/tsa`), then remove them from `.env`; the api reads them from
     OpenBao at start (`exec_with_secrets.py`) and sends them only over https outside dev;
  3. redeploy (`up -d --wait`). The ops chains view then shows `timestamp.status` `stamped` (else
     `pending`, retried hourly for 7 days) instead of `not_configured`.
  The client speaks standard RFC 3161 over HTTP(S) with optional basic authentication. A provider that
  authenticates subscribers with its own scheme (for example a customer number in a custom header) needs a
  small adapter in `services/api/src/onvizit_api/tsa.py` first. Keep the provider's root certificate with
  the evidence: the api checks the token's signature with the certificate inside it, not the chain to the
  provider's root.
- **Keyed withdrawal codes.** Research withdrawal codes are stored as HMAC under the OpenBao transit key
  `withdrawal-codes` (created by `openbao-init`, policy `transit/hmac/withdrawal-codes`), always key version 1:
  do not rotate that key. `openbao-init` must run once after this change before research answers are
  taken (every `up` runs it).

## Troubleshooting without console access

The account cannot read the instance console. The instance profile allows SSM Run Command (`aws ssm send-command`, document `AWS-RunShellScript`) for read-only checks such as `tail /var/log/onvizit-pod.log`. Otherwise read the tags: `onvizit:status`,
`onvizit:unhealthy` (services not healthy) and `onvizit:error` (failing line and last log line).
