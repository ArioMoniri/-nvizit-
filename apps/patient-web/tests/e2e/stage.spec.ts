import { createHash } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import { tr } from "../../src/i18n/tr";
import { FixtureApi, STAGE_PRESENTATION } from "./fixtureApi";
import { expectNoAxeViolations } from "./helpers";

/**
 * The stage view (`ui.mode: stage`): the same scripted session as the chat view, shown as a call with the
 * host. Every answer must reach the api exactly as the chat view posts it.
 */
test.use({ launchOptions: { args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] } });

const CONSENTS = ["health_data_processing", "ai_processing_cross_border"];
const line = (page: Page) => page.locator(".sg-line");
const dock = (page: Page) => page.locator(".sg-dock");

async function open(page: Page, api: FixtureApi, consents: string[] = CONSENTS): Promise<void> {
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), consents);
  await page.goto("/");
  await expect(page.locator(".stg")).toBeVisible();
}

/** Every control of the floating layer is at least 44 px in both directions. */
async function expectTargets(page: Page): Promise<void> {
  const small = await page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>(".stg button")]
      .filter((b) => b.offsetParent !== null && !b.closest("[inert]") && !b.closest(".sg-card"))
      .map((b) => ({ name: b.getAttribute("aria-label") ?? b.textContent ?? "", w: Math.round(b.getBoundingClientRect().width), h: Math.round(b.getBoundingClientRect().height) }))
      .filter((b) => b.w < 44 || b.h < 44),
  );
  expect(small, "targets under 44 px").toEqual([]);
}

/** The host stands in the page: non-zero size, inside the viewport, one layer (clip or still) fully shown. */
async function expectHostShown(page: Page): Promise<void> {
  const viva = page.locator(".sg-viva");
  await expect(viva).toBeVisible();
  const box = (await viva.boundingBox())!;
  const view = page.viewportSize()!;
  expect(box.width).toBeGreaterThan(100);
  expect(box.height).toBeGreaterThan(100);
  expect(box.x + box.width / 2).toBeGreaterThan(0);
  expect(box.x + box.width / 2).toBeLessThan(view.width);
  expect(box.y + box.height * 0.35).toBeGreaterThan(0);
  const shown = viva.locator(":is(img, video).is-on");
  await expect(shown).toHaveCount(1);
  await expect(shown).toHaveCSS("opacity", "1");
  const media = await shown.evaluate((el) => (el instanceof HTMLVideoElement ? { video: true, ready: el.readyState, w: el.videoWidth } : { video: false, ready: (el as HTMLImageElement).complete ? 4 : 0, w: (el as HTMLImageElement).naturalWidth }));
  expect(media.ready).toBeGreaterThanOrEqual(2);
  expect(media.w).toBeGreaterThan(0);
  if (!media.video) return;
  const t0 = await shown.evaluate((v) => (v as HTMLVideoElement).currentTime);
  await expect.poll(() => shown.evaluate((v) => (v as HTMLVideoElement).currentTime), { timeout: 5000 }).not.toBe(t0);
}

test("cloud product: no presentation endpoint, the chat view is unchanged", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1" });
  await api.install(page);
  await page.goto("/");
  await expect(page.locator(".pw-bubble__text").filter({ hasText: "Ağrı kolunuza" })).toBeVisible();
  await expect(page.locator(".stg")).toHaveCount(0);
});

