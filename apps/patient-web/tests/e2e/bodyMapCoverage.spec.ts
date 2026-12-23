import { appendFileSync } from "node:fs";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { FixtureApi, type Lang } from "./fixtureApi";

/**
 * Owner decision 135: the body map's hit proof in the booth (ported from the prototype's coverage tool). Every view,
 * Turkish and Arabic, phone and kiosk, every region offered:
 * 1) coverage: on a dense grid over the map, every point inside the visible, tappable drawing and every point
 *    outside it within 24 px of its edge reaches the map (no control or word covers it) and resolves to a region or
 *    a part to zoom into through the same hit test the pointer uses: 100 %;
 * 2) target size (phone): for every target of a view, the largest square of screen points (a 2 px grid) that all
 *    resolve to it (inside + halo) is at least 56 px;
 * 3) real taps: random points tapped with the pointer pick (or zoom into) what the hit test says.
 * BM_COVERAGE_LOG=<file>: the numbers are appended to it.
 */
test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });

const SIZES = { phone: [390, 844, 4], kiosk: [1080, 1920, 8] } as const;
const MIN = 56;
type V = [string, string, string?];
const VIEWS: V[] = [];
for (const v of ["whole", "head", "chest", "abd"]) for (const f of ["front", "back"]) VIEWS.push([v, f]);
for (const v of ["arm", "leg"]) for (const f of ["front", "back"]) for (const s of ["sag", "sol"]) VIEWS.push([v, f, s]);
for (const f of ["hpalm", "hback"]) for (const s of ["sag", "sol"]) VIEWS.push(["hand", f, s]);
for (const f of ["ftop", "fsole", "fmed", "flat"]) for (const s of ["sag", "sol"]) VIEWS.push(["foot", f, s]);
const vname = ([v, f, s]: V) => `${v}-${f}${s ? "-" + s : ""}`;
/** BM_VIEW=<part of a view name>: only those views (while tuning). */
const ONLY = process.env.BM_VIEW;
if (ONLY) VIEWS.splice(0, VIEWS.length, ...VIEWS.filter((v) => vname(v).includes(ONLY)));

async function open(browser: Browser, size: keyof typeof SIZES, lang: Lang, area = "all") {
  const [width, height] = SIZES[size];
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1, hasTouch: true, locale: "tr-TR", serviceWorkers: "block" });
  const page = await ctx.newPage();
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true, language: lang, localise: area as "all" });
  await api.install(page);
  await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
  await page.goto("/");
  await expect(page.locator(".sg-dock .bm-map")).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(1500);
  return page;
}
const setView = (page: Page, [view, face, side]: V) =>
  page.evaluate(
    ([view, face, side]) => {
      const mv = (window as unknown as { __bodyMap: { go: (s: object, o: object) => void } }).__bodyMap;
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Shift" })); // the booth's idle timer: a patient is here
      mv.go({ view, face, side: side ?? "sag" }, { instant: true });
    },
    [view, face, side] as const,
  );

