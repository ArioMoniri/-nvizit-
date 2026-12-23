/**
 * Object pictures of the answer tiles (UI only: no signed text, code or option changes here). Each signed
 * option code that has an honest picture names one bundled file of `public/stage/icons/` (nothing is fetched
 * at run time): stylised 3D renders between realism and clay, the look the owner chose (RENDERS.txt beside
 * them: model, date, job ids, prompts; 256 px WebP). The objects follow icon-concepts-verified.md: one object
 * a Turkish patient links to the label within a second, and siblings in one question told apart at a glance
 * (body positions as one wooden mannequin; Bulantı, Kusma, İshal and Kabızlık as one clay figure, its child version
 * in the paediatric questions; drinking days counted in glasses; smoking: lit / snapped / the no-smoking sign).
 *
 * Everything else keeps the clean bead or its category glyph (`icons.tsx`): body sites wait for the body
 * map, and feelings, amounts, times, sides and pain qualities with no fair object (a dull or stabbing pain)
 * are never given a picture that could mislead.
 *
 * Codes are those of `content/packs/**` and `content/lexicon/allergens_tr.yaml` (read only), so a list of
 * allergens finds its icons too.
 */
const ICON_BY_CODE: Readonly<Record<string, string>> = {
  // medicines and treatments
  hap: "tablets",
  drug: "medicine",
  drugs: "medicine",
  medicine: "medicine",
  medicines: "medicine",
  medication: "medicine",
  drug_allergy: "medicine",
  penicillin: "capsules",
  amoxicillin: "capsules",
  antibiotic: "capsules",
  painkiller: "tablets",
  painkillers: "tablets",
  aspirin: "tablets",
  ibuprofen: "tablets",
  paracetamol: "tablets",
  metamizole: "tablets",
  diclofenac: "tablets",
  insulin: "insulin-pen",
  igne_cubuk: "syringe",
  diger_igne: "syringe",
  diyet: "salad",
  korunma: "pill-dial",
  spiral: "iud",
  kondom: "condom",
  // allergens (food, environment, contact)
  food: "plate",
  nut: "peanuts",
  peanut: "peanuts",
  peanuts: "peanuts",
  egg: "egg",
  eggs: "egg",
  milk: "milk",
  dairy: "milk",
  seafood: "shrimp",
  shellfish: "shrimp",
  fish: "fish",
  pollen: "blossom",
  animal: "pet-bowl",
  animals: "pet-bowl",
  animal_dander: "pet-bowl",
  pet: "pet-bowl",
  cat: "cat",
  dog: "dog",
  bee: "bee",
  bee_venom: "bee",
  insect: "mosquito",
  insects: "mosquito",
  insect_sting: "mosquito",
  sting: "mosquito",
  latex: "gloves",
  eldiven: "gloves",
  metal_taki: "ring",
  nickel: "ring",
  krem_kozmetik: "lotion",
  cosmetics: "lotion",
  deterjan: "detergent",
  detergent: "detergent",
  laundry_detergent: "detergent",
  dish_detergent: "detergent",
  dishwasher_detergent: "detergent",
  softener: "softener",
  fabric_softener: "softener",
  plaster: "plaster",
  bitki: "herb",
  plant: "herb",
  chemicals: "chem-flask",
  dust: "duster",
  house_dust: "duster",
  // `alcohol` is the CONTACT allergen of the allergen lexicon (ispirto, rubbing alcohol), never a drink
  alcohol: "rubbing-alcohol",
  smoke: "cig-lit",
  // symptoms
  fever: "thermometer",
  nausea: "nausea-face",
  vomiting: "vomiting",
  kusma: "vomiting",
  diarrhoea: "diarrhoea",
  ishal: "diarrhoea",
  constipation: "constipation",
  dizziness: "top",
  sweat: "droplets",
  sweating: "droplets",
  palpitation: "heart",
  palpitations: "heart",
  shortness_of_breath: "lungs",
  breathlessness: "lungs",
  headache: "ice-bag",
  fatigue: "battery",
  sleep: "pillow",
  appetite: "plate",
  light: "light-glare",
  bulanik_gorme: "glasses",
  gorme_guclugu: "glasses",
  gorme: "glasses-aura",
  sik_enfeksiyon: "germs",
  konusma: "speech-broken",
  gece_artar: "moon-light",
  weight_change: "scale",
  agiz_kurulugu: "dry-lips",
  // pain qualities with an honest object
  yanici: "match",
  burning: "match",
  sikistirici: "vise",
  pressure: "vise",
  // history
  early_heart: "heart",
  heart_attack: "heart",
  stroke: "brain",
  hypertension: "bp-monitor",
  diabetes: "glucose-meter",
  kidney: "kidney",
  liver: "liver",
  // habits (the frequency and smoking series are scoped to their question below: `hic`, `never` and
  // `former` mean other things elsewhere, e.g. ortopedi's "Hiç basamıyorum")
  current: "cig-lit",
  smoking: "cig-lit",
  // body position, activity, daily life
  ayakta_artar: "mannequin-stand",
  standing: "mannequin-stand",
  yatinca_artar: "bed",
  rest: "sofa",
  dinlenme: "sofa",
  exertion: "stairs",
  stairs: "stairs",
  merdiven: "stairs",
  yurume: "sneakers",
  walking: "sneakers",
  kalkma: "mannequin-rise",
  sitting: "chair",
  kaldirma: "box",
  lifting: "box",
  dressing: "shirt",
  sitting_driving: "car",
  // bending forward (bel ağrısı): a desk lamp bowed forward on its hinges, no person
  bending: "mannequin-bend",
  yardimci_cihaz: "cane",
  // who, why
  kadin: "sign-woman",
  erkek: "sign-man",
  kanama: "pad",
  gebelik_istegi: "pregnancy-test",
  kontrol: "stethoscope",
  // regular / irregular: the tear-off calendar, its days marked evenly or scattered (as periods_regular)
  duzenli: "cal-dots-even",
  duzensiz: "cal-dots-scattered",
  // "Belirtmek istemiyorum": a closed envelope under a plain wax seal, kept private, neutral to both
  belirtmek_istemiyorum: "envelope-sealed",
};