test("on-prem consent: the pod's own KVKK notice, nothing about abroad, and the hash of exactly what was shown", async ({ page }) => {
  // The presentation answers (the pod) and does not name its profile (an older api): still the on-prem texts,
  // even with a context that would say otherwise.
  const api = new FixtureApi({ resumeAt: "consent", presentation: {} });
  await api.install(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Bilgilendirme ve onay" })).toBeVisible();
  const legal = tr.legal.onprem.consent;
  for (const l of legal.short) await expect(page.getByText(l, { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Tamamını oku" }).click();
  await expect(page.getByText(legal.text[4]!)).toBeVisible();
  expect(await page.locator("body").innerText()).not.toMatch(/yurt ?dış/i);
  await expectNoAxeViolations(page, "P2 Onay (on-prem)");
  await page.getByRole("checkbox", { name: new RegExp(`^${tr.consent.scopeHealth}`) }).check();
  await page.getByRole("button", { name: tr.consent.accept }).click();
  const shown = [tr.consent.textTitle, ...legal.short, ...legal.text, tr.consent.scopeHealth, legal.scopeHealthHint].join("\n");
  await expect.poll(() => api.posts("/consent")[0]).toMatchObject({
    scopes: ["health_data_processing"],
    text_sha256: { health_data_processing: createHash("sha256").update(shown).digest("hex") },
  });
});

test("stage happy path: intro, department, story, check, yes/no, a number, options, to the summary", async ({ page }) => {
  test.setTimeout(180_000);
  const api = new FixtureApi({ resumeAt: "department", presentation: {}, collected: true });
  await open(page, api);

  // She introduces herself and her colleague from the settings; the patient may begin at any moment.
  await expect(line(page)).toContainText("Merhaba, hoş geldiniz! Ben Viva.");
  // She is on screen while she introduces herself: a figure with a size, a layer that shows, and (where the
  // browser can play the clip) a clip that runs on instead of being restarted on every render.
  await expectHostShown(page);
  await expectNoAxeViolations(page, "stage intro");
  await page.getByRole("button", { name: "Hazırım" }).click();

  await expect(line(page)).toContainText("Kardiyoloji");
  await page.getByRole("button", { name: "Evet, buraya geldim" }).click();
  expect(api.posts("/department")).toEqual([{ code: "kardiyoloji" }]);

  // The open question first; without the microphone the field is there at once.
  await expect(line(page)).toContainText("Bugün sizi buraya ne getirdi", { timeout: 30_000 });
  await page.getByRole("textbox", { name: "Yanıtınız" }).fill("İki gündür göğsümde baskı var");
  await page.getByRole("button", { name: "Gönder" }).click();
  await expect.poll(() => api.posts("/narrative")).toEqual([{ text: "İki gündür göğsümde baskı var", source: "typed", stt_run_id: null }]);

  await page.getByRole("button", { name: "Evet, hepsi doğru" }).click({ timeout: 30_000 });
  await expect.poll(() => api.posts("/confirmations").length).toBe(1);

  // Evet / Hayır: two different shapes, both with a word and an icon.
  await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  const yes = dock(page).getByRole("button", { name: "Evet" });
  const no = dock(page).getByRole("button", { name: "Hayır" });
  await expect(yes).toBeVisible();
  const [ry, rn] = await Promise.all([yes.evaluate((b) => getComputedStyle(b).borderRadius), no.evaluate((b) => getComputedStyle(b).borderRadius)]);
  expect(ry).not.toBe(rn);
  await expectTargets(page);
  await expectNoAxeViolations(page, "stage yes/no");
  await no.click();
  await expect.poll(() => api.posts("/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "typed", skipped: false });

  // The section is complete: the moment in the conversation, the station's mark in the journey.
  await expect(page.locator(".sg-won")).toContainText("Şikâyetiniz tamam");
  await expect(page.locator('.sg-bar [data-station="done"]').first()).toBeVisible();

  await expect(line(page)).toContainText("miligram", { timeout: 30_000 });
  await page.getByRole("textbox", { name: "Yanıtınız" }).fill("100");
  await page.keyboard.press("Enter");
  await expect.poll(() => api.posts("/answers")[1]).toMatchObject({ item_id: "med_aspirin_dose", value: 100 });

  await expect(line(page)).toContainText("hangileri", { timeout: 30_000 });
  await expect(page.locator(".sg-opt svg.sg-gl").first()).toBeVisible();
  await page.getByRole("button", { name: "Terleme" }).click();
  await expectTargets(page);
  await expectNoAxeViolations(page, "stage options");

  // The summary: told, missing, and the way to correct. With her on the stage it is on her notepad (RB-62).
  await page.getByRole("button", { name: /Görüşme özetini aç/ }).click();
  const pad = page.locator(".sg-note");
  await expect(pad).toHaveAttribute("data-arrived", "", { timeout: 8000 });
  await expect(pad.getByRole("heading", { name: "Görüşme özeti" })).toBeVisible();
  await expect(pad).toContainText("Sırada:");
  await expectNoAxeViolations(page, "stage summary notepad");
  await page.locator(".sg-note-x").click();
  await expect(pad).toHaveCount(0, { timeout: 6000 });

  await page.getByRole("button", { name: "Devam" }).click();
  await expect.poll(() => api.posts("/answers")[2]).toMatchObject({ item_id: "assoc_symptoms", value: ["sweat"] });
  await expect(page.getByRole("heading", { name: "Ön görüşme özetiniz" })).toBeVisible({ timeout: 30_000 });
});

test("stage typing path on the kiosk: the on-screen keyboard writes the answer; she steps aside, whole", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } } });
  await open(page, api);
  await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  await page.getByRole("button", { name: "Yazarak yanıtla" }).click();
  const osk = page.getByRole("group", { name: "Ekran klavyesi" });
  await expect(osk).toBeVisible();
  for (const ch of ["y", "o", "k"]) await osk.getByRole("button", { name: ch, exact: true }).click();
  await expect(page.getByRole("textbox", { name: "Yanıtınız" })).toHaveValue("Yok");
  await page.waitForTimeout(900);
  // The keyboard sheet covers neither her face nor her body: she stands beside it.
  const [viva, sheet] = await Promise.all([page.locator(".sg-viva").boundingBox(), dock(page).boundingBox()]);
  const centre = viva!.x + viva!.width / 2;
  expect(centre + viva!.width * 0.22).toBeLessThanOrEqual(sheet!.x + 1);
  expect(viva!.y).toBeGreaterThanOrEqual(0);
  await expectTargets(page);
  await expectNoAxeViolations(page, "stage keyboard");
  await page.getByRole("button", { name: "Gönder" }).click();
  await expect.poll(() => api.posts("/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "typed", text: "Yok" });
});

test("stage correction path: history, the same question again, PUT, old value struck beside the new", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true });
  await open(page, api);
  await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  await dock(page).getByRole("button", { name: "Hayır" }).click();
  await expect(line(page)).toContainText("miligram", { timeout: 30_000 });

  // #442: with the answer list the journey is the one way to the answers: no history button beside it.
  await expect(page.getByRole("button", { name: "Görüşme geçmişini aç" })).toHaveCount(0);
  await page.getByRole("button", { name: /Görüşme özetini aç/ }).click();
  await expect(page.locator(".sg-note[data-full]")).toBeVisible({ timeout: 8000 });
  await page.locator(".sg-note .sg-it:not([disabled])", { hasText: "Kola yayılan ağrı" }).click();

  await expect(line(page)).toContainText("Ağrı kolunuza");
  await expect(dock(page).getByRole("button", { name: "Hayır" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("button", { name: "Vazgeç" })).toBeVisible();
  await dock(page).getByRole("button", { name: "Evet" }).click();
  await expect.poll(() => api.puts("/answers/cp_radiation_arm")).toEqual([expect.objectContaining({ value: "yes", mode: "typed" })]);

  // Her notepad comes back (where the correction began); closed, the question in progress is the one left.
  await expect(page.locator(".sg-note[data-full]")).toBeVisible({ timeout: 30_000 });
  await page.locator(".sg-note-x").click();
  await expect(line(page)).toContainText("miligram", { timeout: 30_000 });
});

test("stage RED path: after a red-flag answer the visit turns quiet, and nothing tells the patient why", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] }, celebrations: { level: "full" } }, collected: true, redOnFirstYes: true, firstQuestion: { red_flag: true } });
  await open(page, api);
  await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  await dock(page).getByRole("button", { name: "Evet" }).click();
  await expect(line(page)).toContainText("alerjiniz var mı", { timeout: 30_000 });
  // Owner decision 1: no urgency banner, word, colour or icon on the stage; the screen is simply quiet.
  await expect(page.getByTestId("red-core-banner")).toHaveCount(0);
  await expect(page.locator(".stg")).toHaveAttribute("data-quiet", "");
  await expect(page.locator(".stg")).not.toContainText("Görevli");
  // The answer was recorded and shown in place; nothing flew, nothing bumped, no disc, no motes.
  await expect(page.locator(".sg-cele")).toHaveCount(0);
  await expect(page.locator(".sg-won svg")).toHaveCount(0);
  expect(await page.locator(".sg-chip").getAttribute("data-note")).not.toBe("fly");
  expect(await page.evaluate(() => Object.keys(window.sessionStorage).some((k) => k.startsWith("onvizit.stage.quiet.")))).toBe(true);
  await dock(page).getByRole("button", { name: "Hayır" }).click();
  // The RED screen itself is the existing one.
  await expect(page.locator(".stg")).toHaveCount(0, { timeout: 30_000 });
});

