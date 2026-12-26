// Checks the static exports in apps/*/out (built by scripts/bundle/build_static.sh):
//   node --test scripts/bundle/static_export.test.mjs
// The same files must run behind any address and port, with no Node server next to them.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, extname, join, relative, sep } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");

const APPS = [
  { name: "patient-web", pages: ["index.html", "404.html"] },
  {
    name: "ops-web",
    pages: ["index.html", "404.html", "giris/index.html", "robots.txt"].concat(
      // The on-prem admin panel's pages (the sign-in page is giris/ above).
      ["arastirma", "sorular", "ayarlar", "hesaplar", "kayitlar", "icd", "hesabim", "baglantilar", "formlar", "izler", "katilim", "veritabani"].map((p) => `${p}/index.html`),
    ),
    // The cloud console's own screens are not in the pod's export: their addresses answer 404 (on-site spec).
    absent: ["api-ayarlari", "erisim", "guvenlik", "hasta-yuku", "hatalar", "icerik", "kapasite", "medlog", "modeller", "ses"].map((p) => `${p}/index.html`),
    // The panel signs in against the API's local accounts: the export must carry that client.
    adminApi: ["/admin/v1", "/auth/login", "/auth/session", "X-CSRF"],
  },
];

/** Paths that a Node server answers today; in the static build they belong to the gateway. */
const SERVER_ONLY = ["api", "bff", "healthz", "readyz", "metrics", "version", "server"];

/**
 * Hosts that may appear as text in the bundles: XML namespaces, links inside framework error messages
 * and one-letter parse bases (`new URL(x, "http://n")`). None is contacted by the apps
 * (the gateway's CSP is `connect-src 'self'`).
 */
// Hosts named as text only (no port): framework comments, schema ids, and the font licence (SIL OFL) that
// travels beside the stage view's bundled font.
const TEXT_ONLY_HOSTS = new Set(["www.w3.org", "nextjs.org", "react.dev", "github.com", "json-schema.org", "scripts.sil.org"]);
const TEXT_EXT = new Set([".html", ".js", ".css", ".json", ".txt", ".map", ".svg", ".webmanifest"]);

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}

function inline(html) {
  const found = { "script-src": [], "style-src": [] };
  for (const m of html.matchAll(/<(script|style)\b([^>]*)>([\s\S]*?)<\/\1>/gi)) {
    const [, tag, attrs, text] = m;
    if (!text) continue;
    if (tag.toLowerCase() === "script" && (/\ssrc=/i.test(attrs) || /type="(?!module|text\/javascript|application\/javascript)[^"]+"/i.test(attrs))) continue;
    found[tag.toLowerCase() === "script" ? "script-src" : "style-src"].push(`'sha256-${createHash("sha256").update(text, "utf8").digest("base64")}'`);
  }
  return found;
}

for (const app of APPS) {
  const out = join(ROOT, "apps", app.name, "out");
  const built = existsSync(join(out, "index.html"));
  const files = built ? walk(out) : [];
  const rel = (p) => relative(out, p).split(sep).join("/");
  const text = (p) => readFileSync(p, "utf8");
  const t = (name, fn) => test(`${app.name}: ${name}`, { skip: built ? false : "not built (scripts/bundle/build_static.sh)" }, fn);

  t("every page is a file", () => {
    for (const page of app.pages) assert.ok(existsSync(join(out, page)), `${page} is missing`);
    for (const page of app.absent ?? []) assert.ok(!existsSync(join(out, page)), `${page} is in the export`);
  });

  t("no server route is emitted", () => {
    for (const name of SERVER_ONLY) assert.ok(!existsSync(join(out, name)), `${name} must be answered by the gateway, not exported`);
    const stray = files.map(rel).filter((p) => p.endsWith(".js") && !p.startsWith("_next/static/"));
    assert.deepEqual(stray, [], "JavaScript outside _next/static would need a Node runtime");
  });

  if (app.adminApi) {
    t("the sign-in page and the admin API client are in the export", () => {
      const chunks = files.filter((p) => rel(p).startsWith("_next/static/") && p.endsWith(".js")).map(text);
      for (const needle of app.adminApi) assert.ok(chunks.some((c) => c.includes(needle)), `no chunk mentions ${needle}`);
      // The session is the API's cookie: the page code never writes a cookie or stores a token.
      const own = chunks.filter((c) => c.includes("/auth/login"));
      for (const c of own) assert.ok(!/document\.cookie\s*=/.test(c), "the sign-in code must not write cookies");
      assert.ok(text(join(out, "giris", "index.html")).includes("<html"), "giris/index.html is not a page");
    });
  }

  t("ships the runtime config with same-origin defaults", () => {
    assert.deepEqual(JSON.parse(text(join(out, "runtime-config.json"))), { api_base: "", api_port: null });
  });

  t("the app code loads /runtime-config.json", () => {
    const chunks = files.filter((p) => rel(p).startsWith("_next/static/") && p.endsWith(".js"));
    assert.ok(chunks.some((p) => text(p).includes("/runtime-config.json")), "no chunk fetches the runtime config");
  });

  t("contains no absolute host", () => {
    const bad = [];
    for (const p of files.filter((f) => TEXT_EXT.has(extname(f)))) {
      const body = text(p);
      for (const m of body.matchAll(/\b(?:https?|wss?):\/\/([A-Za-z0-9.-]+|\[[0-9a-fA-F:]+\])(:\d+)?/g)) {
        const [, host, port] = m;
        const textOnly = !port && (TEXT_ONLY_HOSTS.has(host.toLowerCase()) || /^[a-z]$/.test(host));
        if (!textOnly) bad.push(`${rel(p)}: ${m[0]}`);
      }
      // Addresses without a scheme: a loopback name or a dotted IPv4 address followed by a port.
      for (const m of body.matchAll(/\blocalhost:\d{2,5}\b|\b\d{1,3}(?:\.\d{1,3}){3}:\d{2,5}\b/g)) bad.push(`${rel(p)}: ${m[0]}`);
    }
    assert.deepEqual([...new Set(bad)], [], "the build must not know where it will be served");
  });

  t("csp.json allows every inline script and style, and nothing else", () => {
    const csp = JSON.parse(text(join(out, "csp.json")));
    const need = { "script-src": new Set(), "style-src": new Set() };
    for (const p of files.filter((f) => f.endsWith(".html"))) {
      const found = inline(text(p));
      for (const k of Object.keys(need)) for (const h of found[k]) need[k].add(h);
    }
    assert.ok(need["script-src"].size > 0, "expected the framework's inline bootstrap scripts");
    for (const k of Object.keys(need)) assert.deepEqual(csp[k], [...need[k]].sort(), k);
  });
}
