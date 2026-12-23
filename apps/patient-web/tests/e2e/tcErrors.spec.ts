import { mkdirSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Route } from "@playwright/test";
import { tr } from "../../src/i18n/tr";
import { FixtureApi } from "./fixtureApi";

/**
 * The T.C. entry's error states and the microphone's (on-site report, items 1 and 2), and the glass +
 * squircle primitives of the buttons and pop-ups: each state is seen (a title, what to do, its actions), says
 * no raw code, keeps the typed number masked where it is kept, passes axe, and is drawn by the primitives, at
 * a phone (360×640), a tablet (768×1024) and a landscape kiosk (1280×800). Screenshots at scale 2 go to
 * TCERR_SHOTS_DIR when it is set.
 */
const SIZES = [
  { name: "phone", width: 360, height: 640 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "kiosk", width: 1280, height: 800 },
] as const;
type Size = (typeof SIZES)[number];
const DIR = process.env.TCERR_SHOTS_DIR;
test.use({
  launchOptions: {
    args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
  },
});
// A loaded CI host is slow to open a fresh context per state.
test.describe.configure({ timeout: 180_000 });
if (DIR) mkdirSync(DIR, { recursive: true });
const e = tr.boothErrors.tc;
const m = tr.boothErrors.mic;
const RAW = /tc_invalid|lookup_|rate_limited|previsit|choice_unknown|department_unavailable|http_\d|internal_error|\b(401|404|410|422|429|500|4403|4502)\b|mic_|stt_/;
const VALID = "10000000146";
const ONE = (age = 47, name = "Deneme Hasta") => ({
  lookup_id: "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c",
  expires_at: "2026-12-19T09:40:00+03:00",
  appointments: [
    {
      choice_id: "c1",
      display_name: name,
      sex: "F",
      age_years: age,
      department: "Kardiyoloji",
      doctor: "Dr. Deneme Hekim",
      date: "2026-12-19",
      time: "10:30",
      existing: null,
    },
  ],
});
const fail =
  (status: number, code: string, headers: Record<string, string> = {}) =>
  (r: Route) =>
    r.fulfill({
      status,
      contentType: "application/json",
      headers,
      body: JSON.stringify({
        error: {
          code,
          message_tr: "Ham sunucu metni",
          retryable: status >= 500,
          // The admin panel's reference code ("Kiosk hataları"); a no-result answer carries none.
          ...(code === "lookup_no_result" || code === "tc_invalid" ? {} : { reference: "B-7K3Q" }),
        },
      }),
    });
const ok = (body: unknown) => (r: Route) =>
  r.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify(body),
  });

/** The page of each test at one size (Playwright's own fixture, so a failed test never leaks a context). */
const at = (size: Size) => ({
  viewport: { width: size.width, height: size.height },
  deviceScaleFactor: 2,
  hasTouch: true,
});

async function shot(page: Page, name: string) {
  await page.waitForTimeout(450);
  if (DIR) await page.screenshot({ path: `${DIR}/${name}.png` });
}

