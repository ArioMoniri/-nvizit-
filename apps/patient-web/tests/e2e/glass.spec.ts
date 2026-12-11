import { expect, test, type Page } from "@playwright/test";
import { ar } from "../../src/i18n/ar";
import { FixtureApi } from "./fixtureApi";
import { designShot, expectNoAxeViolations } from "./helpers";

/**
 * Owner feedback round: the voice is interruptible and has an orb (barge-in on tap, typing, mic; the orb
 * itself stops it), the chat is liquid glass with squircles (RTL included), the end check reads everyday
 * yes/no locally, and a warming model shows a calm hold that ends by itself.
 */

test.use({
  launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] },
  permissions: ["microphone"],
});

const said = (page: Page, text: string | RegExp) => page.locator(".pw-bubble__text").filter({ hasText: text }).last();
const composer = (page: Page) => page.getByRole("textbox", { name: "Mesajınız" });

async function voiceConsent(page: Page) {
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "voice_recording"]));
  });
}

/**
 * A player that "speaks" until stopped: play() resolves and never ends (the clips are silent WAVs), and
 * every pause is counted, so a test sees the voice stop rather than run out.
 */
async function endlessPlayer(page: Page) {
  await page.addInitScript(() => {
    const w = window as unknown as { __media: { plays: number; pauses: number } };
    w.__media = { plays: 0, pauses: 0 };
    const pause = HTMLMediaElement.prototype.pause;
    HTMLMediaElement.prototype.play = function play() {
      w.__media.plays += 1;
      return Promise.resolve();
    };
    HTMLMediaElement.prototype.pause = function paused(this: HTMLMediaElement) {
      w.__media.pauses += 1;
      return pause.call(this);
    };
  });
}
const pauses = (page: Page) => page.evaluate(() => (window as unknown as { __media: { pauses: number } }).__media.pauses);

test("barge-in: the voice stops at once on a tap in the chat, on typing, on the mic and on the orb", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2", clips: true });
  await api.install(page);
  await voiceConsent(page);
  await endlessPlayer(page);
  // A speech socket that stays open (nothing is recognised): the recording capsule stays up.
  await page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, () => undefined);
  await page.goto("/");
  await expect(said(page, "Bugün kaç miligram aspirin aldınız?")).toBeVisible();
  const dock = page.locator(".pw-orbdock");
  const orbStop = page.getByRole("button", { name: "Konuşmayı durdur" });
  const replay = page.getByRole("button", { name: "Tekrar dinle" }).last();
  const speaking = async () => {
    await expect(dock).toHaveAttribute("data-state", "speaking");
    await expect(orbStop).toBeVisible();
    await expect(page.getByRole("button", { name: "Sesi durdur" })).toBeVisible();
  };
  const stopped = async (before: number) => {
    await expect(dock).not.toHaveAttribute("data-state", "speaking");
    await expect(orbStop).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Sesi durdur" })).toHaveCount(0);
    expect(await pauses(page)).toBeGreaterThan(before);
  };

  // The question is read aloud: the orb speaks and is a "stop" button; its state is announced politely.
  await speaking();
  await expect(dock.locator(".pw-orbdock__label")).toHaveAttribute("aria-live", "polite");
  await expect(dock.locator(".pw-orbdock__state")).toHaveText("Konuşuyorum");
  await expectNoAxeViolations(page, "Ses küresi: konuşuyor");

  // 1. A tap anywhere in the conversation (here: the empty log).
  let before = await pauses(page);
  await page.locator(".pw-chat__log").click({ position: { x: 24, y: 24 } });
  await stopped(before);

  // 2. Typing (keyboard only: no tap involved).
  await replay.click();
  await speaking();
  before = await pauses(page);
  await composer(page).focus();
  await page.keyboard.type("1");
  await stopped(before);
  await composer(page).fill("");

  // 3. The microphone (pressed from the keyboard, so it is the mic itself that stops the voice).
  await replay.click();
  await speaking();
  before = await pauses(page);
  await page.getByRole("button", { name: "Konuşarak cevap ver" }).focus();
  await page.keyboard.press("Enter");
  await stopped(before);
  await page.getByRole("button", { name: "Kaydı iptal et" }).click();

  // 4. The orb itself.
  await replay.click();
  await speaking();
  before = await pauses(page);
  await orbStop.press("Enter");
  await stopped(before);

  // Latest wins still holds: a new turn replaces the old one (no older question is heard afterwards).
  await composer(page).fill("100");
  await composer(page).press("Enter");
  await expect(said(page, /hangileri/)).toBeVisible();
  await speaking();
});

