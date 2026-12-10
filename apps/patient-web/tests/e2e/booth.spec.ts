import { expect, test, type Page } from "@playwright/test";
import { FixtureApi, narrativeText } from "./fixtureApi";
import { expectNoAxeViolations, shot } from "./helpers";

async function sign(page: Page) {
  const pad = page.getByRole("img", { name: "İmzanız" });
  // Bring the pad clear of the sticky action bar, as a patient would by scrolling.
  await pad.evaluate((el) => el.scrollIntoView({ block: "center" }));
  const box = await pad.boundingBox();
  if (!box) throw new Error("signature pad not visible");
  await page.mouse.move(box.x + 40, box.y + box.height / 2);
  await page.mouse.down();
  for (let i = 1; i <= 12; i++) await page.mouse.move(box.x + 40 + i * 22, box.y + box.height / 2 + (i % 2 ? -18 : 18));
  await page.mouse.up();
}

async function attestAndSign(page: Page) {
  // Typed mode: read and confirm, never "read aloud".
  await page.getByRole("checkbox", { name: "Yukarıdaki metni okudum ve doğru." }).check();
  await page.getByRole("checkbox", { name: "Özetteki bilgiler doğrudur." }).check();
  await page.getByRole("checkbox", { name: "Aydınlatma metnini okudum ve anladım." }).check();
  await sign(page);
  await page.getByRole("button", { name: "İmzala", exact: true }).click();
}