test("colleague on video: he is shown, she waits in a corner, and the logo never lies under either", async ({ page }) => {
  const api = new FixtureApi({
    resumeAt: "question_1",
    followupAt: "question_1",
    presentation: { host: { intro_lines: [] }, colleague: { mode: "video", name: "Vida", handover_line: "Meslektaşımın size bir sorusu var.", return_line: "Teşekkürler, not aldım. Devam edelim." } },
  });
  await open(page, api);
  await expect(page.locator(".sg-who")).toContainText("Vida", { timeout: 30_000 });
  await expect(page.locator('.stg[data-stage="hv"][data-col]')).toBeVisible();
  for (const size of [{ width: 1366, height: 900 }, { width: 1080, height: 1920 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(size);
    await page.waitForTimeout(1200);
    const boxes = await page.evaluate(() => {
      const r = (sel: string) => {
        const el = document.querySelector<HTMLElement>(sel);
        if (!el || getComputedStyle(el).opacity === "0") return null;
        const b = el.getBoundingClientRect();
        return { l: b.left, t: b.top, r: b.right, b: b.bottom };
      };
      const viva = r(".sg-viva");
      // Her figure fills the middle of her square: the outer sixth on each side is empty page.
      const body = viva && { l: viva.l + (viva.r - viva.l) / 6, r: viva.r - (viva.r - viva.l) / 6, t: viva.t, b: viva.b };
      return { logo: r(".sg-foot"), body };
    });
    const { logo, body } = boxes;
    const overlap = !!logo && !!body && logo.l < body.r && logo.r > body.l && logo.t < body.b && logo.b > body.t;
    expect(overlap, `logo under mini Viva at ${size.width}x${size.height}`).toBe(false);
  }
});

test("the finish: ring, title, what happens next; motes only at full, under everything; none after a red-flag fact", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "done", presentation: { celebrations: { level: "full" } } });
  await open(page, api);
  await expect(page.getByRole("heading", { name: "Tamamlandı" })).toBeVisible();
  await expect(page.getByText("Anlattıklarınız doktorunuza iletildi.")).toBeVisible();
  await expect(page.getByText("Doktorunuz sizi çağırana kadar bekleme salonunda bekleyebilirsiniz.")).toBeVisible();
  await expect(page.getByText(/araştırmaya katkıda/)).toHaveCount(0);
  const motes = page.locator('.sg-cele[data-effect="motes"]');
  await expect(motes).toHaveCount(1);
  // Decorative, takes no touch, takes no room (no layout shift), and is gone within its time.
  await expect(motes).toHaveAttribute("aria-hidden", "true");
  expect(await motes.evaluate((el) => [getComputedStyle(el).pointerEvents, getComputedStyle(el).position, el.getBoundingClientRect().width, el.children.length])).toEqual(["none", "absolute", 0, 12]);
  await expect(page.getByRole("button", { name: "Bitir" })).toBeEnabled();
  await expect(motes).toHaveCount(0, { timeout: 2500 });
  await page.waitForTimeout(1500);
  const before = await page.getByRole("heading", { name: "Tamamlandı" }).boundingBox();
  await expectNoAxeViolations(page, "stage done");
  expect(await page.getByRole("heading", { name: "Tamamlandı" }).boundingBox()).toEqual(before);

  // The same screen in a visit where a red-flag fact was told: the same words in ink, no motes, nothing green.
  const session = JSON.parse(await page.evaluate(() => fetch("/bff/context").then((r) => r.text()))) as { session_id: string };
  await page.evaluate((id) => window.sessionStorage.setItem(`onvizit.stage.quiet.${id}`, "1"), session.session_id);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Tamamlandı" })).toBeVisible();
  await expect(page.getByText("Anlattıklarınız doktorunuza iletildi.")).toBeVisible();
  await expect(page.locator(".sg-cele")).toHaveCount(0);
  await expect(page.locator(".sg-fin .rg")).toHaveCSS("stroke", "rgb(29, 29, 31)");
});