test("hold screen: warming shows a calm orb and an estimate, the story is queued, and it moves on when ready", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "narrative", ai: { warmPolls: 3, eta_s: 300 } });
  await api.install(page);
  await page.goto("/");
  const hold = page.getByRole("region", { name: "Sizin için hazırlanıyoruz…" });
  await expect(hold).toBeVisible();
  await expect(hold.getByRole("heading", { name: "Sizin için hazırlanıyoruz…" })).toBeVisible();
  await expect(hold.getByText("Yaklaşık 5 dakika")).toBeVisible();
  await expect(hold.locator(".ov-orb")).toBeVisible();
  // The conversation waits behind the hold; the composer is open for the story.
  await expect(said(page, "Bugün sizi buraya ne getirdi?")).toBeHidden();
  await expect(composer(page)).toBeEditable();
  await expectNoAxeViolations(page, "Hazırlanıyor (GPU)");
  await designShot(page, "hold-warming");

  // The patient begins anyway: sent as narrative, queued by the server, acknowledged warmly (not echoed).
  await composer(page).fill("İki gündür göğsümde baskı var.");
  await composer(page).press("Enter");
  await expect.poll(() => api.posts("/narrative").length).toBe(1);
  expect(api.posts("/narrative")[0]).toMatchObject({ text: "İki gündür göğsümde baskı var.", source: "typed" });
  await expect(hold.getByText("Not aldım. Hazır olur olmaz devam edeceğiz.")).toBeVisible();
  await expect(hold).not.toContainText("göğsümde");

  // Polled until ready: the hold goes by itself and the queued story leads to the one check card.
  await expect(page.getByRole("group", { name: "Not aldıklarım" })).toBeVisible({ timeout: 15_000 });
  await expect(hold).toHaveCount(0);
  expect(api.statePolls).toBeGreaterThanOrEqual(3);
});

test("hold screen: 'unavailable' goes straight on, an api without `ai` too", async ({ page }) => {
  for (const ai of ["unavailable", undefined] as const) {
    const api = new FixtureApi({ resumeAt: "narrative", ai });
    await page.unrouteAll();
    await api.install(page);
    await page.goto("/");
    await expect(said(page, "Bugün sizi buraya ne getirdi?")).toBeVisible();
    await expect(page.getByRole("region", { name: "Sizin için hazırlanıyoruz…" })).toHaveCount(0);
  }
});

test("end check: everyday 'hıhı' / 'aynen' read locally as yes (no /interpret, which is 409 here); 'yok yok' is no", async ({ page }) => {
  for (const [reply, yes] of [["hıhı", true], ["Aynen.", true], ["tabi", true], ["yok yok", false], ["he ama bir şey var", false]] as const) {
    const api = new FixtureApi({ resumeAt: "confirm" });
    await page.unrouteAll();
    await api.install(page);
    await page.goto("/");
    await expect(page.getByRole("group", { name: "Not aldıklarım" })).toBeVisible();
    await composer(page).fill(reply);
    await composer(page).press("Enter");
    if (yes) {
      await expect.poll(() => api.posts("/confirmations").length).toBe(1);
      expect((api.posts("/confirmations")[0] as { decisions: { decision: string }[] }).decisions.map((d) => d.decision)).toEqual(["confirm", "confirm", "confirm"]);
    } else {
      // Not a yes: the card stays open with a gentle hint; nothing is confirmed.
      await expect(said(page, /Hepsi doğruysa/)).toBeVisible();
      expect(api.posts("/confirmations")).toHaveLength(0);
    }
    expect(api.posts("/interpret")).toHaveLength(0);
    expect(api.posts("/answers")).toHaveLength(0);
  }
});