test("typed full flow: sign-in → identity → consent → narrative → confirm → questions → summary → sign → done", async ({ page }) => {
  const api = new FixtureApi();
  await api.install(page);

  // P1
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Hoş geldiniz" })).toBeVisible();
  await expectNoAxeViolations(page, "P1 Giriş");
  await shot(page, "p1-welcome");
  await page.getByRole("link", { name: "Görevli girişi" }).click();

  // P2 identity (staff)
  await expect(page.getByRole("heading", { name: "Hasta bilgileri" })).toBeVisible();
  await expectNoAxeViolations(page, "P2 Kimlik");
  await page.getByRole("button", { name: "Oturumu başlat" }).click();
  await expect(page.getByText("Bu alan gerekli.").first()).toBeVisible();
  await page.getByLabel("Ad", { exact: true }).fill("Deniz");
  await page.getByLabel("Soyad").fill("Kaya");
  await page.getByLabel("Protokol numarası").fill("20261210");
  await page.getByRole("button", { name: "Oturumu başlat" }).click();

  // P2 consent (patient)
  await expect(page.getByRole("heading", { name: "Bilgilendirme ve onay" })).toBeVisible();
  const proceed = page.getByRole("button", { name: "Devam et" });
  await expect(proceed).toBeDisabled();
  for (const cb of await page.getByRole("checkbox").all()) await expect(cb).not.toBeChecked();
  await page.getByRole("button", { name: "Tamamını oku" }).click();
  await expect(page.getByText(/yurt dışındaki bir yapay zekâ hizmetinde/).first()).toBeVisible();
  await expectNoAxeViolations(page, "P2 Onay");
  await page.getByRole("checkbox", { name: "Sağlık bilgilerimin ön görüşme özetim için işlenmesini onaylıyorum." }).check();
  await page.getByRole("checkbox", { name: "Akıllı asistanın kullanılmasını onaylıyorum." }).check();
  await proceed.click();
  await expect.poll(() => api.posts("/consent")[0]).toEqual({
    terms_version: "kvkk-aydinlatma-v1",
    scopes: ["health_data_processing", "ai_processing_cross_border"],
    text_sha256: {
      health_data_processing: expect.stringMatching(/^[0-9a-f]{64}$/),
      ai_processing_cross_border: expect.stringMatching(/^[0-9a-f]{64}$/),
    },
  });

  // P3 department
  await expect(page.getByRole("heading", { name: "Bugün hangi bölüme geldiniz?" })).toBeVisible();
  await expect(page.getByText("Kardiyoloji")).toBeVisible();
  // Voice was not consented: no Sesli ⇄ Yazılı switch anywhere.
  await expect(page.getByRole("radiogroup", { name: "Yanıt şekli" })).toHaveCount(0);
  await expectNoAxeViolations(page, "P3 Bölüm");
  await page.getByRole("button", { name: "Evet, bu bölüm" }).click();
  await expect.poll(() => api.posts("/department")[0]).toEqual({ code: "kardiyoloji" });

  // P4 narrative (typed)
  await expect(page.getByRole("heading", { name: /kendi sözlerinizle/ })).toBeVisible();
  await page.getByRole("button", { name: "Gönder" }).click();
  await expect(page.getByText("Lütfen birkaç kelime ile anlatın.")).toBeVisible();
  await page.getByLabel("Durumunuzu yazın").fill(narrativeText);
  await expectNoAxeViolations(page, "P4 Anlatın");
  await page.getByRole("button", { name: "Gönder" }).click();
  await expect.poll(() => api.posts("/narrative")[0]).toEqual({ text: narrativeText, source: "typed", stt_run_id: null });
  // No voice consent, typed answer: nothing is recorded or uploaded.
  expect(api.posts("/recordings/intake")).toHaveLength(0);

  // P6 confirm: one compact checklist, source spans highlighted, one tap
  await expect(page.getByRole("heading", { name: "Anlattıklarınızdan şunları anladık" })).toBeVisible();
  await expect(page.locator("mark")).toHaveCount(3);
  await page.getByRole("button", { name: "Bu doğru değil: Dinlenince geçme" }).click();
  await expect(page.getByText("Doğru değil olarak işaretlendi")).toBeVisible();
  await expectNoAxeViolations(page, "P6 Doğrulama");
  await shot(page, "p6-confirm");
  // Something was marked wrong: "Hepsi doğru" would no longer be true.
  await expect(page.getByRole("button", { name: "Hepsi doğru" })).toHaveCount(0);
  await page.getByRole("button", { name: "Devam", exact: true }).click();
  await expect.poll(() => api.posts("/confirmations").length).toBe(1);
  const decisions = (api.posts("/confirmations")[0] as { decisions: { decision: string }[] }).decisions.map((d) => d.decision);
  expect(decisions).toEqual(["confirm", "confirm", "reject"]);

  // P5 questions
  await expect(page.getByRole("heading", { name: "Ağrı kolunuza, çenenize ya da sırtınıza yayılıyor mu?" })).toBeVisible();
  await expect(page.getByRole("progressbar")).toBeVisible();
  await expect(page.getByText("Yaklaşık 6 dakika kaldı")).toBeVisible();
  await expect(page.getByRole("button", { name: "Atla" })).toHaveCount(0);
  // Section milestone after the narrative part, then the live-call layout.
  await expect(page.getByRole("status").getByText("Şikâyet kısmı tamam")).toBeVisible();
  await expect(page.getByRole("complementary", { name: "Önvizit asistanı" })).toBeVisible();
  await expectNoAxeViolations(page, "P5 Soru (evet/hayır)");
  await page.getByRole("button", { name: "Hayır" }).click();
  await expect(page.getByRole("button", { name: "Hayır" })).toHaveAttribute("aria-pressed", "true");
  await expect.poll(() => api.posts("/answers").length).toBe(1);
  const a1 = api.posts("/answers")[0] as { item_id: string; value: string; mode: string; skipped: boolean };
  expect(a1).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "typed", skipped: false });

  await expect(page.getByRole("heading", { name: "Bugün kaç miligram aspirin aldınız?" })).toBeVisible();
  await expect(page.getByRole("list", { name: "Önceki sorular" }).getByText("Ağrı kolunuza, çenenize ya da sırtınıza yayılıyor mu?")).toBeVisible();
  await expect(page.locator(".pw-milestone")).toHaveCount(0, { timeout: 6000 });
  await shot(page, "p5-question");
  await page.getByLabel("Sayı").fill("100");
  await page.getByRole("button", { name: "Devam" }).click();
  await expect(page.getByText("Doğru anladık mı?")).toBeVisible();
  await expect(page.getByText("100 miligram")).toBeVisible();
  await expectNoAxeViolations(page, "P5 Soru (sayı onayı)");
  await page.getByRole("button", { name: "Evet, doğru" }).click();
  await expect.poll(() => api.posts("/answers")[1]).toMatchObject({ item_id: "med_aspirin_dose", value: 100 });

  await expect(page.getByRole("heading", { name: "Ağrıyla birlikte bunlardan hangileri oluyor?" })).toBeVisible();
  await page.getByRole("button", { name: "Terleme" }).click();
  await page.getByRole("button", { name: "Bulantı" }).click();
  await page.getByRole("button", { name: "Bulantı" }).click();
  await expectNoAxeViolations(page, "P5 Soru (çoklu seçim)");
  await page.getByRole("button", { name: "Tamam" }).click();
  await expect.poll(() => api.posts("/answers")[2]).toMatchObject({ item_id: "assoc_symptoms", value: ["sweat"] });

  // P8 summary: the "Sorular tamam" milestone never covers the title.
  await expect(page.getByRole("heading", { name: "Ön görüşme özetiniz" })).toBeVisible();
  const toast = page.locator(".pw-milestone");
  await expect(toast).toBeVisible();
  const [tb, hb] = [await toast.boundingBox(), await page.getByRole("heading", { level: 1 }).boundingBox()];
  expect(tb && hb && (tb.y + tb.height <= hb.y || hb.y + hb.height <= tb.y || tb.x + tb.width <= hb.x || hb.x + hb.width <= tb.x)).toBe(true);
  await expect(page.getByText("Sorulmadı")).toBeVisible();
  await expectNoAxeViolations(page, "P8 Özetiniz");
  await expect(page.locator(".pw-milestone")).toHaveCount(0, { timeout: 6000 });
  await shot(page, "p8-summary");
  await page.getByRole("button", { name: "Hepsi doğru, onaylıyorum" }).click();
  await expect.poll(() => api.posts("/summary/approve")[0]).toEqual({ section_ids: "all", document_hash: (api.summary.document_hash as string) });

  // P8 readback without voice consent: attestation + signature
  await expect(page.getByRole("heading", { name: "Lütfen bu metni okuyup kontrol edin" })).toBeVisible();
  await expect(page.getByText(/yüksek sesle/)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Okumaya başla" })).toHaveCount(0);
  await expectNoAxeViolations(page, "P8 Okuma ve imza");
  await attestAndSign(page);
  await expect.poll(() => api.posts("/signature").length).toBe(1);
  const sig = api.posts("/signature")[0] as { attestations: string[]; signature_png_b64: string; document_hash: string };
  expect(sig.attestations).toEqual(["read_aloud", "content_correct", "kvkk_ack"]);
  expect(sig.signature_png_b64.length).toBeGreaterThan(100);

  await expect(page.getByRole("heading", { name: "Özetiniz imzalandı" })).toBeVisible();
  await expect(page.getByText("9F2C-4A7B")).toBeVisible();
  await expect(page.getByText("Teşekkür ederiz. Lütfen bekleme alanında kalın.")).toBeVisible();
  // The summary goes nowhere: no "sent to your doctor" claim.
  expect(await page.locator("main").innerText()).not.toMatch(/doktor|iletil/i);
  await expect(page.getByText("Akıllı asistan (kimliği gizlenmiş metin, yurt dışında işlenir)")).toBeVisible();
  await expectNoAxeViolations(page, "P8 İmzalandı");
  await expect(page.locator(".pw-milestone")).toHaveCount(0, { timeout: 6000 });
  await shot(page, "p8-signed");
  await page.getByRole("button", { name: "Devam" }).click();

  // P10 done → reset
  await expect(page.getByRole("heading", { name: "Teşekkür ederiz" })).toBeVisible();
  await expect(page.getByText("Ön görüşmeniz tamamlandı. Özetinizi aşağıda okuyabilirsiniz.")).toBeVisible();
  await expect(page.getByText("Kardiyoloji Polikliniği, 2. kat, 214 numaralı oda")).toBeVisible();
  // P10 shows the patient's own summary, read-only.
  const doc = page.getByRole("region", { name: "Ön görüşme özetiniz" });
  await expect(doc.getByText("Göğüs ağrısı")).toBeVisible();
  await expect(doc.getByRole("button")).toHaveCount(0);
  expect(await page.locator("main").innerText()).not.toMatch(/doktor|iletil/i);
  await expectNoAxeViolations(page, "P10 Bitti");
  await shot(page, "p10-done");
  expect(api.posts("/recordings/intake")).toHaveLength(0);
  await page.getByRole("button", { name: "Kapat" }).click();
  await expect(page.getByRole("heading", { name: "Hoş geldiniz" })).toBeVisible();
  expect(api.calls.some((c) => c.path === "/bff/reset")).toBe(true);
  expect(await page.evaluate(() => window.sessionStorage.length)).toBe(0);
});