test("subtle (the default): no particles anywhere; the capsule answers a settled item, the ring is front-loaded and the note goes via her notepad", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } }, collected: true });
  await open(page, api);
  await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
  // The head start: what the patient already finished stands as two small ink ticks before the stations.
  await expect(page.locator(".sg-head svg")).toHaveCount(2);
  const before = Number(await page.locator(".sg-s.is-c").getAttribute("data-fill"));
  await dock(page).getByRole("button", { name: "Hayır" }).click();
  await expect(page.locator('.sg-chip[data-note="fly"]')).toContainText("Not alındı");
  await expect(page.locator(".sg-won")).toContainText("Şikâyetiniz tamam");
  await expect(page.locator(".sg-cele")).toHaveCount(0);
  await expect(line(page)).toContainText("miligram", { timeout: 30_000 });
  // "Bilmiyorum" is acknowledged with the quiet chip, not the note card.
  await page.getByRole("button", { name: "Bilmiyorum" }).click();
  await expect(page.locator('.sg-chip[data-note="skip"]')).toContainText("Boş bırakıldı");
  expect(before).toBeGreaterThanOrEqual(0);
});

test.describe("voice", () => {
  test.use({ permissions: ["microphone"] });

  // The fixture STT socket "recognises" the scripted words a moment after it opens, then finalises them.
  const sayNo = (page: Page) =>
    page.routeWebSocket(/\/api\/v1\/sessions\/[^/]+\/stt$/, (ws) => {
      let frames = 0;
      ws.onMessage((m) => {
        if (typeof m === "string") return;
        frames += 1;
        if (frames === 12) ws.send(JSON.stringify({ type: "final", text: "hayır", words: [], stt_run_id: "0193a1b2-0004-7000-8000-000000000001" }));
      });
    });

  // `voice.confirm_heard` switched off in the admin panel: the answer goes on the pause, as before RB-67.
  test("always listening: a spoken answer is sent after a pause, with no button pressed; the mic can be muted", async ({ page }) => {
    const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] }, voice: { ...(STAGE_PRESENTATION.voice as object), confirm_heard: false } } });
    await sayNo(page);
    await open(page, api, [...CONSENTS, "voice_recording"]);
    await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
    // Her words are heard and shown over her torso, then sent on their own.
    await expect(page.locator(".sg-heard:not(.is-gone)")).toContainText("hayır", { timeout: 30_000 });
    await expect.poll(() => api.posts("/answers")[0], { timeout: 30_000 }).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "voice", text: "hayır" });
    expect(api.posts("/mode")).toContainEqual({ mode: "voice" });

    const mute = page.getByRole("button", { name: "Mikrofonu kapat" });
    await expect(mute).toHaveAttribute("aria-pressed", "true");
    await mute.click();
    await expect(page.getByRole("button", { name: "Mikrofonu aç" })).toHaveAttribute("aria-pressed", "false");
  });

  // RB-67, owner decision 127 (on at install): what was heard waits in the field; exactly the confirmed text goes.
  test("what we heard: the transcript waits in the field under the signed line; the corrected text is what is sent; the mic can still be muted", async ({ page }) => {
    const api = new FixtureApi({ resumeAt: "question_1", presentation: { host: { intro_lines: [] } } });
    await sayNo(page);
    await open(page, api, [...CONSENTS, "voice_recording"]);
    await expect(line(page)).toContainText("Ağrı kolunuza", { timeout: 30_000 });
    const field = dock(page).getByRole("textbox", { name: "Yanıtınız" });
    await expect(field).toHaveValue("hayır", { timeout: 30_000 });
    await expect(dock(page).locator(".sg-heardnote")).toHaveText("Söylediklerinizi böyle anladık. Doğruysa gönderin, değilse düzeltin.");
    await expect(dock(page).getByRole("button", { name: "Yeniden söyleyin" })).toBeVisible();
    // Nothing is sent until the patient sends it.
    await page.waitForTimeout(2500);
    expect(api.posts("/answers")).toEqual([]);
    expect(api.posts("/mode")).toContainEqual({ mode: "voice" });
    await field.fill("evet");
    await dock(page).getByRole("button", { name: "Böyle gönderin" }).click();
    await expect.poll(() => api.posts("/answers")[0], { timeout: 30_000 }).toMatchObject({ item_id: "cp_radiation_arm", value: "yes", text: "evet" });
    expect(JSON.stringify(api.posts("/answers"))).not.toContain("hayır");

    const mute = page.getByRole("button", { name: "Mikrofonu kapat" });
    await expect(mute).toHaveAttribute("aria-pressed", "true");
    await mute.click();
    await expect(page.getByRole("button", { name: "Mikrofonu aç" })).toHaveAttribute("aria-pressed", "false");
  });
});

