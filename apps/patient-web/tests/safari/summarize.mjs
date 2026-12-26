// Safari proof harness: folds the Playwright WebKit JSON report and the real-Safari findings into one
// findings.json (argv: OUT folder).
import { existsSync, readFileSync, writeFileSync } from "node:fs";

const OUT = process.argv[2] ?? "safari-out";
const read = (f) => (existsSync(f) ? JSON.parse(readFileSync(f, "utf8")) : null);
const safari = read(`${OUT}/findings-safari.json`);
const pw = read(`${OUT}/pw-webkit.json`);

const tests = [];
const walk = (suite, path = []) => {
  for (const s of suite.suites ?? []) walk(s, [...path, s.title]);
  for (const spec of suite.specs ?? [])
    for (const t of spec.tests ?? [])
      for (const r of t.results ?? [])
        tests.push({
          file: spec.file,
          title: [...path.slice(1), spec.title].join(" › "),
          status: r.status,
          ms: r.duration,
          error: r.error ? String(r.error.message ?? "").replace(/\u001b\[[0-9;]*m/g, "").split("\n").slice(0, 6).join(" | ") : null,
          location: r.error?.location ? `${r.error.location.file.split("/tests/")[1] ?? r.error.location.file}:${r.error.location.line}` : null,
          attachments: (r.attachments ?? []).filter((a) => a.path).map((a) => a.path.split("/test-results/")[1] ?? a.path),
        });
};
if (pw) for (const s of pw.suites ?? []) walk(s, [s.title]);

const out = {
  realSafari: safari
    ? { env: safari.env, fatal: safari.fatal ?? null, failed: safari.summary?.failed ?? [], consentProbe: safari.probes?.consentFocus ?? null, errors: safari.steps.flatMap((s) => (s.errors ?? []).map((e) => ({ step: `${s.walk}/${s.step}`, ...e }))), media: safari.steps.flatMap((s) => (s.media ?? []).filter((m) => /rejected|throw|error|stalled/.test(m.ev)).map((m) => ({ step: `${s.walk}/${s.step}`, ...m }))), consoleErrors: safari.steps.flatMap((s) => (s.logs ?? []).filter((l) => l.level === "error" || l.level === "warn").map((l) => ({ step: `${s.walk}/${s.step}`, ...l }))), layout: safari.steps.filter((s) => s.metrics?.sideways || s.metrics?.dock?.belowFold || (s.metrics?.offscreenX ?? []).length).map((s) => ({ step: `${s.walk}/${s.step}`, sideways: s.metrics.sideways, dock: s.metrics.dock, offscreenX: s.metrics.offscreenX })) }
    : null,
  pwWebkitMac: pw ? { stats: pw.stats, failed: tests.filter((t) => t.status !== "passed" && t.status !== "skipped"), passed: tests.filter((t) => t.status === "passed").map((t) => t.title) } : null,
};
writeFileSync(`${OUT}/findings.json`, JSON.stringify(out, null, 2));
console.log(JSON.stringify({ safariFailed: out.realSafari?.failed, safariErrors: out.realSafari?.errors?.length, pwStats: out.pwWebkitMac?.stats, pwFailed: out.pwWebkitMac?.failed.map((t) => t.title) }, null, 2));