/** Pictures that hold only inside one question (a series of one object in changed states). */
const ICON_BY_ITEM: Readonly<Record<string, Readonly<Record<string, string>>>> = {
  // drinking days counted in glasses: none (upside down) / one half full / three / seven on a tray
  alcohol_use: { hic: "glass-empty", ara_sira: "glass-1", haftada_birkac: "glass-3", her_gun: "glass-7" },
  // one ashtray, the smoke scaled to the answer
  smoking: { current: "cig-lit", former: "cig-snapped", never: "no-smoking" },
  // the stomach figure beside the vomiting figure (the bust stays for "Midem bulanıyor" in headache_features)
  digestive_symptoms: { nausea: "nausea" },
  // child versions of the clay figure in the paediatric questions
  vomiting_diarrhoea: { kusma: "child-vomiting", ishal: "child-diarrhoea" },
  // RB-69 (owner approval 2026-12-22, groups A, B and C of docs/review/icon-coverage-2026-12-22.md): the
  // tiles of every question that showed a bead. Item-scoped, because several of these codes (surekli, normal,
  // var, both) mean other things elsewhere. Families: pain qualities on one red clay pad, body positions on the
  // wooden mannequin, times and counts on one tear-off calendar, skin on one round swatch.
  pain_qualities: { zonklayici: "pulse-heart", batici: "pin-pad", saplanici: "dart-pad", keskin: "glass-shard", kunt: "mallet-pad", derin: "deep-pad", yayilan: "ripple-pad", hassasiyet: "peach-bruise", dolgunluk: "balloon-tight", sizlayici: "tuning-fork" },
  headache_features: { throbbing: "pulse-heart" },
  cp_character: { stabbing: "dart-pad" },
  family_history: { cancer: "ribbon" },
  fall_risk: { yurume_guclugu: "mannequin-cane", dusme_oykusu: "mannequin-fallen" },
  cannot_bear_weight: { normal: "mannequin-stand", zor: "mannequin-cane", hic: "mannequin-one-foot" },
  hyperglycaemia_symptoms: { karincalanma: "tingle-hand" },
  aura_type: { his: "tingle-hand" },
  ha_positional: { degismiyor: "spirit-level" },
  gyn_visit_reason: { agri: "belly-glow", akinti: "liner-drop" },
  skin_itch: { var: "back-scratcher" },
  cp_trigger: { both: "stairs-sofa" },
  heart_history: { rhythm: "heart-ecg", heart_failure: "heart-pillow" },
  aggravating_activity_arm: { el_kol_hareket: "mannequin-arm", tutma: "mannequin-grip" },
  onset_unit: { gun: "cal-today", hafta: "cal-week", ay: "cal-month", yil: "cal-year" },
  weight_gain_period: { days_1_3: "cal-few-days", week_1: "cal-week", weeks_2_plus: "cal-two-weeks" },
  headache_frequency: { first_time: "cal-one-dot", monthly: "cal-month-few", weekly: "cal-week-few", daily: "cal-every-day" },
  periods_regular: { duzenli: "cal-dots-even", duzensiz: "cal-dots-scattered" },
  skin_appearance: { kuru_catlak: "skin-cracked", su_toplamis: "skin-blister", pullu: "skin-scaly", kirmizi: "skin-red", kabarik: "skin-bump", duz_leke: "skin-spot", yara_kabuk: "skin-scab" },
  cp_onset_speed: { birden_en_siddetli: "bolt", dakikalar_icinde: "stopwatch", yavas_yavas: "hourglass" },
  ha_duration: { dakikalar: "stopwatch", saatler_gunler: "hourglass", surekli: "clock-ring" },
  severity_verbal: { az: "dial-low", orta: "dial-mid", cok: "dial-high" },
  pain_frequency: { aralikli: "lamp-blink", surekli: "lamp-steady" },
  palpitation_pattern: { nobet_duzenli: "ecg-even", nobet_duzensiz: "ecg-uneven", surekli_duzenli: "ecg-even-long", surekli_duzensiz: "ecg-uneven-long" },
  sputum: { clear: "cup-clear", coloured: "cup-coloured" },
  antibiotic_course: { better: "caps-leaf", not_better: "caps-wilted" },
  child_vaccines: { tam: "vax-card-full", eksik: "vax-card-gaps" },
};

/**
 * The name of an option's bundled picture, by its signed code (and its question, for a series); null when no
 * honest one exists (bead or glyph).
 */
export function optionIcon(code: string, item?: string | null): string | null {
  const c = code.toLowerCase();
  return (item ? ICON_BY_ITEM[item]?.[c] : undefined) ?? ICON_BY_CODE[c] ?? null;
}

/** Where the bundle serves a picture (same origin, `img-src 'self'`). */
export const iconSrc = (name: string) => `/stage/icons/${name}.webp`;

/** Every icon file the map names (for the bundle test). */
export const OPTION_ICON_FILES: readonly string[] = [...new Set([...Object.values(ICON_BY_CODE), ...Object.values(ICON_BY_ITEM).flatMap((m) => Object.values(m))])].sort();
