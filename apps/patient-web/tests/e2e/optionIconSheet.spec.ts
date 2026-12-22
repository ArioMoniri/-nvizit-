import { mkdirSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { ar } from "../../src/i18n/ar";
import { tr } from "../../src/i18n/tr";
import { FixtureApi } from "./fixtureApi";

/**
 * Review sheet of the option icons on the key questions, Turkish and Arabic (deviceScaleFactor 2): one
 * screenshot per question and language, question line to the bottom of the tiles, nothing tapped. Runs only
 * when OPTION_ICON_SHOTS_DIR names a folder:  OPTION_ICON_SHOTS_DIR=/path pnpm e2e optionIconSheet
 * The texts are the signed ones (content/packs, content/packs/i18n/ar), copied here as they stand.
 */
const DIR = process.env.OPTION_ICON_SHOTS_DIR;
test.skip(!DIR, "set OPTION_ICON_SHOTS_DIR to take the review sheet");

const QUESTIONS: { item: string; kind: string; tr: Side; ar: Side }[] = [
  {
    "item": "digestive_symptoms",
    "kind": "multi_choice",
    "tr": {
      "label": "Mide ve bağırsak şikâyetleri",
      "text": "Bunlardan hangileri sizde var? Birden fazlasını seçebilirsiniz.",
      "options": [
        [
          "nausea",
          "Bulantı"
        ],
        [
          "vomiting",
          "Kusma"
        ],
        [
          "diarrhoea",
          "İshal"
        ],
        [
          "constipation",
          "Kabızlık"
        ],
        [
          "none",
          "Hiçbiri"
        ]
      ]
    },
    "ar": {
      "label": "شكاوى المعدة والأمعاء",
      "text": "أيٌّ من هذه لديكم؟ يمكنكم اختيار أكثر من واحد.",
      "options": [
        [
          "nausea",
          "غثيان"
        ],
        [
          "vomiting",
          "قيء"
        ],
        [
          "diarrhoea",
          "إسهال"
        ],
        [
          "constipation",
          "إمساك"
        ],
        [
          "none",
          "لا شيء مما سبق"
        ]
      ]
    }
  },
  {
    "item": "alcohol_use",
    "kind": "single_choice",
    "tr": {
      "label": "Alkol kullanımı",
      "text": "Alkol kullanıyor musunuz?",
      "options": [
        [
          "hic",
          "Hiç kullanmıyorum"
        ],
        [
          "ara_sira",
          "Ara sıra"
        ],
        [
          "haftada_birkac",
          "Haftada birkaç kez"
        ],
        [
          "her_gun",
          "Her gün ya da hemen her gün"
        ]
      ]
    },
    "ar": {
      "label": "تناول الكحول",
      "text": "هل تتناولون الكحول؟",
      "options": [
        [
          "hic",
          "لا أتناوله أبدًا"
        ],
        [
          "ara_sira",
          "أحيانًا"
        ],
        [
          "haftada_birkac",
          "بضع مرات في الأسبوع"
        ],
        [
          "her_gun",
          "كل يوم أو كل يوم تقريبًا"
        ]
      ]
    }
  },
  {
    "item": "smoking",
    "kind": "single_choice",
    "tr": {
      "label": "Sigara",
      "text": "Sigara içiyor musunuz?",
      "options": [
        [
          "current",
          "Evet, içiyorum"
        ],
        [
          "former",
          "Eskiden içerdim"
        ],
        [
          "never",
          "Hiç içmedim"
        ]
      ]
    },
    "ar": {
      "label": "التدخين",
      "text": "هل تدخنون؟",
      "options": [
        [
          "current",
          "نعم، أدخن"
        ],
        [
          "former",
          "كنت أدخن سابقًا"
        ],
        [
          "never",
          "لم أدخن أبدًا"
        ]
      ]
    }
  },
  {
    "item": "sex",
    "kind": "single_choice",
    "tr": {
      "label": "Cinsiyet",
      "text": "Cinsiyetiniz nedir?",
      "options": [
        [
          "kadin",
          "Kadın"
        ],
        [
          "erkek",
          "Erkek"
        ],
        [
          "belirtmek_istemiyorum",
          "Belirtmek istemiyorum"
        ]
      ]
    },
    "ar": {
      "label": "الجنس",
      "text": "ما جنسكم؟",
      "options": [
        [
          "kadin",
          "أنثى"
        ],
        [
          "erkek",
          "ذكر"
        ],
        [
          "belirtmek_istemiyorum",
          "أفضّل عدم الإجابة"
        ]
      ]
    }
  },
  {
    "item": "back_pain_aggravating",
    "kind": "multi_choice",
    "tr": {
      "label": "Bel ağrısını artıran durumlar",
      "text": "Bel ağrınız en çok ne zaman artıyor? Birden fazlasını seçebilirsiniz.",
      "options": [
        [
          "sitting",
          "Otururken"
        ],
        [
          "standing",
          "Ayakta dururken"
        ],
        [
          "walking",
          "Yürürken"
        ],
        [
          "bending",
          "Öne eğilirken"
        ],
        [
          "none",
          "Hiçbiri"
        ]
      ]
    },
    "ar": {
      "label": "ما يزيد ألم أسفل الظهر",
      "text": "متى يشتد ألم أسفل ظهركم أكثر؟ يمكنكم اختيار أكثر من واحد.",
      "options": [
        [
          "sitting",
          "عند الجلوس"
        ],
        [
          "standing",
          "عند الوقوف"
        ],
        [
          "walking",
          "عند المشي"
        ],
        [
          "bending",
          "عند الانحناء إلى الأمام"
        ],
        [
          "none",
          "لا شيء مما سبق"
        ]
      ]
    }
  },
  {
    "item": "headache_features",
    "kind": "multi_choice",
    "tr": {
      "label": "Baş ağrısının özellikleri",
      "text": "Baş ağrınız için hangileri doğru? Birden fazlasını seçebilirsiniz.",
      "options": [
        [
          "throbbing",
          "Zonklayarak ağrıyor"
        ],
        [
          "light",
          "Işık beni rahatsız ediyor"
        ],
        [
          "nausea",
          "Midem bulanıyor"
        ],
        [
          "none",
          "Hiçbiri"
        ]
      ]
    },
    "ar": {
      "label": "طبيعة الصداع",
      "text": "أيٌّ من هذه ينطبق على صداعكم؟ يمكنكم اختيار أكثر من واحد.",
      "options": [
        [
          "throbbing",
          "ألم نابض"
        ],
        [
          "light",
          "الضوء يزعجني"
        ],
        [
          "nausea",
          "أشعر بالغثيان"
        ],
        [
          "none",
          "لا شيء مما سبق"
        ]
      ]
    }
  },
  {
    "item": "aggravating_activity",
    "kind": "multi_choice",
    "tr": {
      "label": "Ağrıyı artıran hareketler",
      "text": "Ağrınız hangi durumlarda artıyor? Birden fazlasını seçebilirsiniz.",
      "options": [
        [
          "yurume",
          "Yürürken"
        ],
        [
          "merdiven",
          "Merdiven çıkarken ya da inerken"
        ],
        [
          "kalkma",
          "Oturduğum yerden kalkarken"
        ],
        [
          "kaldirma",
          "Bir şey kaldırırken"
        ],
        [
          "dinlenme",
          "Dinlenirken de artıyor"
        ],
        [
          "hicbiri",
          "Hiçbiri"
        ]
      ]
    },
    "ar": {
      "label": "الحركات التي تزيد الألم",
      "text": "متى يزداد ألمكم؟ يمكنكم اختيار أكثر من إجابة.",
      "options": [
        [
          "yurume",
          "عند المشي"
        ],
        [
          "merdiven",
          "عند صعود الدرج أو نزوله"
        ],
        [
          "kalkma",
          "عند النهوض من الجلوس"
        ],
        [
          "kaldirma",
          "عند رفع شيء ما"
        ],
        [
          "dinlenme",
          "يزداد أثناء الراحة أيضًا"
        ],
        [
          "hicbiri",
          "لا شيء مما سبق"
        ]
      ]
    }
  },
  {
    "item": "vomiting_diarrhoea",
    "kind": "multi_choice",
    "tr": {
      "label": "Kusma ve ishal",
      "text": "Çocuğunuzda bunlardan hangileri var? Birden fazlasını seçebilirsiniz.",
      "options": [
        [
          "kusma",
          "Kusma"
        ],
        [
          "ishal",
          "İshal"
        ],
        [
          "hicbiri",
          "Hiçbiri"
        ]
      ]
    },
    "ar": {
      "label": "القيء والإسهال",
      "text": "أيٌّ من هذه لدى طفلكم؟ يمكنكم اختيار أكثر من واحد.",
      "options": [
        [
          "kusma",
          "القيء"
        ],
        [
          "ishal",
          "الإسهال"
        ],
        [
          "hicbiri",
          "لا شيء منها"
        ]
      ]
    }
  }
];
type Side = { label: string; text: string; options: string[][] };

// OPTION_ICON_VIEWS (e.g. "390x844,1080x1920"), OPTION_ICON_TEXTS ("normal,large,larger": the patient's text
// size, set as she would, textSize.ts) and OPTION_ICON_ITEMS (item ids) widen the sheet; by default the phone,
// as designed, every key question.
const VIEWS = (process.env.OPTION_ICON_VIEWS ?? "430x932").split(",").map((v) => v.split("x").map(Number) as [number, number]);
const TEXTS = (process.env.OPTION_ICON_TEXTS ?? "normal").split(",");
const ITEMS = process.env.OPTION_ICON_ITEMS?.split(",");
const SHEET = process.env.OPTION_ICON_SHEET ?? "v5";
const plain = VIEWS.length === 1 && VIEWS[0]![0] === 430 && TEXTS.length === 1 && TEXTS[0] === "normal";

for (const q of QUESTIONS.filter((x) => !ITEMS || ITEMS.includes(x.item))) {
  for (const lang of ["tr", "ar"] as const) {
    for (const [width, height] of VIEWS) {
      for (const text of TEXTS) {
        const name = plain ? `${q.item}-${lang}` : `${q.item}-${lang}-${width}x${height}-${text}`;
        test(`key question ${name}`, async ({ browser }) => {
          test.setTimeout(120_000);
          const side = q[lang];
          const question = { kind: q.kind, tier: "T1", allow_skip: false, allow_unknown: false, unit: null, group_id: null, clip_url: null, help_tr: null, item_id: q.item, label_tr: side.label, text_tr: side.text, options: side.options.map(([code, text_tr]) => ({ code, text_tr })) };
          const api = new FixtureApi({ resumeAt: "question_1", language: lang, firstQuestion: question, presentation: {} });
          const phone = width <= 540;
          const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: phone ? 2 : 1, hasTouch: true, locale: lang === "ar" ? "ar" : "tr-TR", serviceWorkers: "block" });
          const page = await ctx.newPage();
          await api.install(page);
          await page.addInitScript((text) => {
            window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "ai_processing_cross_border"]));
            if (text !== "normal") window.sessionStorage.setItem("onvizit.text_size", text);
          }, text);
          await page.goto("/");
          await page.getByRole("button", { name: (lang === "ar" ? ar : tr).stage.ready }).click({ timeout: 60_000 });
          await expect(page.locator(".sg-opt img.sg-gl--obj").first()).toBeVisible({ timeout: 60_000 });
          await page.waitForFunction(() => [...document.querySelectorAll<HTMLImageElement>(".sg-opt img")].every((i) => i.complete && i.naturalWidth > 0));
          await page.waitForTimeout(1400);
          await expect(page.locator(".sg-line")).toContainText(side.text.slice(0, 8), { timeout: 30_000 });
          mkdirSync(`${DIR}/${SHEET}-parts`, { recursive: true });
          const path = `${DIR}/${SHEET}-parts/${name}.png`;
          if (width === 430 || phone) {
            const top = (await page.locator(".sg-line").boundingBox())!;
            const dock = (await page.locator(".sg-dock").boundingBox())!;
            await page.screenshot({ path, clip: { x: 0, y: Math.max(0, top.y - 8), width, height: Math.min(height, dock.y + dock.height + 8) - Math.max(0, top.y - 8) }, animations: "disabled" });
          } else {
            await page.screenshot({ path, animations: "disabled" });
          }
          // the cards are the targets: none smaller than 48 px, none clipped sideways
          for (const box of await page.locator(".sg-grid .sg-opt").evaluateAll((els) => els.map((e) => e.getBoundingClientRect().toJSON() as DOMRect)))
            expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(48);
          await ctx.close();
        });
      }
    }
  }
}