test("RED takeover shows the verbatim script and waits for staff", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", redOnFirstYes: true });
  await api.install(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Evet" }).click();
  const alarm = page.getByRole("alertdialog");
  await expect(alarm).toBeVisible();
  await expect(alarm.getByRole("heading", { name: "Lütfen görevliye haber verin" })).toBeVisible();
  const red = api.state().red as { text_tr: string };
  await expect(alarm.getByText(red.text_tr, { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Görevli onayı" })).toHaveAttribute("href", "/bff/auth/login?intent=red_ack");
  // No patient controls survive the takeover.
  await expect(page.getByRole("button", { name: "Yoruldum, bitir" })).toHaveCount(0);
  await expectNoAxeViolations(page, "P7 Acil");
  await shot(page, "p7-red");
  // Reload resumes into RED (server-driven, cookie resume).
  await page.reload();
  await expect(page.getByRole("alertdialog")).toBeVisible();
});

test("finish early: 'Yoruldum, bitir' asks once, then the server decides what remains", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2" });
  await api.install(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Bugün kaç miligram aspirin aldınız?" })).toBeVisible();
  await page.getByRole("button", { name: "Yoruldum, bitir" }).click();
  const dialog = page.getByRole("dialog", { name: "Şimdi bitirmek ister misiniz?" });
  await expect(dialog).toBeVisible();
  await expectNoAxeViolations(page, "P5 Yoruldum");
  await dialog.getByRole("button", { name: "Evet, bitirelim" }).click();
  await expect.poll(() => api.posts("/finish-early")[0]).toEqual({ reason: "tired" });
  await expect(page.getByRole("heading", { name: "Ön görüşme özetiniz" })).toBeVisible();
});

test("summary: edit an item inline, approve, sign", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "summary" });
  await api.install(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Ön görüşme özetiniz" })).toBeVisible();
  await page.getByRole("button", { name: /^Diğer düzenli ilaçlar/ }).click();
  await page.getByLabel("Diğer düzenli ilaçlar için yeni bilgi").fill("Tansiyon ilacı, sabah bir tane");
  await expectNoAxeViolations(page, "P8 Düzenleme");
  await page.getByRole("button", { name: "Kaydet" }).click();
  await expect(page.getByText("Tansiyon ilacı, sabah bir tane")).toBeVisible();
  await expect.poll(() => api.posts("/summary/edits")[0]).toEqual({ item_id: "med_other", value: "Tansiyon ilacı, sabah bir tane" });
  await page.getByRole("button", { name: "Hepsi doğru, onaylıyorum" }).click();
  // Approval carries the hash of the edited document.
  await expect.poll(() => api.posts("/summary/approve")[0]).toEqual({ section_ids: "all", document_hash: "4b1e0c9d7a2f5e8b3c6d9a0f1e4b7c2d5a8f0e3b6c9d2a5f8e1b4c7d0a3f6e9b" });
  await expect(page.getByRole("heading", { name: "Lütfen bu metni okuyup kontrol edin" })).toBeVisible();
  await attestAndSign(page);
  await expect(page.getByRole("heading", { name: "Özetiniz imzalandı" })).toBeVisible();
  await expect(page.getByText("4B1E-0C9D")).toBeVisible();
});

test("abandoned session: the idle prompt needs an explicit answer and 'Ben değilim' starts over", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1" });
  await api.install(page);
  await page.clock.install();
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /kolunuza/ })).toBeVisible();
  await page.clock.fastForward(60_000);
  await expect(page.getByRole("alertdialog")).toHaveCount(0);
  await page.clock.fastForward(31_000);
  const prompt = page.getByRole("alertdialog", { name: "Hâlâ burada mısınız?" });
  await expect(prompt).toBeVisible();
  await expectNoAxeViolations(page, "Hareketsizlik uyarısı");
  // Escape and a tap on the backdrop do not dismiss it.
  await page.keyboard.press("Escape");
  await page.mouse.click(10, 450);
  await page.clock.fastForward(1_000);
  await expect(prompt).toBeVisible();
  await prompt.getByRole("button", { name: "Devam ediyorum" }).click();
  await expect(prompt).toHaveCount(0);
  await page.clock.fastForward(91_000);
  await expect(prompt).toBeVisible();
  await prompt.getByRole("button", { name: "Ben değilim / yeni hasta" }).click();
  await expect(page.getByRole("heading", { name: "Hoş geldiniz" })).toBeVisible();
  expect(api.calls.some((c) => c.path === "/bff/reset")).toBe(true);
});

