import { expect, test, type Locator, type Page } from "@playwright/test";
import { FixtureApi } from "./fixtureApi";

/**
 * RB-31, "the square around the circle": pixel proof that every round control of the conversation is a
 * clean circle in every state. For each control the screenshot is sampled at the four corners of its box:
 *  - the corners look the same with the control and without it (nothing square is painted on the control's
 *    own box: no rectangular background, border or frosted backdrop);
 *  - with keyboard focus the corners of the focus ring's box are untouched (the ring is round, not a
 *    rectangle), while the ring itself is visibly there above the control.
 * Runs in Chromium always and in WebKit with E2E_WEBKIT=1 (see playwright.config.ts), in normal and in
 * forced colours.
 */

// A fake microphone exists in Chromium only; elsewhere the listening state is left out.
test.use({
  launchOptions: async ({ browserName }, provide) => {
    await provide(browserName === "chromium" ? { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } : {});
  },
  permissions: async ({ browserName }, provide) => {
    await provide(browserName === "chromium" ? ["microphone"] : []);
  },
});

type Rgb = [number, number, number];
type Point = { x: number; y: number };

/** Colour distance two pixels may have and still count as the same (gradients, colour management). */
const SAME = 6;
/** How far the focus ring reaches outside the control, and how much a ring pixel must differ from rest. */
const RING = 6;
const VISIBLE = 40;

const dist = (a: Rgb, b: Rgb) => Math.max(Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1]), Math.abs(a[2] - b[2]));

/** Reads pixels of the page as painted (a screenshot decoded on a blank page of the same browser). */
async function sample(page: Page, points: Point[]): Promise<Rgb[]> {
  const png = (await page.screenshot({ animations: "disabled", caret: "hide" })).toString("base64");
  const decoder = await page.context().newPage();
  try {
    return await decoder.evaluate(
      async ({ png, points }) => {
        const blob = await (await fetch(`data:image/png;base64,${png}`)).blob();
        const bitmap = await createImageBitmap(blob);
        const canvas = document.createElement("canvas");
        canvas.width = bitmap.width;
        canvas.height = bitmap.height;
        const ctx = canvas.getContext("2d")!;
        ctx.drawImage(bitmap, 0, 0);
        return points.map(({ x, y }) => {
          const d = ctx.getImageData(Math.round(x), Math.round(y), 1, 1).data;
          return [d[0], d[1], d[2]] as [number, number, number];
        });
      },
      { png, points },
    );
  } finally {
    await decoder.close();
  }
}

/** The pixels just inside the four corners of a box grown by `grow`. */
function corners(box: { x: number; y: number; width: number; height: number }, grow: number): Point[] {
  const l = box.x - grow + 1;
  const t = box.y - grow + 1;
  const r = box.x + box.width + grow - 2;
  const b = box.y + box.height + grow - 2;
  return [
    { x: l, y: t },
    { x: r, y: t },
    { x: l, y: b },
    { x: r, y: b },
  ];
}

async function boxOf(control: Locator) {
  await expect(control).toBeVisible();
  // Entrance and press animations are over before a pixel is read.
  await control.evaluate((el) => Promise.all(el.getAnimations().map((a) => a.finished.catch(() => undefined))));
  const box = await control.boundingBox();
  expect(box).not.toBeNull();
  expect(Math.abs(box!.width - box!.height), "a round control is as wide as it is tall").toBeLessThanOrEqual(1);
  return box!;
}

/**
 * Nothing square is painted on the control's own box: each corner of the box looks the same with the control
 * there and with it made fully transparent (opacity keeps focus and layout as they are).
 */
async function expectCleanCircle(page: Page, control: Locator, state: string) {
  const box = await boxOf(control);
  const points = corners(box, 0);
  const shown = await sample(page, points);
  await control.evaluate((el: HTMLElement) => {
    el.style.transition = "none";
    el.style.opacity = "0";
  });
  const gone = await sample(page, points);
  await control.evaluate((el: HTMLElement) => {
    el.style.opacity = "";
    el.style.transition = "";
  });
  points.forEach((_, i) => {
    expect(dist(shown[i]!, gone[i]!), `${state}: corner ${i} of the control's box is painted (${shown[i]} with the control, ${gone[i]} without)`).toBeLessThanOrEqual(SAME);
  });
}