test("research on the stage: the owner's invitation just above the unchanged consent text; both answers alike, nothing pre-selected", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "research", research: true, presentation: {} });
  await api.install(page);
  await page.addInitScript((c) => window.sessionStorage.setItem("onvizit.consents", JSON.stringify(c)), CONSENTS);
  await page.goto("/");
  const invite = page.locator("[data-research-invite]");
  await expect(invite).toHaveText(/^Ses kaydınız, kimliğinizle ilişkilendirilmeden, bu görüşmelerin sonraki hastalar için daha iyi hâle gelmesine yardımcı olur\./);
  const consent = page.getByRole("checkbox").first();
  await expect(consent).not.toBeChecked();
  // The invitation stands right above the consent line.
  const [ib, cb] = [(await invite.boundingBox())!, (await consent.locator("xpath=ancestor::label[1]").boundingBox()) ?? (await consent.boundingBox())!];
  expect(ib.y + ib.height).toBeLessThanOrEqual(cb.y + 1);
  const join = page.getByRole("button", { name: "Katılıyorum" });
  const decline = page.getByRole("button", { name: "Katılmak istemiyorum" });
  const look = (b: typeof join) => b.evaluate((el) => [getComputedStyle(el).backgroundColor, getComputedStyle(el).fontWeight, el.getBoundingClientRect().height].join("|"));
  // Compared while both can be pressed (joining needs the consent line ticked, as before).
  await consent.check();
  await page.mouse.move(0, 0);
  await expect.poll(async () => (await look(join)) === (await look(decline)), { timeout: 3000 }).toBe(true);
  await expectNoAxeViolations(page, "stage research");
  await decline.click();
  await expect.poll(() => api.posts("/research")).toEqual([{ consent: false }]);
  // No celebration is tied to a yes or a no.
  await expect(page.locator(".sg-cele")).toHaveCount(0);
});

