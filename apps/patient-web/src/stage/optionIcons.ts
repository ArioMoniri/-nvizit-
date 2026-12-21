/**
 * Object pictures of the answer tiles (UI only: no signed text, code or option changes here). Each signed
 * option code that has an honest picture names one bundled file of `public/stage/icons/` (nothing is fetched
 * at run time). Two kinds live there for now:
 *  - stylised 3D renders between realism and clay (RENDERS.txt beside them: model, date, job ids, prompts;
 *    256 px WebP), the look the owner chose (icon-plan: tablets, capsules, sick-bag, toilet-roll, prunes, gloves so far);
 *  - Microsoft Fluent Emoji "3D" (MIT licence beside them; 128 px WebP), a TEMPORARY fallback for the codes
 *    whose render does not exist yet; each goes when its render lands.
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
  hap: "tablets",
  drug: "pill",
  drugs: "pill",
  medicine: "pill",
  medicines: "pill",
  medication: "pill",
  drug_allergy: "pill",
  penicillin: "capsules",
  antibiotic: "capsules",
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
  nausea: "sick-bag",
  vomiting: "vomiting",
  kusma: "vomiting",
  diarrhoea: "toilet-roll",
  ishal: "toilet-roll",
  constipation: "prunes",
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
  // `alcohol` is the CONTACT allergen of the allergen lexicon (ispirto, rubbing alcohol), never a drink: it
  // waits for its own render (a plain bottle of rubbing alcohol) and keeps the bead until then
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

/**
 * The short movement a tile's picture makes when tapped, with `stage.icon_animations` on (default off).
 * Only movements the owner approved are listed (icon-animations.md holds the proposals): a glass that leans
 * over to clink, and a glass that fills as the drink is poured in. CSS on the picture only, ≤ 400 ms, never
 * with reduced motion, no sound.
 */
const ANIM_BY_CODE: Readonly<Record<string, IconAnimation>> = {
  ara_sira: "clink", // an occasional glass: a toast
  haftada_birkac: "pour",
  her_gun: "pour",
};
export type IconAnimation = "clink" | "pour";
/** How long each movement runs (the tile's answer waits for it, so a one-choice answer still shows it). */
export const ICON_ANIMATION_MS: Readonly<Record<IconAnimation, number>> = { clink: 380, pour: 400 };

/** The movement of an option's picture, by its signed code; null when it has none. */
export function optionAnimation(code: string): IconAnimation | null {
  return ANIM_BY_CODE[code.toLowerCase()] ?? null;
}

/** Where the bundle serves a picture (same origin, `img-src 'self'`). */
export const iconSrc = (name: string) => `/stage/icons/${name}.webp`;

/** Every icon file the map names (for the bundle test). */
export const OPTION_ICON_FILES: readonly string[] = [...new Set(Object.values(ICON_BY_CODE))].sort();