/** Keyboard focus: a visible ring that is round (its box's corners stay as they were at rest). */
async function expectRoundFocusRing(page: Page, control: Locator, name: string) {
  const box = await boxOf(control);
  const ringCorners = corners(box, RING);
  const ringTop = { x: box.x + box.width / 2, y: box.y - RING + 1.5 };
  // A key press first: after a pointer press WebKit gives scripted focus the keyboard ring only once a key was used.
  await page.keyboard.press("Tab");
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  const rest = await sample(page, [...ringCorners, ringTop]);
  await control.focus();
  await expect(control).toBeFocused();
  expect(await control.evaluate((el) => el.matches(":focus-visible")), `${name}: keyboard-style focus`).toBe(true);
  const focused = await sample(page, [...ringCorners, ringTop]);
  ringCorners.forEach((_, i) => {
    expect(dist(rest[i]!, focused[i]!), `${name}: corner ${i} of the focus ring's box changed with focus (a square ring)`).toBeLessThanOrEqual(SAME);
  });
  expect(dist(rest[4]!, focused[4]!), `${name}: the focus ring is visible above the control`).toBeGreaterThan(VISIBLE);
  await expectCleanCircle(page, control, `${name}, keyboard focus`);
}

async function openQuestion(page: Page) {
  const api = new FixtureApi({ resumeAt: "question_1" });
  await api.install(page);
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border", "voice_recording"]));
  });
  // A speech socket that stays open (nothing is recognised): the recording capsule stays up.
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, () => undefined);
  await page.goto("/");
  await expect(page.locator(".chatx-answers").first()).toBeVisible();
}

/** Listening: the capsule's cancel and its larger confirm (the record control while it records). */
async function listening(page: Page) {
  await page.getByRole("button", { name: "Konuşarak cevap ver" }).press("Enter");
  const cancel = page.getByRole("button", { name: "Kaydı iptal et" });
  const stop = page.locator(".chatx-capsule__stop");
  await expect(cancel).toBeVisible();
  // The live level ring is round art outside the button's box: taken away so only the button is judged. By a
  // style rule, not on the element: the ring is mounted only once the microphone is really listening. A
  // constructed sheet: the page's content security policy refuses an injected <style>.
  await page.evaluate(() => {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(".pw-mic__level { display: none !important; }");
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
  });
  await expectCleanCircle(page, stop, "record control, listening");
  await expectRoundFocusRing(page, stop, "record control");
  await expectCleanCircle(page, cancel, "cancel, listening");
  await expectRoundFocusRing(page, cancel, "cancel");
  await cancel.click();
}

for (const forced of [false, true]) {
  const mode = forced ? "forced colours" : "normal colours";

  test(`round controls are clean circles at rest, with keyboard focus, pressed and while listening (${mode})`, async ({ page, browserName }) => {
    if (forced) await page.emulateMedia({ forcedColors: "active" });
    await openQuestion(page);

    // The voice control (microphone) and the "+" beside the text box.
    const mic = page.getByRole("button", { name: "Konuşarak cevap ver" });
    const plus = page.getByRole("button", { name: "Diğer seçenekler" });
    for (const [name, control] of [
      ["microphone", mic],
      ["plus", plus],
    ] as const) {
      await expectCleanCircle(page, control, `${name}, rest`);
      await expectRoundFocusRing(page, control, name);
    }

    // Pressed: the pointer is down on the microphone.
    await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
    const micBox = await boxOf(mic);
    await page.mouse.move(micBox.x + micBox.width / 2, micBox.y + micBox.height / 2);
    await page.mouse.down();
    await expectCleanCircle(page, mic, "microphone, pressed");
    // Released away from the button: nothing is started by this press.
    await page.mouse.move(8, 400);
    await page.mouse.up();

    // Listening: the capsule's cancel and its larger confirm (the record control while it records).
    if (browserName === "chromium") await listening(page);

    // Scrolled back: the round "newest message" button floats above the composer.
    await page.locator(".pw-chat__log").evaluate((el) => {
      const pad = document.createElement("li");
      pad.style.height = "1600px";
      el.querySelector(".pw-chat__msgs")?.prepend(pad);
      el.scrollTop = 0;
      el.dispatchEvent(new Event("scroll"));
    });
    const latest = page.getByRole("button", { name: "En yeni mesaja git" });
    await expectCleanCircle(page, latest, "newest message, rest");
    await expectRoundFocusRing(page, latest, "newest message");
  });
}