// RB-57: "report a problem" with the line just spoken. On by default (its texts are signed, owner decision 121);
// a round control in the top band opens a sheet; the interview is never answered from it.
test("report a problem: hidden when switched off in the admin panel", async ({ page }) => {
  const off = new FixtureApi({ resumeAt: "question_1", presentation: { reports: { enabled: false } } });
  await open(page, off);
  await expect(line(page)).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("button", { name: "Bu satırla ilgili sorun bildir" })).toHaveCount(0);
});

for (const lang of ["tr", "ar"] as const) {
  test(`report a problem: send one, ${lang}`, async ({ page }) => {
    const api = new FixtureApi({ resumeAt: "question_1", presentation: {}, language: lang });
    await open(page, api);
    await expect(line(page)).toBeVisible({ timeout: 30_000 });
    const answers = api.posts("/answers").length;
    const flag = page.locator(".sg-flag button");
    await expect(flag).toBeVisible();
    const box = (await flag.boundingBox())!;
    expect(box.width).toBeGreaterThanOrEqual(48);
    expect(box.height).toBeGreaterThanOrEqual(48);
    await flag.click();
    const sheet = page.locator("dialog[open]");
    await expect(sheet).toBeVisible();
    await expect(sheet.locator("button[role='radio']")).toHaveCount(4);
    await sheet.locator("button[role='radio']").first().click();
    await sheet.locator("textarea").fill("ses biraz bozuk");
    await sheet.locator(".ov-btn--primary").click();
    await expect(page.locator("dialog[open]")).toHaveCount(0);
    await expect(page.locator(".sg-report__thanks[data-shown]")).toBeVisible();
    await expect.poll(() => api.posts("/line-reports").length).toBe(1);
    const sent = api.posts("/line-reports")[0] as Record<string, unknown>;
    expect(sent).toMatchObject({ category: "pronunciation", note: "ses biraz bozuk" });
    expect(Object.keys(sent).sort()).toEqual(["category", "clip_id", "item_id", "live", "note", "speaker", "wording_id"]);
    // Nothing was answered from the sheet, and the question is still on screen.
    expect(api.posts("/answers").length).toBe(answers);
    await expect(line(page)).toBeVisible();
    if (lang === "ar") expect(await page.evaluate(() => document.documentElement.dir)).toBe("rtl");
  });
}