test("abandoned session: on expiry the booth resets to the start screen", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2" });
  await api.install(page);
  await page.clock.install();
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /aspirin/ })).toBeVisible();
  await page.clock.fastForward(125_000);
  await expect(page.getByRole("heading", { name: "Hoş geldiniz" })).toBeVisible();
  expect(api.calls.some((c) => c.path === "/bff/reset")).toBe(true);
});

test("primary action stays on screen at 1280×900 (sticky action bar)", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "readback" });
  await api.install(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Lütfen bu metni okuyup kontrol edin" })).toBeVisible();
  const sign = page.getByRole("button", { name: "İmzala", exact: true });
  await expect(sign).toBeInViewport();
  const box = await sign.boundingBox();
  expect(box && box.y + box.height).toBeLessThanOrEqual(900);
});

test("low vision: booth text is at least 18 px and 'Yazıyı büyüt' scales it without the call bar taking over", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "consent" });
  await api.install(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Bilgilendirme ve onay" })).toBeVisible();
  await page.waitForTimeout(500);
  const smallest = () =>
    page.evaluate(() => {
      const out: { px: number; text: string }[] = [];
      const walker = document.createTreeWalker(document.querySelector("main")!, NodeFilter.SHOW_TEXT);
      for (let n = walker.nextNode(); n; n = walker.nextNode()) {
        const el = n.parentElement;
        if (!el || !n.textContent?.trim()) continue;
        if (el.closest(".pw-sr-only, .ov-sr-only, [aria-hidden='true']")) continue;
        const r = el.getBoundingClientRect();
        if (!r.width || !r.height) continue;
        const z = Number(getComputedStyle(el.closest(".pw-screen") ?? el).zoom || 1);
        out.push({ px: parseFloat(getComputedStyle(el).fontSize) * z, text: n.textContent.trim().slice(0, 40) });
      }
      return out.sort((a, b) => a.px - b.px)[0];
    });
  const min = await smallest();
  expect(min?.px, min?.text).toBeGreaterThanOrEqual(18);

  const toggle = page.getByRole("button", { name: "Yazıyı büyüt" });
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  const big = await smallest();
  expect(big?.px).toBeGreaterThanOrEqual(22);
  await expectNoAxeViolations(page, "P2 Onay (büyük yazı)");
  // Persists for the session (reload resumes with it on) and is gone after reset.
  await page.reload();
  await expect(page.getByRole("button", { name: "Yazıyı büyüt" })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("checkbox", { name: "Sağlık bilgilerimin ön görüşme özetim için işlenmesini onaylıyorum." }).check();
  await page.getByRole("button", { name: "Devam et" }).click();
  await page.getByRole("button", { name: "Evet, bu bölüm" }).click();
  await expect(page.getByRole("heading", { name: /kendi sözlerinizle/ })).toBeVisible();
  const bar = await page.getByRole("complementary", { name: "Önvizit asistanı" }).boundingBox();
  expect(bar && bar.height).toBeLessThanOrEqual(900 * 0.2);
  await shot(page, "p4-large-text");
});

test("research: separate opt-in, anonymised copy, withdrawal code; no recording id is sent", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "research" });
  await api.install(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Bilimsel araştırmaya katılmak ister misiniz?" })).toBeVisible();
  await expect(page.getByText("Ses kaydınız, tanınmamanız için yapay bir sese dönüştürülür.")).toBeVisible();
  const agree = page.getByRole("checkbox", { name: "Kimliğim gizlenmiş bir kopyanın araştırma için saklanmasını kabul ediyorum." });
  await expect(agree).not.toBeChecked();
  await expect(page.getByRole("button", { name: "Katılıyorum" })).toBeDisabled();
  await expectNoAxeViolations(page, "P9 Araştırma");
  await agree.check();
  await page.getByRole("button", { name: "Katılıyorum" }).click();
  await expect(page.getByText("K7QM-2XRP-9DTA")).toBeVisible();
  expect(api.posts("/research")[0]).toEqual({ consent: true, terms_version: "kvkk-aydinlatma-v1", text_sha256: expect.stringMatching(/^[0-9a-f]{64}$/) });
  await page.getByRole("button", { name: "Devam" }).click();
  await expect(page.getByRole("heading", { name: "Teşekkür ederiz" })).toBeVisible();
});