/** The proof for the current view, in the page. */
const prove = (page: Page, step: number, sizes: boolean) =>
  page.evaluate(
    ({ step, sizes }) => {
      type Hit = { code: string | null; zoom: string | null } | null;
      const mv = (window as unknown as { __bodyMap: { hitAt: (x: number, y: number) => Hit; inside: (x: number, y: number) => boolean; boundary: () => [number, number][] } }).__bodyMap;
      const zone = document.querySelector(".sg-dock .bm-zone")!;
      const svg = zone.querySelector(".bm-map")!;
      const R = svg.getBoundingClientRect();
      const B = mv.boundary();
      const G = new Map<string, [number, number][]>();
      for (const [x, y] of B) {
        const k = Math.floor(x / 20) + "," + Math.floor(y / 20);
        const l = G.get(k);
        if (l) l.push([x, y]);
        else G.set(k, [[x, y]]);
      }
      const near = (x: number, y: number) => {
        let d = 1e9;
        const cx = Math.floor(x / 20);
        const cy = Math.floor(y / 20);
        for (let i = cx - 2; i <= cx + 2; i++)
          for (let j = cy - 2; j <= cy + 2; j++) for (const [bx, by] of G.get(i + "," + j) ?? []) d = Math.min(d, (bx - x) ** 2 + (by - y) ** 2);
        return Math.sqrt(d);
      };
      const id = (h: Hit) => (h ? (h.code ?? (h.zoom ? "zoom:" + h.zoom : null)) : null);
      const reaches = (x: number, y: number) => {
        const el = document.elementFromPoint(x, y);
        return !!el && zone.contains(el) && !el.closest(".bm-bar, .bm-pick");
      };
      const c: Record<"in" | "h24", [number, number]> = { in: [0, 0], h24: [0, 0] };
      const miss: [number, number, string, string][] = [];
      for (let y = R.top - 40; y <= R.bottom + 40; y += step)
        for (let x = R.left - 40; x <= R.right + 40; x += step) {
          if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) continue;
          const kind = mv.inside(x, y) ? "in" : near(x, y) <= 24 ? "h24" : null;
          if (!kind) continue;
          c[kind][0]++;
          const el = document.elementFromPoint(x, y);
          if (reaches(x, y) && id(mv.hitAt(x, y))) c[kind][1]++;
          else if (miss.length < 6) miss.push([Math.round(x), Math.round(y), kind, el ? el.tagName + "." + String((el as HTMLElement).className?.toString?.() ?? "") : "none"]);
        }
      let sq: Record<string, number> | null = null;
      if (sizes) {
        const s2 = 2;
        const x0 = Math.floor(R.left);
        const y0 = Math.floor(R.top);
        const nx = Math.floor(R.width / s2);
        const ny = Math.floor(R.height / s2);
        const lab: (string | null)[] = new Array(nx * ny);
        const dp = new Int32Array(nx * ny);
        const best: Record<string, number> = {};
        for (let j = 0; j < ny; j++)
          for (let i = 0; i < nx; i++) {
            const x = x0 + i * s2 + 1;
            const y = y0 + j * s2 + 1;
            lab[j * nx + i] = reaches(x, y) ? id(mv.hitAt(x, y)) : null;
          }
        for (let j = 0; j < ny; j++)
          for (let i = 0; i < nx; i++) {
            const k = j * nx + i;
            const L = lab[k];
            if (!L) continue;
            dp[k] = i && j && lab[k - 1] === L && lab[k - nx] === L && lab[k - nx - 1] === L ? 1 + Math.min(dp[k - 1]!, dp[k - nx]!, dp[k - nx - 1]!) : 1;
            best[L] = Math.max(best[L] ?? 0, dp[k]! * s2);
          }
        sq = best;
      }
      return { c, miss, sq };
    },
    { step, sizes },
  );

const log: string[] = [];
const total: Record<"in" | "h24", [number, number]> = { in: [0, 0], h24: [0, 0] };
let smallest: [string, number] = ["", 1e9];

