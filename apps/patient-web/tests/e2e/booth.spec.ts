import { expect, test, type Page } from "@playwright/test";
import { FixtureApi, narrativeText } from "./fixtureApi";
import { designShot, expectNoAxeViolations, shot } from "./helpers";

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
  // Typed mode: read and confirm, never "read aloud". The pad opens only after "Evet, doğru".
  await expect(page.getByRole("img", { name: "İmzanız" })).toHaveAttribute("aria-disabled", "true");
  await page.getByRole("button", { name: "Evet, doğru" }).click();
  await page.getByRole("checkbox", { name: "Yukarıdaki metni okudum ve doğru." }).check();
  await page.getByRole("checkbox", { name: "Özetteki bilgiler doğrudur." }).check();
  await page.getByRole("checkbox", { name: "Aydınlatma metnini okudum ve anladım." }).check();
  await sign(page);
  await page.getByRole("button", { name: "İmzala", exact: true }).click();
}

/** An assistant bubble with this text (the sr-only live region repeats it, so bubbles are matched by class). */
const said = (page: Page, text: string | RegExp) => page.locator(".pw-bubble__text").filter({ hasText: text }).last();
const composer = (page: Page) => page.getByRole("textbox", { name: "Mesajınız" });

test("typed full flow: sign-in → identity → consent → chat interview → summary → sign → done", async ({ page }) => {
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
  // The appointment's department: the patient then only confirms it.
  await page.getByRole("listbox", { name: "Randevu bölümü" }).getByRole("option", { name: "Kardiyoloji" }).click();
  await page.getByRole("button", { name: "Oturumu başlat" }).click();
  await expect.poll(() => api.posts("/booth/sessions")[0]).toMatchObject({ booked_department: "kardiyoloji" });

  // Intro (patient): three calm steps before consent; never the patient's name.
  await expect(page.getByRole("heading", { level: 1, name: /Birlikte kısa bir ön görüşme yapacağız/ })).toBeVisible();
  await expect(page.getByText("Adım 1 / 3")).toBeVisible();
  await expect(page.getByRole("button", { name: "Görevli çağır" })).toBeVisible();
  expect(await page.locator("main").innerText()).not.toMatch(/Deniz|Kaya/);
  await expectNoAxeViolations(page, "Tanışma 1/3");
  await page.getByRole("button", { name: "İleri" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Konuşarak ya da yazarak anlatın." })).toBeFocused();
  await expectNoAxeViolations(page, "Tanışma 2/3");
  await page.getByRole("button", { name: "İleri" }).click();
  await expect(page.getByText("Adım 3 / 3")).toBeVisible();
  await expectNoAxeViolations(page, "Tanışma 3/3");
  await page.getByRole("button", { name: "Başlayalım" }).click();

  // P2 consent (patient)
  await expect(page.getByRole("heading", { name: "Bilgilendirme ve onay" })).toBeVisible();
  const proceed = page.getByRole("button", { name: "Devam et" });
  await expect(proceed).toBeDisabled();
  for (const cb of await page.getByRole("checkbox").all()) await expect(cb).not.toBeChecked();
  await page.getByRole("button", { name: "Tamamını oku" }).click();
  await expect(page.getByText(/yurt dışındaki bir yapay zekâ hizmetinde/).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Görevli çağır" })).toBeVisible();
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

  // The conversation: a warm onboarding, then the booked department.
  const chat = page.getByRole("region", { name: "Görüşmemiz" });
  await expect(said(page, /^Merhaba, hoş geldiniz\. Ben Önvizit\./)).toBeVisible();
  await expect(said(page, /birkaç kısa soru soracağım/)).toBeVisible();
  await expect(said(page, /Cevaplarınızı aşağıdaki kutuya yazabilirsiniz/)).toBeVisible();
  await expect(said(page, "Randevunuz Kardiyoloji bölümüne görünüyor. Bugün buraya mı geldiniz?")).toBeVisible();
  // Voice was not consented: no microphone, no mode switch; typing works.
  await expect(page.getByRole("button", { name: "Konuşarak cevap ver" })).toHaveCount(0);
  await expect(page.getByRole("radiogroup", { name: "Yanıt şekli" })).toHaveCount(0);
  await expectNoAxeViolations(page, "Sohbet: karşılama");
  await page.getByRole("button", { name: "Evet, buraya geldim" }).click();
  await expect.poll(() => api.posts("/department")[0]).toEqual({ code: "kardiyoloji" });

  // Narrative: the safety line, the open question with spoken examples, typed answer.
  await expect(said(page, /acil yardım hattı değil/)).toBeVisible();
  await expect(said(page, "Bugün sizi buraya ne getirdi?")).toBeVisible();
  await expect(chat.getByText(/Örneğin şöyle diyebilirsiniz/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Gönder" })).toBeDisabled();
  await composer(page).fill(narrativeText);
  await page.getByRole("button", { name: "Gönder" }).click();
  await expect.poll(() => api.posts("/narrative")[0]).toEqual({ text: narrativeText, source: "typed", stt_run_id: null });
  expect(api.posts("/recordings/intake")).toHaveLength(0);

  // What was understood is checked together in one card: a row per fact, one "Evet" for all.
  await expect(said(page, "Anlattıklarınızı şöyle not aldım, lütfen kontrol edin.")).toBeVisible();
  const facts = page.getByRole("group", { name: "Not aldıklarım" });
  await expect(facts.getByRole("listitem")).toHaveCount(3);
  await expect(page.getByText(/Doğru anlamış mıyım/)).toHaveCount(0);
  await expectNoAxeViolations(page, "Sohbet: anlatılanı doğrulama");
  await designShot(page, "chat-facts");
  await facts.getByRole("listitem").nth(2).getByRole("button", { name: "Bunu söylemedim" }).click();
  expect(api.posts("/confirmations")).toHaveLength(0);
  await facts.getByRole("button", { name: "Tamam, böyle kaydet" }).click();
  await expect.poll(() => api.posts("/confirmations").length).toBe(1);
  const decisions = (api.posts("/confirmations")[0] as { decisions: { decision: string }[] }).decisions.map((d) => d.decision);
  expect(decisions).toEqual(["confirm", "confirm", "reject"]);

  // Questions. A tap is the patient's own answer: taken at once, with a receipt and "Düzelt".
  await expect(said(page, /Şimdi birkaç kısa soru soracağım/)).toBeVisible();
  await expect(said(page, "Ağrı kolunuza, çenenize ya da sırtınıza yayılıyor mu?")).toBeVisible();
  await expect(page.getByRole("list", { name: "İlerleme" })).toContainText("Sorular");
  await expect(page.getByRole("list", { name: "İlerleme" })).not.toContainText("4/12");
  await expect(page.getByRole("button", { name: "Bu soruyu geçeyim" })).toHaveCount(0);
  await expectNoAxeViolations(page, "Sohbet: evet/hayır sorusu");
  await designShot(page, "chat-chips");
  await page.getByRole("button", { name: "Hayır", exact: true }).click();
  await expect.poll(() => api.posts("/answers").length).toBe(1);
  expect(api.posts("/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no", mode: "typed", skipped: false });
  await expect(page.getByText(/doğru mu\?/)).toHaveCount(0);

  // Looser words: taken at once with a receipt; no "Yani …" bubble and no card (checked on the summary).
  await expect(said(page, "Bugün kaç miligram aspirin aldınız?")).toBeVisible();
  await expect(chat.locator(".pw-factcard").filter({ hasText: "Not aldım" })).toBeVisible();
  await composer(page).fill("100 tane değil, 100 miligram");
  await composer(page).press("Enter");
  await expect.poll(() => api.posts("/answers")[1]).toMatchObject({ item_id: "med_aspirin_dose", value: 100, text: "100 tane değil, 100 miligram" });
  await expect(page.getByText(/doğru mu\?/)).toHaveCount(0);
  await expect(page.getByRole("group", { name: "Doğru anladım mı?" })).toHaveCount(0);
  await expect(chat.locator(".pw-receipt").last()).toContainText("Not aldım: 100 miligram");
  // Scan once the next question (and its tray) has arrived, not while it enters.
  await expect(said(page, "Ağrıyla birlikte bunlardan hangileri oluyor?")).toBeVisible();
  await expectNoAxeViolations(page, "Sohbet: cevap alındı");
  await designShot(page, "chat-confirm");

  await page.getByRole("button", { name: "Terleme" }).click();
  await page.getByRole("button", { name: "Bulantı" }).click();
  await page.getByRole("button", { name: "Bulantı" }).click();
  await expectNoAxeViolations(page, "Sohbet: çoklu seçim");
  await page.getByRole("button", { name: "Tamam" }).click();
  await expect.poll(() => api.posts("/answers")[2]).toMatchObject({ item_id: "assoc_symptoms", value: ["sweat"] });

  // P8 summary: the "Sorular bitti" milestone never covers the title.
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
  await expect(page.getByText("Teşekkür ederim. Geçmiş olsun. Lütfen sıranızı bekleyin.")).toBeVisible();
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

test("RED: staff are alerted at once; a few core questions under a calm banner, then the RED screen", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", redOnFirstYes: true });
  await api.install(page);
  await page.goto("/");
  await expect(said(page, /kolunuza/)).toBeVisible();
  await page.getByRole("button", { name: "Evet", exact: true }).click();
  // The RED core (owner instruction 2026-12-12): the banner stays up, with stop-and-wait and the staff sign-in.
  const banner = page.getByTestId("red-core-banner");
  await expect(banner.getByText("Görevli geliyor, bu arada birkaç kısa soru")).toBeVisible();
  await expect(banner.getByRole("link", { name: "Görevli onayı" })).toHaveAttribute("href", "/bff/auth/login?intent=red_ack");
  await expect(said(page, /alerjiniz var mı/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Yoruldum, bitir" })).toHaveCount(0);
  await expectNoAxeViolations(page, "RED çekirdek sorular");
  // Reload resumes into the core (server-driven).
  await page.reload();
  await expect(page.getByTestId("red-core-banner")).toBeVisible();
  await page.getByRole("button", { name: "Hayır", exact: true }).click();
  await expect.poll(() => api.posts("/answers").at(-1)).toMatchObject({ item_id: "allergies", value: "no" });
  const alarm = page.getByRole("alertdialog");
  await expect(alarm).toBeVisible();
  await expect(alarm.getByRole("heading", { name: "Lütfen görevliye haber verin" })).toBeVisible();
  const red = api.state().red as { text_tr: string };
  await expect(alarm.getByText(red.text_tr, { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Görevli onayı" })).toHaveAttribute("href", "/bff/auth/login?intent=red_ack");
  // The conversation is gone: no composer, no chips, no "Yoruldum, bitir".
  await expect(page.getByRole("region", { name: "Görüşmemiz" })).toHaveCount(0);
  await expect(page.getByRole("textbox")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Yoruldum, bitir" })).toHaveCount(0);
  await expectNoAxeViolations(page, "P7 Acil");
  await designShot(page, "chat-red");
  // Reload resumes into RED (server-driven, cookie resume).
  await page.reload();
  await expect(page.getByRole("alertdialog")).toBeVisible();
});

test("RED core: 'Durdur, görevliyi bekle' ends the questions at once and shows the RED screen", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "red_core" });
  await api.install(page);
  await page.goto("/");
  await expect(page.getByTestId("red-core-banner")).toBeVisible();
  await page.getByRole("button", { name: "Durdur, görevliyi bekle" }).click();
  await expect.poll(() => api.posts("/red/core/stop")).toHaveLength(1);
  await expect(page.getByRole("alertdialog")).toBeVisible();
  await expect(page.getByRole("textbox")).toHaveCount(0);
});

test("finish early: 'Yoruldum, bitir' asks once, then the server decides what remains", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2" });
  await api.install(page);
  await page.goto("/");
  await expect(said(page, "Bugün kaç miligram aspirin aldınız?")).toBeVisible();
  await page.getByRole("button", { name: "Yoruldum, bitir" }).click();
  const dialog = page.getByRole("dialog", { name: "Şimdi bitirmek ister misiniz?" });
  await expect(dialog).toBeVisible();
  await expectNoAxeViolations(page, "Sohbet: Yoruldum");
  await dialog.getByRole("button", { name: "Evet, bitirelim" }).click();
  await expect.poll(() => api.posts("/finish-early")[0]).toEqual({ reason: "tired" });
  await expect(page.getByRole("heading", { name: "Ön görüşme özetiniz" })).toBeVisible();
});

test("older api: no phrases or interpret endpoint, the booth still talks and reads answers locally", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", legacy: true });
  await api.install(page);
  await page.goto("/");
  await expect(said(page, "Kaldığımız yerden devam edelim.")).toBeVisible();
  // An exact "yok" is a direct answer: no interpret call needed, taken at once.
  await composer(page).fill("yok");
  await composer(page).press("Enter");
  await expect.poll(() => api.posts("/answers")[0]).toMatchObject({ item_id: "cp_radiation_arm", value: "no" });
  await expect(page.locator(".pw-receipt")).toContainText("Not aldım: Hayır");
  // Looser words are read locally and taken with a receipt (checked on the summary at the end).
  await composer(page).fill("100 tane değil, 100 miligram");
  await composer(page).press("Enter");
  await expect.poll(() => api.posts("/answers")[1]).toMatchObject({ item_id: "med_aspirin_dose", value: 100 });
  await expect(page.getByRole("group", { name: "Doğru anladım mı?" })).toHaveCount(0);
});

test("staff call: alerts staff, shows the help sign, and a second call within a minute says staff already know", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_2" });
  await api.install(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Görevli çağır" }).click();
  // A sheet asks first, so a stray tap calls nobody.
  const sheet = page.getByRole("dialog", { name: "Bir görevli çağrılsın mı?" });
  await expect(sheet).toBeVisible();
  await expectNoAxeViolations(page, "Görevli çağır (onay)");
  expect(api.posts("/staff-call")).toHaveLength(0);
  await sheet.getByRole("button", { name: "Evet, çağır" }).click();
  await expect.poll(() => api.posts("/staff-call")).toEqual([{ reason: "patient_request" }]);
  const dialog = page.getByRole("dialog", { name: "Bir görevliye haber verin" });
  await expect(dialog.getByText("Görevliye haber verdik, birazdan yanınızda olacak.")).toBeVisible();
  await expect(dialog.getByText("Hasta yardım istiyor")).toBeVisible();
  await expectNoAxeViolations(page, "Görevli çağır");
  await designShot(page, "chat-staffcall");
  await dialog.getByRole("button", { name: "Tamam, devam edelim" }).click();
  await expect(dialog).toHaveCount(0);
  // The header now says staff are on the way; telling them again within a minute is rate limited (429).
  await page.getByRole("button", { name: "Görevli geliyor" }).click();
  await expect(dialog.getByText("Görevliye zaten haber verdik, birazdan yanınızda olacak.")).toBeVisible();
  await dialog.getByRole("button", { name: "Bir daha haber ver" }).click();
  await expect.poll(() => api.posts("/staff-call")).toHaveLength(2);
  await expect(dialog.getByText("Görevliye zaten haber verdik, birazdan yanınızda olacak.")).toBeVisible();
  await dialog.getByRole("button", { name: "Tamam, devam edelim" }).click();
  // A reload resumes with the call in the session state.
  await page.reload();
  await expect(page.getByRole("button", { name: "Görevli geliyor" })).toBeVisible();
});

test("“Düzelt” on a receipt: the question again inline, PUT; a correction to a red flag raises RED", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1", redOnCorrectionYes: true });
  await api.install(page);
  await page.goto("/");
  await expect(said(page, /kolunuza/)).toBeVisible();
  await page.getByRole("button", { name: "Hayır", exact: true }).click();
  await expect(said(page, "Bugün kaç miligram aspirin aldınız?")).toBeVisible();
  const card = page.locator(".pw-factcard").first();
  await card.getByRole("button", { name: /düzelt$/ }).click();
  await expect(said(page, "Tabii, bu cevabı birlikte düzeltelim.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Vazgeç" })).toBeVisible();
  await expectNoAxeViolations(page, "Sohbet: Düzelt");
  await designShot(page, "chat-fix");
  // A tapped correction is the patient's own choice: sent at once.
  await page.getByRole("button", { name: "Evet", exact: true }).click();
  await expect.poll(() => api.puts("/answers/cp_radiation_arm")[0]).toMatchObject({ value: "yes", mode: "typed", client_ts: expect.any(String) });
  // RED: the core questions first (staff already alerted), the RED screen once the patient stops them.
  await expect(page.getByTestId("red-core-banner")).toBeVisible();
  await page.getByRole("button", { name: "Durdur, görevliyi bekle" }).click();
  await expect(page.getByRole("alertdialog")).toBeVisible();
  await expect(page.getByRole("textbox")).toHaveCount(0);
});

test("“Düzelt” on a receipt: corrected in place, then back to the waiting question", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "question_1" });
  await api.install(page);
  await page.goto("/");
  await expect(said(page, /kolunuza/)).toBeVisible();
  await page.getByRole("button", { name: "Hayır", exact: true }).click();
  await expect(said(page, "Bugün kaç miligram aspirin aldınız?")).toBeVisible();
  await page.locator(".pw-factcard").getByRole("button", { name: /düzelt$/ }).click();
  await composer(page).fill("bilmiyorum");
  await composer(page).press("Enter");
  await expect(said(page, "Düzelttim, teşekkür ederim.")).toBeVisible();
  await expect(page.locator(".pw-factcard")).toContainText("Düzeltildi");
  await expect(said(page, "Bugün kaç miligram aspirin aldınız?")).toBeVisible();
  expect(api.puts("/answers/cp_radiation_arm")).toEqual([expect.objectContaining({ value: "unknown" })]);
  expect(api.posts("/answers")).toHaveLength(1);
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
  await expect(said(page, /kolunuza/)).toBeVisible();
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
  await expect(said(page, /aspirin/)).toBeVisible();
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

test("low vision: booth text is at least 18 px, chat bubbles 20 px, and 'Yazıyı büyüt' scales both", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "consent" });
  await api.install(page);
  await page.goto("/");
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
  // The intro first, then consent: both keep every text at 18 px or more.
  await expect(page.getByText("Adım 1 / 3")).toBeVisible();
  await page.waitForTimeout(500);
  const intro = await smallest();
  expect(intro?.px, intro?.text).toBeGreaterThanOrEqual(18);
  await page.getByRole("button", { name: "Hemen başla" }).click();
  await expect(page.getByRole("heading", { name: "Bilgilendirme ve onay" })).toBeVisible();
  await page.waitForTimeout(500);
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
  await page.getByRole("button", { name: "Evet, buraya geldim" }).click();
  const prompt = said(page, "Bugün sizi buraya ne getirdi?");
  await expect(prompt).toBeVisible();
  expect(await prompt.evaluate((el) => parseFloat(getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(25);
  // The glass header and composer keep their size so the conversation keeps the room.
  const head = await page.locator(".pw-top--chat").boundingBox();
  const dock = await page.locator(".pw-composer").boundingBox();
  expect(head && dock && head.height + dock.height).toBeLessThanOrEqual(900 * 0.4);
  await shot(page, "chat-large-text");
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

for (const ticked of [true, false]) {
  test(`research: the consent tick ${ticked ? "brings" : "without it, no"} research question after signing`, async ({ page }) => {
    // Live bug: the tick never reached the api, so the research screen never followed the signature.
    const api = new FixtureApi({ resumeAt: "consent", research: true, afterConsent: "summary" });
    await api.install(page);
    await page.goto("/");
    await page.getByRole("button", { name: "Hemen başla" }).click();
    await expect(page.getByRole("heading", { name: "Bilgilendirme ve onay" })).toBeVisible();
    const tick = page.getByRole("checkbox", { name: /bilimsel araştırmada kullanılmasına/ });
    await expect(tick).not.toBeChecked(); // opt-in: never pre-checked
    await page.getByRole("checkbox", { name: /Sağlık bilgilerimin/ }).check();
    if (ticked) await tick.check();
    await page.getByRole("button", { name: "Devam et" }).click();
    await expect.poll(() => api.posts("/consent")[0]).toMatchObject({ scopes: ["health_data_processing"] });
    // A wish, never a research consent in the ledger: the research scope is not sent.
    expect((api.posts("/consent")[0] as Record<string, unknown>).research_interest).toBe(ticked ? true : undefined);

    await expect(page.getByRole("heading", { name: "Ön görüşme özetiniz" })).toBeVisible();
    await page.getByRole("button", { name: "Hepsi doğru, onaylıyorum" }).click();
    await expect(page.getByRole("heading", { name: "Lütfen bu metni okuyup kontrol edin" })).toBeVisible();
    await attestAndSign(page);
    await expect(page.getByRole("heading", { name: "Özetiniz imzalandı" })).toBeVisible();
    await page.getByRole("button", { name: "Devam" }).click();

    const research = page.getByRole("heading", { name: "Bilimsel araştırmaya katılmak ister misiniz?" });
    if (!ticked) {
      await expect(page.getByRole("heading", { name: "Teşekkür ederiz" })).toBeVisible();
      await expect(research).toHaveCount(0);
      expect(api.posts("/research")).toHaveLength(0);
      return;
    }
    await expect(research).toBeVisible();
    // Its own consent, unchecked; what is kept is anonymised.
    await expect(page.getByText("Ses kaydınız, tanınmamanız için yapay bir sese dönüştürülür.")).toBeVisible();
    await expect(page.getByRole("checkbox", { name: /^Kimliğim gizlenmiş bir kopyanın araştırma için saklanmasını kabul ediyorum/ })).not.toBeChecked();
    await expect(page.getByRole("button", { name: "Katılıyorum" })).toBeDisabled();
    await page.getByRole("button", { name: "Katılmak istemiyorum" }).click();
    await expect(page.getByRole("heading", { name: "Teşekkür ederiz" })).toBeVisible();
    expect(api.posts("/research")).toEqual([{ consent: false }]);
  });
}

test("readback 'Dinle': the sentence being read is highlighted, followed, and cleared at the end", async ({ page }) => {
  // The fixture clip is 2 s of silence: the read-along walks the five sentences by the clip's own clock.
  const api = new FixtureApi({ resumeAt: "readback", clips: true });
  await api.install(page);
  // 'Dinle' is offered only with the AI / abroad consent (owner decision, G3).
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"]));
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Lütfen bu metni okuyup kontrol edin" })).toBeVisible();
  const current = page.locator('.pw-readback-text [aria-current="true"]');
  await expect(current).toHaveCount(0);
  // Record every sentence that is highlighted: a five-sentence walk of a 2 s clip is too quick to poll.
  await page.evaluate(() => {
    const seen: string[] = [];
    (window as unknown as { __readAlong: string[] }).__readAlong = seen;
    const root = document.querySelector(".pw-readback-text")!;
    new MutationObserver(() => {
      const el = root.querySelector('[aria-current="true"]');
      const text = el?.textContent?.trim() ?? "";
      if (text && seen[seen.length - 1] !== text) seen.push(text);
    }).observe(root, { subtree: true, attributes: true, attributeFilter: ["aria-current"] });
  });
  await page.getByRole("button", { name: "Dinle" }).click();
  await expect(current).toHaveText("İki gündür göğsümde baskı gibi bir ağrı var.");
  await expect(current).toHaveCount(0, { timeout: 5000 });
  const seen = await page.evaluate(() => (window as unknown as { __readAlong: string[] }).__readAlong);
  expect(seen[0]).toBe("İki gündür göğsümde baskı gibi bir ağrı var.");
  expect(seen[seen.length - 1]).toBe("Ağrıyla birlikte terleme oluyor.");
  expect(seen).toHaveLength(5);
  await expect(page.getByRole("button", { name: "Dinle" })).toBeVisible();
  // The server builds the read-back text: the booth posts no text, and nothing to the generic /tts.
  expect(api.posts("/summary/tts")).toEqual([{}]);
  expect(api.posts("/api/v1/tts")).toHaveLength(0);
});