async function axe(page: Page, what: string) {
  await page.waitForTimeout(400);
  const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(
    r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`),
    `axe on ${what}`,
  ).toEqual([]);
}

/** The state card is drawn by the primitives, fully on screen, readable, its buttons 48 px or more. */
async function expectNotice(page: Page, sel: string, title: string) {
  const card = page.locator(sel);
  await expect(card).toBeVisible({ timeout: 30_000 });
  await expect(card).toHaveAttribute("data-ui", "glass-notice");
  await expect(card.locator(".gl-notice__title")).toHaveText(title);
  expect(await card.innerText()).not.toMatch(RAW);
  const box = (await card.boundingBox())!;
  const vp = page.viewportSize()!;
  expect(box.width).toBeGreaterThan(200);
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(vp.width + 0.5);
  const look = await card.evaluate((el) => {
    // The glass the card sits on: its own surface, or the stage's tray it took over (no glass on glass).
    const cs = getComputedStyle(el.closest(".gl-surface, .sg-dock") ?? el);
    const btns = [...el.querySelectorAll("button")].map((b) => {
      const r = b.getBoundingClientRect();
      return {
        w: r.width,
        h: r.height,
        ui: b.getAttribute("data-ui"),
        shape: getComputedStyle(b).getPropertyValue("corner-shape"),
      };
    });
    return {
      shape: cs.getPropertyValue("corner-shape"),
      filter: cs.backdropFilter,
      opacity: Number(cs.opacity),
      btns,
    };
  });
  expect(look.shape).toContain("superellipse(1.6)");
  expect(look.filter).toContain("blur");
  for (const b of look.btns) {
    expect(b.ui).toBe("glass-button");
    expect(b.h).toBeGreaterThanOrEqual(48);
    expect(b.w).toBeGreaterThanOrEqual(48);
    expect(b.shape).toContain("superellipse(1.6)");
  }
}

/**
 * Owner decision 168: a failure the patient cannot fix is one calm screen: the two signed lines, the code in
 * small text, one large "Başa dön" (no staff call), nothing raw; "Başa dön" goes back to an empty number.
 */
async function expectHalt(page: Page, reference: string) {
  const h = tr.boothErrors.halt;
  await expect(page.locator(".sg-line")).toHaveText(h.title, { timeout: 30_000 });
  await expect(page.locator(".sg-halt__body")).toHaveText(h.body);
  await expect(page.locator(".sg-halt__code")).toHaveText(h.code(reference), { timeout: 15_000 });
  const home = page.locator('.sg-dock[data-d="halt"] .sg-key--pri');
  await expect(home).toHaveText(h.home);
  const box = (await home.boundingBox())!;
  expect(box.height).toBeGreaterThanOrEqual(56);
  expect(await page.locator(".sg-dock button").count()).toBe(1);
  const text = await page.locator("body").innerText();
  expect(text).not.toMatch(RAW);
  expect(text).not.toMatch(/deneme|saniye|görevli çağır/i);
}
async function goHome(page: Page) {
  await page.locator('.sg-dock[data-d="halt"] .sg-key--pri').click();
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible();
  await expect(page.locator(".sg-tc")).toHaveAttribute("aria-label", /0\/11/);
}

async function openTc(page: Page, lookup: (r: Route) => unknown, start?: (r: Route) => unknown) {
  await new FixtureApi({ presentation: {} }).install(page);
  await page.route("**/api/v1/booth/errors", (r) => r.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({ reference: "B-AB12" }) }));
  await page.route("**/api/v1/booth/lookup", (r) => lookup(r));
  if (start) await page.route("**/api/v1/booth/sessions", (r) => start(r));
  await page.goto("/");
  await expect(page.locator('.sg-dock[data-d="keypad"]')).toBeVisible({
    timeout: 60_000,
  });
}
async function key(page: Page, digits: string, go = true) {
  const pad = page.locator('.sg-dock[data-d="keypad"]');
  for (const d of digits) await pad.getByRole("button", { name: d, exact: true }).click();
  if (go) await pad.locator(".sg-key--pri").click();
}

const LOOKUP_CASES: {
  name: string;
  digits: string;
  route: (r: Route) => unknown;
  title: string;
  kept: boolean;
  /** Decision 168: the calm screen, with this reference code. */
  halt?: string;
}[] = [
  {
    name: "short",
    digits: "1000000014",
    route: ok(ONE()),
    title: e.short.title,
    kept: false,
  },
  {
    name: "checksum-local",
    digits: "12345678901",
    route: ok(ONE()),
    title: e.checksum.title,
    kept: true,
  },
  {
    name: "checksum-api",
    digits: VALID,
    route: fail(422, "tc_invalid"),
    title: e.checksum.title,
    kept: true,
  },
  {
    name: "not-found",
    digits: VALID,
    route: fail(404, "lookup_no_result"),
    title: e.notFound.title,
    kept: true,
  },
  {
    name: "rate-limited",
    digits: VALID,
    route: fail(429, "lookup_rate_limited", { "Retry-After": "30" }),
    title: e.rateLimited.title,
    kept: true,
    halt: "B-7K3Q",
  },
  {
    name: "network",
    digits: VALID,
    route: (r) => r.abort("connectionrefused"),
    title: e.network.title,
    kept: true,
    halt: "B-AB12",
  },
  {
    name: "server",
    digits: VALID,
    route: fail(500, "internal_error"),
    title: e.server.title,
    kept: true,
    halt: "B-7K3Q",
  },
  {
    name: "kiosk",
    digits: VALID,
    route: fail(401, "unauthorized"),
    title: e.kiosk.title,
    kept: false,
    halt: "B-7K3Q",
  },
];
const START_CASES = [
  {
    name: "expired",
    status: 410,
    code: "lookup_expired",
    title: e.expired.title,
    halt: false,
  },
  {
    name: "other-department",
    status: 422,
    code: "department_unavailable",
    title: e.department.title,
    halt: true,
  },
  {
    name: "busy-elsewhere",
    status: 409,
    code: "previsit_busy",
    title: e.elsewhere.title,
    halt: true,
  },
  {
    name: "start-failed",
    status: 500,
    code: "internal_error",
    title: e.startFailed.title,
    halt: true,
  },
] as const;

for (const size of SIZES) {
  test.describe(`T.C. error states, ${size.name}`, () => {
    test.use(at(size));
    for (const c of LOOKUP_CASES) {
      test(`${c.name}`, async ({ page }) => {
        let lookups = 0;
        await openTc(page, (r) => {
          lookups += 1;
          return c.route(r);
        });
        await key(page, c.digits);
        if (c.halt) {
          await expectHalt(page, c.halt);
          await shot(page, `${size.name}-tc-${c.name}`);
          await axe(page, `${c.name} (${size.name})`);
          await goHome(page);
          return;
        }
        await expectNotice(page, ".sg-tcerr", c.title);
        // A wrong length or check digit is said at once: no lookup was spent on it.
        if (c.name === "short" || c.name === "checksum-local") expect(lookups).toBe(0);
        const tc = page.locator(".sg-tc");
        if (c.kept) {
          await expect(tc).toHaveAttribute("aria-label", /11\/11/);
          await expect(tc).toHaveText(c.digits.slice(-2));
        } else if (c.name !== "short") await expect(tc).toHaveAttribute("aria-label", /0\/11/);
        await shot(page, `${size.name}-tc-${c.name}`);
        await axe(page, `${c.name} (${size.name})`);
      });
    }

    for (const c of START_CASES) {
      test(`session start: ${c.name}`, async ({ page }) => {
        await openTc(page, ok(ONE()), fail(c.status, c.code));
        await key(page, VALID);
        await page.locator(".sg-dock .sg-key--pri").click();
        if (c.halt) {
          await expectHalt(page, "B-7K3Q");
          await shot(page, `${size.name}-tc-${c.name}`);
          await axe(page, `${c.name} (${size.name})`);
          await goHome(page);
          return;
        }
        await expectNotice(page, ".sg-tcerr", c.title);
        await shot(page, `${size.name}-tc-${c.name}`);
        await axe(page, `${c.name} (${size.name})`);
      });
    }

    test("a child's appointment: the verification speaks to the parent", async ({ page }) => {
      await openTc(page, ok(ONE(7, "Deneme Çocuk")));
      await key(page, VALID);
      await expect(page.locator(".sg-line")).toHaveText(e.childFound);
      await expect(page.locator(".sg-dock .sg-key--pri")).toHaveText(e.childMine);
      await expect(page.locator(".sg-alt")).toHaveText(e.childNotMine);
      await shot(page, `${size.name}-tc-child`);
      await axe(page, `child (${size.name})`);
    });

    test("correcting a refused number: 'Numarayı düzelt' keeps it, one key fixes it, the lookup goes again", async ({ page }) => {
      const sent: string[] = [];
      await openTc(page, (r) => {
        sent.push(JSON.parse(r.request().postData() ?? "{}").tc);
        return sent.length === 1 ? fail(404, "lookup_no_result")(r) : ok(ONE())(r);
      });
      await key(page, "10000000147");
      // A wrong check digit is caught before the lookup; the last key is corrected.
      await expectNotice(page, ".sg-tcerr", e.checksum.title);
      await page.locator('.sg-tcerr [data-action="fix"]').click();
      await expect(page.locator(".sg-tcerr")).toHaveCount(0);
      await page.getByRole("button", { name: tr.stage.onboarding.erase }).click();
      await key(page, "6");
      await expectNotice(page, ".sg-tcerr", e.notFound.title);
      await page.locator('.sg-tcerr [data-action="retry"]').click();
      await expect(page.locator(".sg-line")).toHaveText(tr.stage.onboarding.found, { timeout: 30_000 });
      expect(sent).toEqual([VALID, VALID]);
    });
  });
}

/** The microphone's faults in a voice session, each with typing offered. */
const MIC_CASES: {
  name: string;
  fault: string;
  init?: string;
  ws?: "close4403" | "error";
  title: string;
  retry: boolean;
}[] = [
  {
    name: "denied",
    fault: "denied",
    init: "NotAllowedError",
    title: m.denied.title,
    retry: false,
  },
  {
    name: "no-device",
    fault: "no_device",
    init: "NotFoundError",
    title: m.noDevice.title,
    retry: false,
  },
  {
    name: "busy",
    fault: "busy",
    init: "NotReadableError",
    title: m.busy.title,
    retry: true,
  },
  {
    name: "consent",
    fault: "consent",
    ws: "close4403",
    title: m.consent.title,
    retry: false,
  },
  {
    name: "relay",
    fault: "relay",
    ws: "error",
    title: m.relay.title,
    retry: true,
  },
];
const VOICE_CONSENTS = ["health_data_processing", "ai_processing_cross_border", "voice_recording"];

async function openVoice(page: Page, c: { init?: string; ws?: string; silent?: boolean }) {
  await new FixtureApi({
    resumeAt: "question_1",
    presentation: { host: { intro_lines: [] } },
  }).install(page);
  await page.addInitScript((consents) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(consents)), VOICE_CONSENTS);
  if (c.init)
    await page.addInitScript((name) => {
      navigator.mediaDevices.getUserMedia = async () => {
        throw new DOMException("refused", name);
      };
    }, c.init);
  if (c.silent)
    await page.addInitScript(() => {
      navigator.mediaDevices.getUserMedia = async () => new AudioContext().createMediaStreamDestination().stream;
    });
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => {
    if (c.ws === "close4403") void ws.close({ code: 4403, reason: "" });
    else if (c.ws === "error")
      ws.send(
        JSON.stringify({
          type: "error",
          code: "stt_unavailable",
          stt_run_id: null,
        }),
      );
  });
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible({ timeout: 60_000 });
}

for (const size of SIZES) {
  test.describe(`microphone error states, ${size.name}`, () => {
    test.use({ ...at(size), permissions: ["microphone"] });
    for (const c of MIC_CASES) {
      test(`${c.name}`, async ({ page }) => {
        await openVoice(page, c);
        await expectNotice(page, ".sg-micerr", c.title);
        await expect(page.locator(".sg-micerr")).toHaveAttribute("data-fault", c.fault);
        await expect(page.locator(".sg-micerr")).toHaveAttribute("data-trace", /^[0-9a-f]{8}$/);
        await expect(page.locator('.sg-micerr [data-action="retry"]')).toHaveCount(c.retry ? 1 : 0);
        await shot(page, `${size.name}-mic-${c.name}`);
        await axe(page, `mic ${c.name} (${size.name})`);
        // Typing is always offered and opens the typing tray.
        await page.locator('.sg-micerr [data-action="type"]').click();
        await expect(page.locator('.sg-dock[data-d="type"]')).toBeVisible();
      });
    }
  });
}

test.describe("microphone: no speech", () => {
  test.use({ ...at(SIZES[2]), permissions: ["microphone"] });
  // Its notice is signed (owner decision 166): it comes up once the booth has heard no voice for 15 s.
  test("no speech for a while says so, and offers typing (kiosk)", async ({ page }) => {
    await openVoice(page, { silent: true });
    await expectNotice(page, ".sg-micerr", m.noSpeech.title);
    await expect(page.locator(".sg-micerr")).toHaveAttribute("role", "status");
    await expect(page.locator(".sg-micerr")).toHaveAttribute("data-fault", "no_speech");
    await expect(page.locator(".sg-micerr")).toContainText(m.noSpeech.body);
    await shot(page, "kiosk-mic-no-speech");
    await axe(page, "mic no speech (kiosk)");
    await page.locator('.sg-micerr [data-action="type"]').click();
    await expect(page.locator('.sg-dock[data-d="type"]')).toBeVisible();
  });
});

/** Buttons and pop-ups use the primitives: the report sheet and its buttons, the keys, at every size. */
for (const size of SIZES) {
  test.describe(`primitives, ${size.name}`, () => {
    test.use(at(size));
    test(`the report sheet and the stage's buttons are glass squircles, ${size.name}`, async ({ page }) => {
      await new FixtureApi({
        resumeAt: "department",
        presentation: { reports: { enabled: true } },
        collected: true,
      }).install(page);
      await page.addInitScript(() => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"])));
      await page.goto("/");
      await expect(page.locator(".sg-dock .sg-key--pri").first()).toBeVisible({
        timeout: 60_000,
      });
      const keyShape = await page
        .locator(".sg-dock .sg-key--pri")
        .first()
        .evaluate((el) => getComputedStyle(el).getPropertyValue("corner-shape"));
      expect(keyShape).toContain("superellipse(1.6)");
      await page.locator(".sg-flag button").click();
      const dlg = page.locator("dialog[open]");
      await expect(dlg).toBeVisible();
      await expect(dlg).toHaveAttribute("data-ui", "glass-dialog");
      const look = await dlg.evaluate((el) => {
        const cs = getComputedStyle(el);
        const back = getComputedStyle(el, "::backdrop");
        const btns = [...el.querySelectorAll("button")].map((b) => ({
          h: b.getBoundingClientRect().height,
          shape: getComputedStyle(b).getPropertyValue("corner-shape"),
          r: getComputedStyle(b).borderTopLeftRadius,
        }));
        return {
          shape: cs.getPropertyValue("corner-shape"),
          radius: parseFloat(cs.borderTopLeftRadius),
          filter: cs.backdropFilter,
          backdrop: back.backdropFilter,
          btns,
        };
      });
      expect(look.shape).toContain("superellipse(1.6)");
      expect(look.radius).toBeGreaterThanOrEqual(24);
      expect(look.filter).toContain("blur");
      expect(look.backdrop).toBe("none");
      for (const b of look.btns) {
        expect(b.h).toBeGreaterThanOrEqual(48);
        expect(b.shape).toContain("superellipse(1.6)");
      }
      await shot(page, `${size.name}-report-sheet`);
      await axe(page, `report sheet (${size.name})`);
    });
  });
}
