// E2E stand-in for the two upstreams of the ops console BFF:
//  - a minimal OIDC provider for the Keycloak `ops` realm (discovery, JWKS, authorize, token, end-session);
//  - services/metrics `/ops/v1/*`, answered from the envelopes recorded by
//    services/metrics/tests/record_ops_fixtures.py into tests/fixtures.
// Test controls: POST /__control {"variant":"ops"|"ops-empty","amr":["webauthn"],"roles":[...]}; GET /__calls.
import { createHash, createSign, generateKeyPairSync, randomBytes } from "node:crypto";
import { readFileSync } from "node:fs";
import { createServer } from "node:http";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const PORT = Number(process.env.E2E_UPSTREAM_PORT ?? 3391);
const ISSUER = `http://localhost:${PORT}/realms/ops`;
const CLIENT_ID = "ops-console";
const FIXTURES = join(dirname(fileURLToPath(import.meta.url)), "..", "fixtures");

const { privateKey, publicKey } = generateKeyPairSync("rsa", { modulusLength: 2048 });
const KID = "e2e-ops";
const jwk = { ...publicKey.export({ format: "jwk" }), kid: KID, alg: "RS256", use: "sig" };

const DEFAULT_CONTROL = { variant: "ops", amr: ["webauthn"], roles: ["platform_operator"] };
let control = { ...DEFAULT_CONTROL };
const codes = new Map();
let calls = [];

const b64url = (v) => Buffer.from(typeof v === "string" ? v : JSON.stringify(v)).toString("base64url");
function sign(payload) {
  const head = b64url({ alg: "RS256", typ: "JWT", kid: KID });
  const body = b64url(payload);
  const sig = createSign("RSA-SHA256").update(`${head}.${body}`).sign(privateKey).toString("base64url");
  return `${head}.${body}.${sig}`;
}

function tokens(grant) {
  const now = Math.floor(Date.now() / 1000);
  const base = { iss: ISSUER, sub: "op-e2e-1", iat: now, exp: now + 3600, amr: grant.amr, acr: "1" };
  return {
    token_type: "Bearer",
    expires_in: 3600,
    access_token: sign({ ...base, aud: CLIENT_ID, azp: CLIENT_ID, realm_access: { roles: grant.roles }, authenticator_id: "key-e2e-1" }),
    id_token: sign({ ...base, aud: CLIENT_ID, nonce: grant.nonce, name: "Operatör E2E", preferred_username: "operator.e2e" }),
    refresh_token: randomBytes(16).toString("hex"),
  };
}