test("liquid glass: frosted tray, tinted patient bubble, floating capsule, segmented progress; axe clean", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1" });
  await api.install(page);
  await voiceConsent(page);
  await page.goto("/");
  await expect(page.locator(".chatx-answers").first()).toBeVisible();
  const blur = (sel: string) => page.locator(sel).first().evaluate((el) => getComputedStyle(el).backdropFilter);
  expect(await blur(".chatx-answers")).toContain("blur");
  expect(await blur(".pw-composer__row")).toContain("blur");
  // Booth messages are plain text under an orb + name row (no card).
  const body = page.locator(".ov-bubble--assistant .ov-bubble__body").last();
  expect(await body.evaluate((el) => getComputedStyle(el).backgroundColor)).toBe("rgba(0, 0, 0, 0)");
  await expect(page.locator(".chatx-who").last()).toContainText("Önvizit");
  // Squircles: the superellipse where supported, the radius always.
  const corner = await page.locator(".chatx-answers").first().evaluate((el) => {
    const cs = getComputedStyle(el) as CSSStyleDeclaration & { cornerShape?: string };
    return { radius: parseFloat(cs.borderTopLeftRadius), shape: CSS.supports("corner-shape", "squircle") ? cs.getPropertyValue("corner-shape") : "n/a" };
  });
  expect(corner.radius).toBeGreaterThanOrEqual(24);
  if (corner.shape !== "n/a") expect(corner.shape).toContain("superellipse");
  // The header progress as a segmented control: the current section is the raised segment.
  await expect(page.locator(".pw-legend--header li.is-now")).toHaveAttribute("aria-current", "step");
  // A tapped option becomes the patient's tinted-glass bubble.
  await page.locator(".chatx-answers").first().getByRole("button").first().click();
  const mine = page.locator(".ov-bubble--patient .ov-bubble__body").last();
  await expect(mine).toBeVisible();
  expect(await mine.evaluate((el) => getComputedStyle(el).backdropFilter)).toContain("blur");
  await expect(said(page, /aspirin/)).toBeVisible();
  await expectNoAxeViolations(page, "Cam sohbet");
  await designShot(page, "chat-glass");

  // Scrolled back: a "newest message" glass button brings the conversation back.
  await page.locator(".pw-chat__log").evaluate((el) => {
    const pad = document.createElement("li");
    pad.style.height = "1600px";
    el.querySelector(".pw-chat__msgs")?.prepend(pad);
    el.scrollTop = 0;
    el.dispatchEvent(new Event("scroll"));
  });
  const latest = page.getByRole("button", { name: "En yeni mesaja git" });
  await expect(latest).toBeVisible();
  await latest.click();
  await expect(latest).toHaveCount(0);

  // The orb's four states, rendered by the real stylesheet (a review strip, not part of the app).
  await page.evaluate(() => {
    const src = document.querySelector(".pw-orbdock .ov-orb");
    if (!src) return;
    const strip = document.createElement("div");
    strip.className = "pw-orbstates";
    strip.setAttribute("aria-hidden", "true");
    Object.assign(strip.style, { position: "fixed", top: "0", left: "0", padding: "56px 72px", zIndex: "50", display: "flex", gap: "56px", alignItems: "center", justifyContent: "center", background: "linear-gradient(180deg, #EAF0FB, #F2EFF8 55%, #FAF1EB)" });
    const names: Record<string, string> = { idle: "Hazır", listening: "Sizi dinliyorum", thinking: "Düşünüyorum", speaking: "Konuşuyorum" };
    for (const [state, level] of [["idle", 0], ["listening", 0.55], ["thinking", 0], ["speaking", 0.35]] as const) {
      const cell = document.createElement("div");
      Object.assign(cell.style, { display: "flex", flexDirection: "column", alignItems: "center", gap: "16px", font: "700 18px/1.2 var(--font-sans)", color: "#48484A" });
      const orb = src.cloneNode(true) as HTMLElement;
      orb.setAttribute("data-state", state);
      const stage = orb.querySelector<HTMLElement>(".ov-orb__stage")!;
      Object.assign(stage.style, { width: "150px", height: "150px" });
      stage.style.setProperty("--orb-size", "150px");
      stage.style.setProperty("--level", String(level));
      cell.append(orb, Object.assign(document.createElement("span"), { textContent: names[state] }));
      strip.append(cell);
    }
    document.body.append(strip);
  });
  await page.waitForTimeout(400);
  await page.locator(".pw-orbstates").screenshot({ path: "tests/screenshots/orb-states.png" });
});

test("liquid glass in Arabic: right-to-left glass layout (orb row, tinted reply on the left, capsule mirrored); axe clean", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2", language: "ar" });
  await api.install(page);
  await voiceConsent(page);
  await page.goto("/");
  await expect.poll(() => page.evaluate(() => document.documentElement.dir)).toBe("rtl");
  const field = page.getByRole("textbox", { name: ar.chat.composer.label });
  await field.fill("100");
  await field.press("Enter");
  await expect.poll(() => api.posts("/answers").length).toBe(1);
  await expect(page.locator(".chatx-answers").first()).toBeVisible();
  const log = (await page.locator(".pw-chat__msgs").boundingBox())!;
  // The booth's name row starts at the right; the orb sits right of the name.
  const who = page.locator(".chatx-who").last();
  const [orb, name] = [(await who.locator(".ov-orb").boundingBox())!, (await who.locator(".chatx-who__name").boundingBox())!];
  expect(orb.x).toBeGreaterThan(name.x);
  expect(Math.abs(log.x + log.width - (orb.x + orb.width))).toBeLessThan(48);
  // The patient's tinted glass sits at the left (end); its tail corner is the bottom-left one.
  const reply = page.locator(".ov-bubble--patient .ov-bubble__body").last();
  const box = (await reply.boundingBox())!;
  expect(Math.abs(box.x - log.x)).toBeLessThan(48);
  const radii = await reply.evaluate((el) => [parseFloat(getComputedStyle(el).borderBottomLeftRadius), parseFloat(getComputedStyle(el).borderBottomRightRadius)]);
  expect(radii[0]).toBeLessThan(radii[1]!);
  // The capsule: "+" at the right (start), mic/send at the left (end).
  const plus = (await page.getByRole("button", { name: ar.booth2.helpers }).boundingBox())!;
  const morph = (await page.locator(".chatx-morph").boundingBox())!;
  expect(plus.x).toBeGreaterThan(morph.x);
  await expect(page.locator(".pw-milestone")).toHaveCount(0, { timeout: 6000 });
  await expectNoAxeViolations(page, "Cam sohbet (ar)");
  await designShot(page, "chat-glass-ar");
});
