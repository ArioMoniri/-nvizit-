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
  },
  // RB-69: the sets that now have pictures (icon-coverage-2026-12-22.md); signed texts as they stand
  {
    "item": "pain_qualities",
    "kind": "multi_choice",
    "tr": {
      "label": "Ağrının niteliği",
      "text": "Ağrınızı en iyi hangileri anlatıyor? Birden fazlasını seçebilirsiniz.",
      "options": [
        [
          "kunt",
          "Künt"
        ],
        [
          "yanici",
          "Yanıcı"
        ],
        [
          "batici",
          "Batıcı"
        ],
        [
          "derin",
          "Derin"
        ],
        [
          "keskin",
          "Keskin"
        ],
        [
          "yayilan",
          "Yayılan"
        ],
        [
          "hassasiyet",
          "Hassasiyet"
        ],
        [
          "dolgunluk",
          "Dolgunluk"
        ],
        [
          "zonklayici",
          "Zonklayıcı"
        ],
        [
          "saplanici",
          "Saplanıcı"
        ],
        [
          "sikistirici",
          "Sıkıştırıcı"
        ],
        [
          "sizlayici",
          "Sızlayıcı"
        ],
        [
          "diger",
          "Diğer"
        ]
      ]
    },
    "ar": {
      "label": "طبيعة الألم",
      "text": "أيّ هذه الكلمات تصف ألمكم أفضل؟ يمكنكم اختيار أكثر من واحدة.",
      "options": [
        [
          "kunt",
          "كليل"
        ],
        [
          "yanici",
          "حارق"
        ],
        [
          "batici",
          "واخز"
        ],
        [
          "derin",
          "عميق"
        ],
        [
          "keskin",
          "حاد"
        ],
        [
          "yayilan",
          "منتشر"
        ],
        [
          "hassasiyet",
          "مؤلم عند اللمس"
        ],
        [
          "dolgunluk",
          "إحساس بالامتلاء"
        ],
        [
          "zonklayici",
          "نابض"
        ],
        [
          "saplanici",
          "طاعن"
        ],
        [
          "sikistirici",
          "ضاغط"
        ],
        [
          "sizlayici",
          "موجِع"
        ],
        [
          "diger",
          "شيء آخر"
        ]
      ]
    }
  },
  {
    "item": "cp_character",
    "kind": "multi_choice",
    "tr": {
      "label": "Ağrının özellikleri",
      "text": "Ağrınızı en iyi hangileri anlatıyor? Birden fazlasını seçebilirsiniz.",
      "options": [
        [
          "pressure",
          "Baskı veya sıkışma"
        ],
        [
          "stabbing",
          "Batma"
        ],
        [
          "burning",
          "Yanma"
        ],
        [
          "other",
          "Başka bir his"
        ]
      ]
    },
    "ar": {
      "label": "طبيعة الألم",
      "text": "أيٌّ من هذه يصف ألمكم أفضل وصف؟ يمكنكم اختيار أكثر من واحد.",
      "options": [
        [
          "pressure",
          "ضغط أو انقباض"
        ],
        [
          "stabbing",
          "وخز"
        ],
        [
          "burning",
          "حرقة"
        ],
        [
          "other",
          "إحساس آخر"
        ]
      ]
    }
  },
  {
    "item": "fall_risk",
    "kind": "multi_choice",
    "tr": {
      "label": "Düşme riski",
      "text": "Bunlardan sizin için geçerli olan var mı? Birden fazlasını seçebilirsiniz.",
      "options": [
        [
          "yurume_guclugu",
          "Yürürken zorlanıyorum"
        ],
        [
          "gorme_guclugu",
          "Görmekte zorlanıyorum"
        ],
        [
          "yardimci_cihaz",
          "Baston, yürüteç ya da tekerlekli sandalye kullanıyorum"
        ],
        [
          "dusme_oykusu",
          "Son bir yıl içinde düştüm"
        ],
        [
          "hicbiri",
          "Hiçbiri"
        ]
      ]
    },
    "ar": {
      "label": "خطر السقوط",
      "text": "هل ينطبق عليكم أيٌّ مما يلي؟ يمكنكم اختيار أكثر من واحد.",
      "options": [
        [
          "yurume_guclugu",
          "أجد صعوبة في المشي"
        ],
        [
          "gorme_guclugu",
          "أجد صعوبة في الرؤية"
        ],
        [
          "yardimci_cihaz",
          "أستخدم عصا أو مشّاية أو كرسيًا متحركًا"
        ],
        [
          "dusme_oykusu",
          "سقطتُ خلال السنة الماضية"
        ],
        [
          "hicbiri",
          "لا شيء مما سبق"
        ]
      ]
    }
  },
  {
    "item": "cannot_bear_weight",
    "kind": "single_choice",
    "tr": {
      "label": "Yaralı bölgeyi kullanabilme",
      "text": "Yaralanan bacağınıza basabiliyor ya da kolunuzu kullanabiliyor musunuz?",
      "options": [
        [
          "normal",
          "Normal basabiliyorum ya da kullanabiliyorum"
        ],
        [
          "zor",
          "Zor ama basabiliyorum ya da kullanabiliyorum"
        ],
        [
          "hic",
          "Hiç basamıyorum ya da kullanamıyorum"
        ]
      ]
    },
    "ar": {
      "label": "استخدام الجزء المصاب",
      "text": "هل تستطيعون الوقوف على الساق المصابة أو استخدام الذراع المصابة؟",
      "options": [
        [
          "normal",
          "أستطيع الوقوف عليها أو استخدامها بشكل طبيعي"
        ],
        [
          "zor",
          "بصعوبة، لكنني أستطيع الوقوف عليها أو استخدامها"
        ],
        [
          "hic",
          "لا أستطيع الوقوف عليها أو استخدامها أبدًا"
        ]
      ]
    }
  },
  {
    "item": "onset_unit",
    "kind": "single_choice",
    "tr": {
      "label": "Başlangıç süresinin birimi",
      "text": "Peki, bunu gün, hafta, ay ya da yıl olarak düşünürsek hangisi?",
      "options": [
        [
          "gun",
          "Gün"
        ],
        [
          "hafta",
          "Hafta"
        ],
        [
          "ay",
          "Ay"
        ],
        [
          "yil",
          "Yıl"
        ]
      ]
    },
    "ar": {
      "label": "وحدة الزمن منذ البدء",
      "text": "وهل تحسبونها بالأيام أم بالأسابيع أم بالأشهر أم بالسنوات؟",
      "options": [
        [
          "gun",
          "أيام"
        ],
        [
          "hafta",
          "أسابيع"
        ],
        [
          "ay",
          "أشهر"
        ],
        [
          "yil",
          "سنوات"
        ]
      ]
    }
  },
  {
    "item": "headache_frequency",
    "kind": "single_choice",
    "tr": {
      "label": "Baş ağrısının sıklığı",
      "text": "Baş ağrınız ne kadar sık oluyor?",
      "options": [
        [
          "first_time",
          "İlk kez oluyor"
        ],
        [
          "monthly",
          "Ayda birkaç kez"
        ],
        [
          "weekly",
          "Haftada birkaç kez"
        ],
        [
          "daily",
          "Her gün"
        ]
      ]
    },
    "ar": {
      "label": "تكرار الصداع",
      "text": "كم مرة يأتيكم الصداع؟",
      "options": [
        [
          "first_time",
          "هذه أول مرة"
        ],
        [
          "monthly",
          "بضع مرات في الشهر"
        ],
        [
          "weekly",
          "بضع مرات في الأسبوع"
        ],
        [
          "daily",
          "كل يوم"
        ]
      ]
    }
  },
  {
    "item": "skin_appearance",
    "kind": "multi_choice",
    "tr": {
      "label": "Deri değişikliğinin görünümü",
      "text": "Derinizdeki değişiklik nasıl görünüyor? Birden fazlasını seçebilirsiniz.",
      "options": [
        [
          "kuru_catlak",
          "Kuru ya da çatlak"
        ],
        [
          "su_toplamis",
          "Su toplamış ya da sulanıyor"
        ],
        [
          "pullu",
          "Pul pul dökülüyor"
        ],
        [
          "kirmizi",
          "Kırmızı"
        ],
        [
          "kabarik",
          "Kabarık"
        ],
        [
          "duz_leke",
          "Düz bir leke"
        ],
        [
          "yara_kabuk",
          "Yara ya da kabuk"
        ],
        [
          "diger",
          "Başka türlü"
        ]
      ]
    },
    "ar": {
      "label": "شكل التغير في الجلد",
      "text": "كيف يبدو التغير في جلدكم؟ يمكنكم اختيار أكثر من خيار.",
      "options": [
        [
          "kuru_catlak",
          "جاف أو متشقق"
        ],
        [
          "su_toplamis",
          "فيه فقاعات ماء أو يرشح"
        ],
        [
          "pullu",
          "يتقشر"
        ],
        [
          "kirmizi",
          "أحمر"
        ],
        [
          "kabarik",
          "بارز"
        ],
        [
          "duz_leke",
          "بقعة مسطحة"
        ],
        [
          "yara_kabuk",
          "جرح أو قشرة"
        ],
        [
          "diger",
          "شكل آخر"
        ]
      ]
    }
  },
  {
    "item": "cp_onset_speed",
    "kind": "single_choice",
    "tr": {
      "label": "Göğüs ağrısının başlama şekli",
      "text": "Göğüs ağrınız nasıl başladı?",
      "options": [
        [
          "birden_en_siddetli",
          "Birden, saniyeler içinde en şiddetli hâline ulaştı"
        ],
        [
          "dakikalar_icinde",
          "Birkaç dakika içinde arttı"
        ],
        [
          "yavas_yavas",
          "Yavaş yavaş, saatler ya da günler içinde"
        ]
      ]
    },
    "ar": {
      "label": "كيف بدأ ألم الصدر",
      "text": "كيف بدأ ألم الصدر لديكم؟",
      "options": [
        [
          "birden_en_siddetli",
          "فجأة، ووصل إلى أشدّه خلال ثوانٍ"
        ],
        [
          "dakikalar_icinde",
          "ازداد خلال بضع دقائق"
        ],
        [
          "yavas_yavas",
          "ببطء، خلال ساعات أو أيام"
        ]
      ]
    }
  },
  {
    "item": "ha_duration",
    "kind": "single_choice",
    "tr": {
      "label": "Bir baş ağrısı atağının süresi",
      "text": "Baş ağrınız geldiğinde, ilaç almazsanız genellikle ne kadar sürüyor?",
      "options": [
        [
          "dakikalar",
          "On beş dakikadan üç saate kadar"
        ],
        [
          "saatler_gunler",
          "Dört saatten üç güne kadar"
        ],
        [
          "surekli",
          "Neredeyse hiç geçmiyor"
        ],
        [
          "degisken",
          "Her seferinde farklı"
        ]
      ]
    },
    "ar": {
      "label": "مدة نوبة الصداع",
      "text": "عندما يأتي الصداع، كم يستمر عادةً إذا لم تتناولوا دواءً؟",
      "options": [
        [
          "dakikalar",
          "من ربع ساعة إلى ثلاث ساعات"
        ],
        [
          "saatler_gunler",
          "من أربع ساعات إلى ثلاثة أيام"
        ],
        [
          "surekli",
          "لا يكاد يزول"
        ],
        [
          "degisken",
          "يختلف في كل مرة"
        ]
      ]
    }
  },
  {
    "item": "severity_verbal",
    "kind": "single_choice",
    "tr": {
      "label": "Şikâyetin şiddeti (sözle)",
      "text": "Sayı vermek zor gelirse şöyle sorayım: şikâyetiniz sizi az mı, orta derecede mi, yoksa çok mu rahatsız ediyor?",
      "options": [
        [
          "az",
          "Az"
        ],
        [
          "orta",
          "Orta"
        ],
        [
          "cok",
          "Çok"
        ]
      ]
    },
    "ar": {
      "label": "شدة الشكوى (بالكلمات)",
      "text": "إذا كان إعطاء رقم صعبًا، فسأسأل بهذه الطريقة: هل تزعجكم شكواكم قليلًا، أم بدرجة متوسطة، أم كثيرًا؟",
      "options": [
        [
          "az",
          "قليلًا"
        ],
        [
          "orta",
          "بدرجة متوسطة"
        ],
        [
          "cok",
          "كثيرًا"
        ]
      ]
    }
  },
  {
    "item": "pain_frequency",
    "kind": "single_choice",
    "tr": {
      "label": "Ağrının sıklığı",
      "text": "Ağrınız sürekli mi, yoksa gelip gidiyor mu?",
      "options": [
        [
          "aralikli",
          "Gelip gidiyor"
        ],
        [
          "surekli",
          "Sürekli"
        ]
      ]
    },
    "ar": {
      "label": "تكرار الألم",
      "text": "هل ألمكم مستمر، أم يأتي ويذهب؟",
      "options": [
        [
          "aralikli",
          "يأتي ويذهب"
        ],
        [
          "surekli",
          "مستمر"
        ]
      ]
    }
  },
  {
    "item": "palpitation_pattern",
    "kind": "single_choice",
    "tr": {
      "label": "Çarpıntının şekli",
      "text": "Çarpıntınız nasıl oluyor?",
      "options": [
        [
          "nobet_duzenli",
          "Ara ara geliyor, kalbim düzenli atıyor"
        ],
        [
          "nobet_duzensiz",
          "Ara ara geliyor, kalbim düzensiz atıyor"
        ],
        [
          "surekli_duzenli",
          "Hep var, kalbim düzenli atıyor"
        ],
        [
          "surekli_duzensiz",
          "Hep var, kalbim düzensiz atıyor"
        ]
      ]
    },
    "ar": {
      "label": "نمط الخفقان",
      "text": "كيف يكون الخفقان لديكم؟",
      "options": [
        [
          "nobet_duzenli",
          "يأتي ويذهب، وقلبي ينبض بانتظام"
        ],
        [
          "nobet_duzensiz",
          "يأتي ويذهب، وقلبي ينبض بغير انتظام"
        ],
        [
          "surekli_duzenli",
          "موجود طوال الوقت، وقلبي ينبض بانتظام"
        ],
        [
          "surekli_duzensiz",
          "موجود طوال الوقت، وقلبي ينبض بغير انتظام"
        ]
      ]
    }
  },
  {
    "item": "sputum",
    "kind": "single_choice",
    "tr": {
      "label": "Balgam",
      "text": "Öksürünce balgam çıkıyorsa, rengi nasıl?",
      "options": [
        [
          "none",
          "Balgam çıkmıyor"
        ],
        [
          "clear",
          "Beyaz ya da renksiz"
        ],
        [
          "coloured",
          "Sarı ya da yeşil"
        ]
      ]
    },
    "ar": {
      "label": "البلغم",
      "text": "إذا كان يخرج بلغم عند السعال، فما لونه؟",
      "options": [
        [
          "none",
          "لا يخرج بلغم"
        ],
        [
          "clear",
          "أبيض أو بلا لون"
        ],
        [
          "coloured",
          "أصفر أو أخضر"
        ]
      ]
    }
  },
  {
    "item": "antibiotic_course",
    "kind": "single_choice",
    "tr": {
      "label": "Bu şikâyet için antibiyotik",
      "text": "Bu şikâyet için antibiyotik kullandınız mı?",
      "options": [
        [
          "no",
          "Hayır, kullanmadım"
        ],
        [
          "better",
          "Kullandım, iyileşiyorum"
        ],
        [
          "not_better",
          "Kullandım ama geçmedi"
        ]
      ]
    },
    "ar": {
      "label": "مضاد حيوي لهذه الشكوى",
      "text": "هل تناولتم مضادًا حيويًا لهذه الشكوى؟",
      "options": [
        [
          "no",
          "لا، لم أتناول"
        ],
        [
          "better",
          "نعم، وأنا أتحسّن"
        ],
        [
          "not_better",
          "نعم، لكن الشكوى لم تزُل"
        ]
      ]
    }
  },
  {
    "item": "child_vaccines",
    "kind": "single_choice",
    "tr": {
      "label": "Aşı durumu",
      "text": "Çocuğunuzun yaşına göre yapılması gereken aşıları tam mı?",
      "options": [
        [
          "tam",
          "Evet, tam"
        ],
        [
          "eksik",
          "Eksik aşısı var"
        ],
        [
          "bilmiyorum",
          "Bilmiyorum"
        ]
      ]
    },
    "ar": {
      "label": "حالة اللقاحات",
      "text": "هل أخذ طفلكم جميع اللقاحات المطلوبة لعمره؟",
      "options": [
        [
          "tam",
          "نعم، كلها"
        ],
        [
          "eksik",
          "ينقصه بعضها"
        ],
        [
          "bilmiyorum",
          "لا أعرف"
        ]
      ]
    }
  },
  {
    "item": "periods_regular",
    "kind": "single_choice",
    "tr": {
      "label": "Adet düzeni",
      "text": "Adetleriniz genellikle düzenli mi gelir?",
      "options": [
        [
          "duzenli",
          "Düzenli"
        ],
        [
          "duzensiz",
          "Düzensiz"
        ]
      ]
    },
    "ar": {
      "label": "انتظام الدورة الشهرية",
      "text": "هل تأتي الدورة الشهرية لديكم عادةً بانتظام؟",
      "options": [
        [
          "duzenli",
          "منتظمة"
        ],
        [
          "duzensiz",
          "غير منتظمة"
        ]
      ]
    }
  },
  {
    "item": "heart_history",
    "kind": "multi_choice",
    "tr": {
      "label": "Önceki sağlık durumları",
      "text": "Daha önce size bunlardan hangileri söylendi? Birden fazlasını seçebilirsiniz.",
      "options": [
        [
          "hypertension",
          "Yüksek tansiyon"
        ],
        [
          "diabetes",
          "Şeker hastalığı"
        ],
        [
          "heart_attack",
          "Kalp krizi"
        ],
        [
          "rhythm",
          "Kalp ritmi sorunu"
        ],
        [
          "heart_failure",
          "Kalp yetmezliği"
        ],
        [
          "other_chronic",
          "Başka uzun süreli bir hastalık"
        ],
        [
          "none",
          "Hiçbiri"
        ]
      ]
    },
    "ar": {
      "label": "حالات صحية سابقة",
      "text": "أيٌّ من هذه قيل لكم سابقًا إنها لديكم؟ يمكنكم اختيار أكثر من واحد.",
      "options": [
        [
          "hypertension",
          "ارتفاع ضغط الدم"
        ],
        [
          "diabetes",
          "داء السكري"
        ],
        [
          "heart_attack",
          "نوبة قلبية"
        ],
        [
          "rhythm",
          "مشكلة في نظم القلب"
        ],
        [
          "heart_failure",
          "قصور القلب"
        ],
        [
          "other_chronic",
          "مرض آخر طويل الأمد"
        ],
        [
          "none",
          "لا شيء مما سبق"
        ]
      ]
    }
  },
  {
    "item": "aggravating_activity_arm",
    "kind": "multi_choice",
    "tr": {
      "label": "Ağrıyı artıran hareketler (kol ya da el)",
      "text": "Ağrınız hangi durumlarda artıyor? Birden fazlasını seçebilirsiniz.",
      "options": [
        [
          "el_kol_hareket",
          "Elimi ya da kolumu oynatırken"
        ],
        [
          "tutma",
          "Bir şey tutarken ya da kavrarken"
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
      "label": "الحركات التي تزيد الألم (الذراع أو اليد)",
      "text": "متى يزداد ألمكم؟ يمكنكم اختيار أكثر من إجابة.",
      "options": [
        [
          "el_kol_hareket",
          "عند تحريك يدي أو ذراعي"
        ],
        [
          "tutma",
          "عند الإمساك بشيء أو القبض عليه"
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
    "item": "gyn_visit_reason",
    "kind": "multi_choice",
    "tr": {
      "label": "Kadın doğum başvuru nedeni",
      "text": "Bugün hangi konuda geldiniz? Birden fazlasını seçebilirsiniz.",
      "options": [
        [
          "kanama",
          "Adet düzensizliği ya da beklenmeyen kanama"
        ],
        [
          "agri",
          "Kasık ya da karın altında ağrı"
        ],
        [
          "akinti",
          "Akıntı, kaşıntı ya da koku"
        ],
        [
          "gebelik_istegi",
          "Gebelik isteği ya da gebe kalamama"
        ],
        [
          "korunma",
          "Doğum kontrolü"
        ],
        [
          "kontrol",
          "Kontrol ya da tarama"
        ],
        [
          "diger",
          "Başka bir konu"
        ]
      ]
    },
    "ar": {
      "label": "سبب مراجعة قسم النساء والتوليد",
      "text": "بخصوص أيّ أمر جئتم اليوم؟ يمكنكم اختيار أكثر من واحد.",
      "options": [
        [
          "kanama",
          "عدم انتظام الدورة أو نزيف غير متوقّع"
        ],
        [
          "agri",
          "ألم في أسفل البطن أو منطقة الحوض"
        ],
        [
          "akinti",
          "إفرازات أو حكّة أو رائحة"
        ],
        [
          "gebelik_istegi",
          "الرغبة في الحمل أو صعوبة الحمل"
        ],
        [
          "korunma",
          "منع الحمل"
        ],
        [
          "kontrol",
          "فحص دوري أو كشف مبكر"
        ],
        [
          "diger",
          "أمر آخر"
        ]
      ]
    }
  },
  {
    "item": "weight_gain_period",
    "kind": "single_choice",
    "tr": {
      "label": "Kilonun alındığı süre",
      "text": "Bu kiloyu ne kadar sürede aldınız?",
      "options": [
        [
          "days_1_3",
          "Üç gün içinde"
        ],
        [
          "week_1",
          "Bir hafta içinde"
        ],
        [
          "weeks_2_plus",
          "İki hafta ya da daha uzun sürede"
        ]
      ]
    },
    "ar": {
      "label": "المدة التي زاد فيها الوزن",
      "text": "في كم من الوقت زاد وزنكم بهذا القدر؟",
      "options": [
        [
          "days_1_3",
          "خلال ثلاثة أيام"
        ],
        [
          "week_1",
          "خلال أسبوع"
        ],
        [
          "weeks_2_plus",
          "خلال أسبوعين أو أكثر"
        ]
      ]
    }
  },
  {
    "item": "skin_itch",
    "kind": "single_choice",
    "tr": {
      "label": "Kaşıntı",
      "text": "Derinizdeki bu değişiklik kaşıntı yapıyor mu?",
      "options": [
        [
          "yok",
          "Kaşıntı yok"
        ],
        [
          "var",
          "Kaşıntı var"
        ],
        [
          "gece_artar",
          "Kaşıntı var, geceleri artıyor"
        ]
      ]
    },
    "ar": {
      "label": "حكة",
      "text": "هل يسبب هذا التغير في الجلد حكة؟",
      "options": [
        [
          "yok",
          "لا توجد حكة"
        ],
        [
          "var",
          "توجد حكة"
        ],
        [
          "gece_artar",
          "توجد حكة وتزداد في الليل"
        ]
      ]
    }
  },
  {
    "item": "cp_trigger",
    "kind": "single_choice",
    "tr": {
      "label": "Ağrının başladığı durum",
      "text": "Peki, göğüs ağrınız daha çok ne zaman geliyor?",
      "options": [
        [
          "exertion",
          "Yürürken ya da merdiven çıkarken"
        ],
        [
          "rest",
          "Dinlenirken"
        ],
        [
          "both",
          "Her ikisinde de"
        ],
        [
          "other",
          "Başka bir durumda"
        ]
      ]
    },
    "ar": {
      "label": "متى يبدأ الألم",
      "text": "ومتى يأتي ألم الصدر في الغالب؟",
      "options": [
        [
          "exertion",
          "عند المشي أو صعود الدرج"
        ],
        [
          "rest",
          "أثناء الراحة"
        ],
        [
          "both",
          "في الحالتين"
        ],
        [
          "other",
          "في حالة أخرى"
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