/** Same mapping as the unit tests: /ops/v1/<name>?range=<r> → <name>-<r>.json. */
function fixtureName(url) {
  const path = url.pathname.replace(/^\/ops\/v1\//, "");
  if (path.endsWith("/diff")) return "pack-diff";
  if (url.searchParams.get("run_id")) return "medlog-run";
  if (path === "access/review.csv") return null;
  const range = url.searchParams.get("range");
  const panel = url.searchParams.get("panel");
  if (panel) return `${path}-${panel}-${range ?? "24h"}`;
  return range ? `${path}-${range}` : path.replace("/", "-");
}

const send = (res, status, body, type = "application/json") => {
  res.writeHead(status, { "Content-Type": type, "Cache-Control": "no-store" });
  res.end(typeof body === "string" ? body : JSON.stringify(body));
};

const readBody = (req) =>
  new Promise((resolve) => {
    const chunks = [];
    req.on("data", (c) => chunks.push(c));
    req.on("end", () => resolve(Buffer.concat(chunks).toString("utf8")));
  });

const server = createServer(async (req, res) => {
  const url = new URL(req.url ?? "/", `http://localhost:${PORT}`);
  const p = url.pathname;

  if (p === "/__control" && req.method === "POST") {
    control = { ...DEFAULT_CONTROL, ...JSON.parse((await readBody(req)) || "{}") };
    calls = [];
    return send(res, 200, control);
  }
  if (p === "/__calls") return send(res, 200, calls);
  if (p === "/__health") return send(res, 200, { ok: true });

  // OIDC provider
  if (p === "/realms/ops/.well-known/openid-configuration") {
    return send(res, 200, {
      issuer: ISSUER,
      authorization_endpoint: `${ISSUER}/protocol/openid-connect/auth`,
      token_endpoint: `${ISSUER}/protocol/openid-connect/token`,
      jwks_uri: `${ISSUER}/protocol/openid-connect/certs`,
      end_session_endpoint: `${ISSUER}/protocol/openid-connect/logout`,
      response_types_supported: ["code"],
      subject_types_supported: ["public"],
      id_token_signing_alg_values_supported: ["RS256"],
      code_challenge_methods_supported: ["S256"],
      token_endpoint_auth_methods_supported: ["client_secret_basic", "client_secret_post"],
    });
  }
  if (p === "/realms/ops/protocol/openid-connect/certs") return send(res, 200, { keys: [jwk] });
  if (p === "/realms/ops/protocol/openid-connect/auth") {
    const code = randomBytes(12).toString("hex");
    codes.set(code, {
      nonce: url.searchParams.get("nonce"),
      challenge: url.searchParams.get("code_challenge"),
      redirect: url.searchParams.get("redirect_uri"),
      amr: control.amr,
      roles: control.roles,
    });
    const back = new URL(url.searchParams.get("redirect_uri") ?? "/");
    back.searchParams.set("code", code);
    back.searchParams.set("state", url.searchParams.get("state") ?? "");
    back.searchParams.set("iss", ISSUER);
    res.writeHead(302, { Location: back.href });
    return res.end();
  }
  if (p === "/realms/ops/protocol/openid-connect/token" && req.method === "POST") {
    const form = new URLSearchParams(await readBody(req));
    if (form.get("grant_type") === "refresh_token") return send(res, 200, tokens({ ...control, nonce: undefined }));
    const grant = codes.get(form.get("code"));
    codes.delete(form.get("code"));
    const verifier = form.get("code_verifier") ?? "";
    if (!grant || createHash("sha256").update(verifier).digest("base64url") !== grant.challenge || form.get("redirect_uri") !== grant.redirect) {
      return send(res, 400, { error: "invalid_grant" });
    }
    return send(res, 200, tokens(grant));
  }
  if (p === "/realms/ops/protocol/openid-connect/logout") {
    res.writeHead(302, { Location: url.searchParams.get("post_logout_redirect_uri") ?? "/" });
    return res.end();
  }

  // services/metrics
  if (p.startsWith("/ops/v1/")) {
    const body = req.method === "GET" ? null : await readBody(req);
    calls.push({ method: req.method, path: p + url.search, body, authorization: Boolean(req.headers.authorization) });
    if (!req.headers.authorization?.startsWith("Bearer ")) return send(res, 401, { error: { code: "unauthorized", message_tr: "Yetkisiz.", retryable: false } });
    if (req.method !== "GET") {
      return send(res, 202, { source: "event_store", updated_at: new Date().toISOString(), data: { status: "pending" } });
    }
    if (p === "/ops/v1/access/review.csv") {
      res.writeHead(200, { "Content-Type": "text/csv; charset=utf-8", "Content-Disposition": 'attachment; filename="erisim-gozden-gecirme-20261209.csv"' });
      return res.end("hesap,rol\n");
    }
    const name = fixtureName(url);
    try {
      return send(res, 200, readFileSync(join(FIXTURES, control.variant, `${name}.json`), "utf8"));
    } catch {
      return send(res, 404, { error: { code: "not_found", message_tr: "Kayıt bulunamadı.", retryable: false } });
    }
  }
  return send(res, 404, { error: "not_found" });
});

server.listen(PORT, () => process.stdout.write(`ops e2e upstream on ${PORT}\n`));
