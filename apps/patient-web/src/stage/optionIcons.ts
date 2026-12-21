/**
 * Soft 3D object icons of the answer tiles (UI only: no signed text, code or option changes here). Each
 * signed option code that has an honest picture names one bundled file of `public/stage/icons/` (Microsoft
 * Fluent Emoji, "3D" style, MIT licence beside the files; 128 px WebP; nothing is fetched at run time).
 *
 * A code is listed only where the object says what the option says (a pill for "Hap", a flame for "Yanıcı").
 * Everything else keeps the clean bead or its category glyph (`icons.tsx`): body sites wait for the body
 * map, and feelings, amounts, times, sides and conditions with no fair object (diabetes, blood pressure,
 * a dull or stabbing pain) are never given a picture that could mislead.
 *
 * Codes are those of `content/packs/**` (read only), plus the plain allergen codes a list of allergens uses
 * (penicillin, nuts, eggs, milk, seafood, pollen, bee, latex ...), so a set that brings them gets its icons.
 */
const ICON_BY_CODE: Readonly<Record<string, string>> = {
  // medicines and treatments
  hap: "pill",
  drug: "pill",
  drugs: "pill",
  medicine: "pill",
  medicines: "pill",
  medication: "pill",
  drug_allergy: "pill",
  penicillin: "pill",
  antibiotic: "pill",
  painkiller: "pill",
  painkillers: "pill",
  insulin: "syringe",
  igne_cubuk: "syringe",
  diyet: "salad",
  // allergens (food, environment, contact)
  food: "plate",
  nut: "peanuts",
  nuts: "peanuts",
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
  animal: "paws",
  animals: "paws",
  pet: "paws",
  cat: "cat",
  dog: "dog",
  insect: "bee",
  insects: "bee",
  bee: "bee",
  sting: "bee",
  latex: "gloves",
  eldiven: "gloves",
  metal_taki: "ring",
  nickel: "ring",
  krem_kozmetik: "lotion",
  cosmetics: "lotion",
  deterjan: "soap",
  detergent: "soap",
  softener: "bubbles",
  plaster: "bandage",
  bitki: "herb",
  plant: "herb",
  chemicals: "testtube",
  // symptoms
  fever: "thermometer",
  nausea: "nauseated",
  vomiting: "vomiting",
  kusma: "vomiting",
  diarrhoea: "toilet",
  ishal: "toilet",
  constipation: "toilet",
  dizziness: "dizzy",
  sweat: "sweat",
  sweating: "sweat",
  palpitation: "heart",
  palpitations: "heart",
  shortness_of_breath: "lungs",
  breathlessness: "lungs",
  headache: "headache",
  fatigue: "yawning",
  sleep: "sleeping",
  appetite: "plate",
  light: "bulb",
  bulanik_gorme: "eye",
  gorme: "eye",
  gorme_guclugu: "eye",
  sik_enfeksiyon: "microbe",
  konusma: "speaking",
  gece_artar: "moon",
  // pain qualities with an honest object
  yanici: "fire",
  burning: "fire",
  sikistirici: "clamp",
  pressure: "clamp",
  // history
  early_heart: "heart",
  heart_attack: "heart",
  stroke: "brain",
  // habits
  current: "cigarette",
  smoking: "cigarette",
  alcohol: "wine",
  ara_sira: "wine",
  haftada_birkac: "wine",
  her_gun: "wine",
  // body position, activity, daily life
  ayakta_artar: "standing",
  standing: "standing",
  yatinca_artar: "bed",
  rest: "couch",
  dinlenme: "couch",
  exertion: "running",
  yurume: "walking",
  walking: "walking",
  kalkma: "chair",
  sitting: "chair",
  kaldirma: "lifting",
  lifting: "lifting",
  dressing: "tshirt",
  sitting_driving: "car",
  yardimci_cihaz: "crutch",
  // who, why
  kadin: "woman",
  erkek: "man",
  kanama: "blood",
  gebelik_istegi: "pregnant",
  kontrol: "stethoscope",
};

/** The name of an option's bundled picture, by its signed code; null when no honest one exists (bead or glyph). */
export function optionIcon(code: string): string | null {
  return ICON_BY_CODE[code.toLowerCase()] ?? null;
}

/** Where the bundle serves a picture (same origin, `img-src 'self'`). */
export const iconSrc = (name: string) => `/stage/icons/${name}.webp`;

/** Every icon file the map names (for the bundle test). */
export const OPTION_ICON_FILES: readonly string[] = [...new Set(Object.values(ICON_BY_CODE))].sort();
