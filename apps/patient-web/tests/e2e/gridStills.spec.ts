import { expect, test } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { FixtureApi } from "./fixtureApi";

/**
 * PROOF ONLY (C-ICONS, v1.0.1, owner rule 2026-12-26): stills of answer grids that mix real animated pictures with
 * label-only cards, and grids of labels alone, at laptop and portrait-kiosk size, for the owner's look before v1.0.1
 * ships. Texts and codes are the signed pack ones; the picture each card gets comes from the app's own mapping.
 */
const OUT = "test-results/grid-stills";
const SIZES = { laptop: { width: 1440, height: 900 }, kiosk: { width: 1080, height: 1920 } } as const;
type Q = { group: "mixed" | "labels"; item_id: string; kind: string; label_tr: string; options: [string, string][] };
const QS: Q[] = [
  { group: "mixed", item_id: "digestive_symptoms", kind: "multi_choice", label_tr: "Şu şikâyetlerden hangileri var?", options: [["nausea", "Bulantı"], ["vomiting", "Kusma"], ["diarrhoea", "İshal"], ["constipation", "Kabızlık"], ["none", "Hiçbiri"]] },
  { group: "mixed", item_id: "chronic_conditions", kind: "multi_choice", label_tr: "Uzun süreli bir hastalığınız var mı?", options: [["diabetes", "Şeker hastalığı"], ["hypertension", "Yüksek tansiyon"], ["kidney", "Böbrek hastalığı"], ["liver", "Karaciğer hastalığı"], ["other_chronic", "Başka uzun süreli bir hastalık"], ["none", "Hiçbiri"]] },
  { group: "mixed", item_id: "gyn_contraception", kind: "single_choice", label_tr: "Bir korunma yöntemi kullanıyor musunuz?", options: [["yok", "Kullanmıyorum"], ["hap", "Hap"], ["spiral", "Spiral"], ["kondom", "Prezervatif"], ["igne_cubuk", "İğne ya da kola takılan çubuk"], ["diger", "Başka bir yöntem"]] },
  { group: "mixed", item_id: "sputum", kind: "single_choice", label_tr: "Balgamınız var mı?", options: [["none", "Balgam çıkmıyor"], ["clear", "Beyaz ya da renksiz"], ["coloured", "Sarı ya da yeşil"]] },
  { group: "labels", item_id: "pain_location", kind: "single_choice", label_tr: "Ağrınız nerede?", options: [["back", "Bel"], ["neck", "Boyun"], ["shoulder", "Omuz"], ["knee", "Diz"], ["hip", "Kalça"], ["hand_wrist", "El veya el bileği"], ["foot_ankle", "Ayak veya ayak bileği"], ["other", "Başka bir yer"]] },
  { group: "labels", item_id: "ear_side", kind: "single_choice", label_tr: "Hangi kulağınız?", options: [["sag", "Sağ kulağı"], ["sol", "Sol kulağı"], ["iki", "İki kulağı da"]] },
  { group: "labels", item_id: "cp_radiation", kind: "single_choice", label_tr: "Ağrı bir yere yayılıyor mu?", options: [["left_arm", "Sol kola"], ["right_arm", "Sağ kola"], ["both_arms", "İki kola da"], ["jaw", "Çeneye veya boyna"], ["back", "Sırta"], ["none", "Yayılmıyor"]] },
  { group: "labels", item_id: "blood_group", kind: "single_choice", label_tr: "Kan grubunuz nedir?", options: [["a_rh_pozitif", "A Rh pozitif"], ["a_rh_negatif", "A Rh negatif"], ["b_rh_pozitif", "B Rh pozitif"], ["b_rh_negatif", "B Rh negatif"], ["ab_rh_pozitif", "AB Rh pozitif"], ["ab_rh_negatif", "AB Rh negatif"], ["sifir_rh_pozitif", "Sıfır Rh pozitif"], ["sifir_rh_negatif", "Sıfır Rh negatif"]] },
];

for (const [size, viewport] of Object.entries(SIZES)) {
  for (const q of QS) {
    test(`grid still ${q.group} ${q.item_id} (${size})`, async ({ browser }) => {
      test.setTimeout(120_000);
      const ctx = await browser.newContext({ viewport, hasTouch: viewport.width < 1200, locale: "tr-TR", serviceWorkers: "block" });
      const page = await ctx.newPage();
      const firstQuestion = { item_id: q.item_id, kind: q.kind, label_tr: q.label_tr, options: q.options.map(([code, text_tr]) => ({ code, text_tr })) };
      await new FixtureApi({ resumeAt: "question_1", firstQuestion, presentation: { host: { intro_lines: [] } } }).install(page);
      await page.addInitScript(() => {
        window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"]));
      });
      await page.goto("/");
      await expect(page.locator("button.sg-opt").first()).toBeVisible({ timeout: 60_000 });
      await page.waitForTimeout(1500);
      await page.evaluate(async () => {
        const finite = document.getAnimations().filter((a) => (a.effect?.getComputedTiming().iterations ?? 1) !== Infinity && a.playState !== "finished");
        await Promise.race([Promise.allSettled(finite.map((a) => a.finished)), new Promise((r) => setTimeout(r, 8000))]);
      });
      await page.waitForTimeout(200);
      const counts = await page.evaluate(() => ({
        cards: document.querySelectorAll("button.sg-opt").length,
        pictures: document.querySelectorAll("button.sg-opt .sg-well").length,
        plain: document.querySelectorAll("button.sg-opt.sg-opt--plain").length,
      }));
      console.log("STILL " + JSON.stringify({ size, ...q, options: undefined, ...counts }));
      mkdirSync(OUT, { recursive: true });
      await page.screenshot({ path: `${OUT}/${q.group}-${q.item_id}-${size}.png` });
      if (q.group === "labels") expect(counts.pictures, "label-only grid has no picture").toBe(0);
      else expect(counts.pictures, "mixed grid has some pictures").toBeGreaterThan(0);
      await ctx.close();
    });
  }
}