for (const size of ["phone", "kiosk"] as const)
  for (const lang of ["tr", "ar"] as const)
    test(`every point inside the drawing and within 24 px of it hits a region, ${size}, ${lang}${size === "phone" ? "; every target is at least 56 px" : ""}`, async ({ browser }) => {
      test.setTimeout(1_500_000);
      const page = await open(browser, size, lang);
      const fails: string[] = [];
      for (const V of VIEWS) {
        await setView(page, V);
        await page.waitForTimeout(60);
        const r = await prove(page, SIZES[size][2], size === "phone");
        for (const k of ["in", "h24"] as const) {
          total[k][0] += r.c[k][0];
          total[k][1] += r.c[k][1];
        }
        const pct = (a: number[]) => (100 * a[1]!) / Math.max(1, a[0]!);
        log.push(`${size} ${lang} ${vname(V).padEnd(16)} in=${r.c.in[1]}/${r.c.in[0]} h24=${r.c.h24[1]}/${r.c.h24[0]}${r.miss.length ? " MISS " + JSON.stringify(r.miss) : ""}`);
        if (pct(r.c.in) < 100 || pct(r.c.h24) < 100) fails.push(`${vname(V)} ${JSON.stringify(r.c)} misses ${JSON.stringify(r.miss)}`);
        if (r.sq) {
          const small = Object.entries(r.sq).sort((a, b) => a[1] - b[1]);
          const [code, px] = small[0] ?? ["", 1e9];
          if (px < smallest[1]) smallest = [`${lang} ${vname(V)} ${code}`, px];
          log.push(`  sizes: smallest ${code}=${px}px  ${small.slice(0, 4).map((e) => e.join("=")).join(" ")}`);
          for (const [c, p] of small) if (p < MIN) fails.push(`${vname(V)} ${c} is ${p} px`);
        }
      }
      await page.context().close();
      expect(fails).toEqual([]);
    });

test("real taps go where the hit test says (phone, tr)", async ({ browser }) => {
  test.setTimeout(900_000);
  const page = await open(browser, "phone", "tr");
  const bad: string[] = [];
  let n = 0;
  for (const V of VIEWS) {
    await setView(page, V);
    await page.waitForTimeout(150);
    const pts = await page.evaluate(() => {
      type Hit = { leaf: string; code: string | null; zoom: string | null } | null;
      const mv = (window as unknown as { __bodyMap: { hitAt: (x: number, y: number) => Hit } }).__bodyMap;
      const zone = document.querySelector(".sg-dock .bm-zone")!;
      const R = zone.getBoundingClientRect();
      const out: [number, number, string | null][] = [];
      let seed = 11;
      const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
      for (let k = 0; out.length < 10 && k < 20000; k++) {
        const x = R.left + rnd() * R.width;
        const y = R.top + rnd() * R.height;
        const h = mv.hitAt(x, y);
        const el = document.elementFromPoint(x, y);
        if (h && el && zone.contains(el) && !el.closest(".bm-bar")) out.push([x, y, h.code ?? h.zoom]);
      }
      return out;
    });
    for (const [x, y] of pts) {
      await setView(page, V);
      await page.waitForTimeout(120);
      // what the hit test says now (the camera as the patient sees it), then the real tap there
      const want = await page.evaluate(
        ([x, y]) => {
          const m = (window as unknown as { __bodyMap: { lastTap: unknown; hitAt: (x: number, y: number) => { code: string | null; zoom: string | null } | null } }).__bodyMap;
          m.lastTap = null;
          const h = m.hitAt(x, y);
          return h ? (h.code ?? h.zoom) : null;
        },
        [x, y] as const,
      );
      await page.mouse.click(x, y);
      const got = await page.evaluate(() => {
        const t = (window as unknown as { __bodyMap: { lastTap: { code: string | null; zoom: string | null } | null } }).__bodyMap.lastTap;
        return t ? (t.code ?? t.zoom) : null;
      });
      n++;
      if (got !== want) bad.push(`${vname(V)} (${Math.round(x)},${Math.round(y)}) ${want} → ${got}`);
    }
  }
  log.push(`CLICKS ${n - bad.length}/${n}`);
  await page.context().close();
  expect(bad).toEqual([]);
});

test.afterEach(() => {
  const pct = (a: number[]) => +((100 * a[1]!) / Math.max(1, a[0]!)).toFixed(3);
  if (!log.length) return;
  log.unshift(`TOTAL so far: inside ${pct(total.in)}% of ${total.in[0]} · halo ≤24px ${pct(total.h24)}% of ${total.h24[0]} · smallest target on the phone ${smallest[0]}=${smallest[1]}px`);
  if (process.env.BM_COVERAGE_LOG) appendFileSync(process.env.BM_COVERAGE_LOG, log.join("\n") + "\n");
  console.log(log[0]);
  log.length = 0;
});
