/**
 * Turning a registry entry (`GET /admin/v1/settings`) into an input and back. No key is named here:
 * the kind of input, its limits and its group all come from the registry, so a setting added on the
 * server shows up without a change to this app.
 */
import type { JsonValue, SettingItem, SettingLimits, SettingValue, SettingsDoc } from "@/lib/adminApi";
import { translateOr, type Lang, type MessageKey, type Translate } from "./i18n";

export type InputKind = "boolean" | "enum" | "integer" | "number" | "text" | "list" | "object";

export function inputKind(item: SettingItem, limits: SettingLimits | undefined): InputKind {
  if (limits?.enum) return "enum";
  const type = item.type.split(" ")[0];
  if (type === "boolean") return "boolean";
  if (type === "integer") return "integer";
  if (type === "number") return "number";
  if (type === "list") return "list";
  if (type === "object") return "object";
  return "text";
}

/** "integer or null": an empty field means the setting is off. */
export const nullable = (item: SettingItem, limits: SettingLimits | undefined) =>
  /\bor null\b/.test(item.type) || (Array.isArray(limits?.type) && limits.type.includes("null"));

/** The text an input shows for a stored value. */
export function toDraft(kind: InputKind, value: SettingValue): string {
  if (value === null || value === undefined) return "";
  if (kind === "boolean") return value === true ? "true" : "false";
  if (kind === "list") return Array.isArray(value) ? value.join("\n") : "";
  if (kind === "object") return JSON.stringify(value, null, 2);
  return String(value);
}

export type Problem = { key: string; vars?: Record<string, string | number> };
export type Parsed = { ok: true; value: SettingValue } | { ok: false; problem: Problem };

const bad = (key: string, vars?: Record<string, string | number>): Parsed => ({ ok: false, problem: { key, vars } });

function matches(pattern: string | undefined, text: string): boolean {
  if (!pattern) return true;
  try {
    return new RegExp(pattern, "u").test(text);
  } catch {
    return true; // A pattern this browser cannot read is left to the API.
  }
}

function checkText(text: string, limits: { minLength?: number; maxLength?: number; pattern?: string } | undefined): Problem | null {
  if (limits?.minLength !== undefined && text.length < limits.minLength) return { key: "settings.invalid.minLength", vars: { min: limits.minLength } };
  if (limits?.maxLength !== undefined && text.length > limits.maxLength) return { key: "settings.invalid.maxLength", vars: { max: limits.maxLength } };
  if (!matches(limits?.pattern, text)) return { key: "settings.invalid.pattern" };
  return null;
}

/** The value an input's text stands for, checked against the registry's limits. The API checks again. */
export function parseDraft(kind: InputKind, draft: string, limits: SettingLimits | undefined, canBeNull: boolean): Parsed {
  if (kind === "boolean") return { ok: true, value: draft === "true" };
  if (kind === "enum") {
    const options = limits?.enum ?? [];
    const found = options.find((o) => String(o) === draft);
    return found === undefined ? bad("settings.invalid.pattern") : { ok: true, value: found };
  }
  if (kind === "integer" || kind === "number") {
    const text = draft.trim().replace(",", ".");
    if (text === "") return canBeNull ? { ok: true, value: null } : bad("settings.invalid.number");
    const n = Number(text);
    if (!Number.isFinite(n)) return bad("settings.invalid.number");
    if (kind === "integer" && !Number.isInteger(n)) return bad("settings.invalid.integer");
    if (limits?.minimum !== undefined && n < limits.minimum) return bad("settings.invalid.min", { min: limits.minimum });
    if (limits?.maximum !== undefined && n > limits.maximum) return bad("settings.invalid.max", { max: limits.maximum });
    return { ok: true, value: n };
  }
  if (kind === "list") {
    const lines = draft
      .split("\n")
      .map((l) => l.trim())
      .filter(Boolean);
    if (limits?.minItems !== undefined && lines.length < limits.minItems) return bad("settings.invalid.minItems", { min: limits.minItems });
    if (limits?.maxItems !== undefined && lines.length > limits.maxItems) return bad("settings.invalid.maxItems", { max: limits.maxItems });
    for (const line of lines) {
      const problem = checkText(line, limits?.items);
      if (problem) return { ok: false, problem };
    }
    return { ok: true, value: lines };
  }
  if (kind === "object") {
    let raw: unknown;
    try {
      raw = JSON.parse(draft.trim() || "{}");
    } catch {
      return bad("settings.invalid.json");
    }
    if (typeof raw !== "object" || raw === null || Array.isArray(raw)) return bad("settings.invalid.json");
    const entries = Object.entries(raw as Record<string, unknown>);
    const each = limits?.additionalProperties;
    if (limits?.maxProperties !== undefined && entries.length > limits.maxProperties) return bad("settings.invalid.maxItems", { max: limits.maxProperties });
    // No limit on the values (a request body template): any JSON, nested too; the API checks the shape.
    if (each === undefined) return { ok: true, value: raw as Record<string, JsonValue> };
    const types = each.type === undefined ? ["string"] : Array.isArray(each.type) ? each.type : [each.type];
    const fits = (v: unknown) =>
      (typeof v === "string" && types.includes("string") && (each.maxLength === undefined || v.length <= each.maxLength)) ||
      (typeof v === "number" && Number.isFinite(v) && (types.includes("number") || (types.includes("integer") && Number.isInteger(v)))) ||
      (typeof v === "boolean" && types.includes("boolean"));
    if (!entries.every(([, v]) => fits(v))) return bad("settings.invalid.json");
    return { ok: true, value: Object.fromEntries(entries) as Record<string, string | number | boolean> };
  }
  const problem = checkText(draft, limits);
  return problem ? { ok: false, problem } : { ok: true, value: draft };
}

export const sameValue = (a: SettingValue, b: SettingValue) => JSON.stringify(a) === JSON.stringify(b);

export type SettingGroup = { page: string; items: SettingItem[] };

/** The registry's items under its own admin page names, in the registry's order. */
export function groupByPage(doc: SettingsDoc): SettingGroup[] {
  const groups: SettingGroup[] = [];
  for (const item of doc.items) {
    const group = groups.find((g) => g.page === item.page);
    if (group) group.items.push(item);
    else groups.push({ page: item.page, items: [item] });
  }
  return groups;
}

/** "Settings › Voice" → "Voice": the last part of the registry's page name. */
export const pageTail = (page: string) => page.split("›").pop()!.trim();

export const groupAnchor = (page: string) =>
  `grup-${pageTail(page)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")}`;

export const isLive = (takesEffect: string) => takesEffect === "live";

// --- texts of a field, from the catalogue (`setting.<key>…`) and the registry's limits ----------------

/** The field's name in the language, or the raw key for a key this build has no text for. */
export const settingLabel = (lang: Lang, key: string) => translateOr(lang, `setting.${key}`, key);
export const settingHelp = (lang: Lang, key: string) => translateOr(lang, `setting.${key}.help`, "");
/** The name of one option of a choice (`colleague.mode` `voice_only` → "Yalnız ses"). */
export const optionLabel = (lang: Lang, key: string, value: string | number) => translateOr(lang, `setting.${key}=${value}`, String(value));

/** Patterns of the registry with a sentence of their own; any other pattern is "in a set format". */
const PATTERN_TEXT: Record<string, MessageKey> = {
  "^(|https?://[^\\s/]+(/\\S*)?)$": "bounds.pattern.url",
  "^[A-Za-z_][A-Za-z0-9_]{0,62}$": "bounds.pattern.identifier",
  "^[^{}<>\\r\\n]*$": "bounds.pattern.oneLineNoBraces",
  "^[^<>\\r\\n]*$": "bounds.pattern.oneLine",
};

const numberText = (lang: Lang, n: number) => new Intl.NumberFormat(lang === "tr" ? "tr-TR" : "en-GB", { useGrouping: false, maximumFractionDigits: 6 }).format(n);

function textBounds(lang: Lang, limits: { minLength?: number; maxLength?: number; pattern?: string } | undefined): Array<[MessageKey, Record<string, string>?]> {
  const out: Array<[MessageKey, Record<string, string>?]> = [];
  const min = limits?.minLength;
  const max = limits?.maxLength;
  if (min !== undefined && max !== undefined) out.push(["bounds.text.range", { min: numberText(lang, min), max: numberText(lang, max) }]);
  else if (max !== undefined) out.push(["bounds.text.max", { max: numberText(lang, max) }]);
  else if (min !== undefined && min > 0) out.push(["bounds.text.min", { min: numberText(lang, min) }]);
  if (limits?.pattern) out.push([PATTERN_TEXT[limits.pattern] ?? "bounds.pattern"]);
  return out;
}

/** The bounds of a field as one sentence in the language, built from the registry's machine-readable limits. */
export function boundsText(t: Translate, lang: Lang, item: SettingItem, limits: SettingLimits | undefined): string {
  const kind = inputKind(item, limits);
  const parts: Array<[MessageKey, Record<string, string>?]> = [];
  const n = (v: number) => numberText(lang, v);
  if (kind === "boolean") parts.push(["bounds.boolean"]);
  else if (kind === "enum") parts.push(["bounds.enum"]);
  else if (kind === "integer" || kind === "number") {
    const whole = kind === "integer";
    if (limits?.minimum !== undefined && limits?.maximum !== undefined) parts.push([whole ? "bounds.integer.range" : "bounds.number.range", { min: n(limits.minimum), max: n(limits.maximum) }]);
    else parts.push([whole ? "bounds.integer" : "bounds.number"]);
  } else if (kind === "list") {
    if (limits?.minItems !== undefined && limits?.maxItems !== undefined) parts.push(["bounds.list", { min: n(limits.minItems), max: n(limits.maxItems) }]);
    const each = limits?.items;
    if (each?.minLength !== undefined && each?.maxLength !== undefined) parts.push(["bounds.list.item", { min: n(each.minLength), max: n(each.maxLength) }]);
    if (each?.pattern) parts.push([PATTERN_TEXT[each.pattern] ?? "bounds.pattern"]);
  } else if (kind === "object") {
    if (limits?.maxProperties !== undefined) parts.push(["bounds.object", { max: n(limits.maxProperties) }]);
  } else {
    const found = textBounds(lang, limits);
    parts.push(...(found.length ? found : [["bounds.text"] as [MessageKey]]));
  }
  if (nullable(item, limits)) parts.push(["bounds.null"]);
  const text = parts.map(([key, vars]) => t(key, vars)).join("; ");
  return text.charAt(0).toLocaleUpperCase(lang === "tr" ? "tr-TR" : "en-GB") + text.slice(1);
}

/** What applies a value, and when, in the language (the registry's own words for one this build has no text for). */
export const processLabel = (lang: Lang, process: string) => translateOr(lang, `process.${process}`, process);
export const effectLabel = (lang: Lang, takesEffect: string) => translateOr(lang, `effect.${takesEffect}`, takesEffect);

// --- the settings page's sub-navigation, search and "changed only" ------------------------------------

/** What the page shows: one registry page, every page, or only the settings that need a restart. */
export type SettingsScope = { kind: "group"; page: string } | { kind: "all" } | { kind: "restart" };
export const ALL_ANCHOR = "tum";
export const RESTART_ANCHOR = "yeniden-baslatma";

/** The scope an address fragment names (`#grup-ses`, `#tum`, `#yeniden-baslatma`); the first group otherwise. */
export function scopeOf(hash: string, groups: ReadonlyArray<SettingGroup>): SettingsScope {
  const anchor = hash.replace(/^#/, "");
  if (anchor === ALL_ANCHOR) return { kind: "all" };
  if (anchor === RESTART_ANCHOR) return { kind: "restart" };
  const found = groups.find((g) => groupAnchor(g.page) === anchor);
  if (found) return { kind: "group", page: found.page };
  return groups[0] ? { kind: "group", page: groups[0].page } : { kind: "all" };
}

export const scopeAnchor = (scope: SettingsScope) => (scope.kind === "all" ? ALL_ANCHOR : scope.kind === "restart" ? RESTART_ANCHOR : groupAnchor(scope.page));

const foldText = (text: string) =>
  text
    .toLocaleLowerCase("tr-TR")
    .normalize("NFD")
    .replace(/\p{M}+/gu, "")
    .replace(/ı/g, "i");

export type Visibility = { items: ReadonlySet<string>; groups: ReadonlySet<string> };

/**
 * Which settings and groups are shown. A search looks in every group (name, help text, key and group name,
 * in the chosen language), whatever group is open; "changed only" keeps the settings off their default.
 */
export function visibleSettings(doc: SettingsDoc, scope: SettingsScope, query: string, onlyChanged: boolean, lang: Lang): Visibility {
  const words = foldText(query).split(/\s+/).filter(Boolean);
  const items = new Set<string>();
  const groups = new Set<string>();
  for (const item of doc.items) {
    if (onlyChanged && !doc.changed.includes(item.key)) continue;
    if (words.length) {
      const hay = foldText([settingLabel(lang, item.key), settingHelp(lang, item.key), item.key, translateOr(lang, `page.${item.page}`, pageTail(item.page))].join(" "));
      if (!words.every((w) => hay.includes(w))) continue;
    } else if (scope.kind === "group" && item.page !== scope.page) continue;
    if (scope.kind === "restart" && isLive(item.takes_effect)) continue;
    items.add(item.key);
    groups.add(item.page);
  }
  return { items, groups };
}

// --- the settings page's sections (on-site spec 7983156093 C2) ---------------------------------------------

export type SettingsSection = { id: string; title: MessageKey; pages: ReadonlyArray<string>; secrets?: ReadonlyArray<string>; probe?: string };
export type SettingsSectionGroup = { id: string; title: MessageKey; sections: ReadonlyArray<SettingsSection> };

/**
 * The left sub-navigation in three groups. Each section takes one or more of the registry's admin pages; a page
 * the server adds later and no section names lands in "Sunucu" (the last one), so it is never lost. The keys
 * (write-only secrets) sit in the section of the service that uses them.
 */
export const SETTINGS_SECTIONS: ReadonlyArray<SettingsSectionGroup> = [
  {
    id: "hizmetler",
    title: "settings2.group.services",
    sections: [
      { id: "randevu", title: "settings2.section.randevu", pages: ["Settings › Appointment service"], secrets: ["appointments.api_key"], probe: "appointments" },
      { id: "model", title: "settings2.section.model", pages: ["Settings › Model"], secrets: ["model.api_key"], probe: "model" },
      { id: "stt", title: "settings2.section.stt", pages: ["Settings › Speech to text"], secrets: ["stt.api_key"], probe: "stt" },
      { id: "tts", title: "settings2.section.tts", pages: ["Settings › Text to speech"], secrets: ["tts.api_key"], probe: "tts" },
    ],
  },
  {
    id: "kiosk",
    title: "settings2.group.kiosk",
    sections: [
      { id: "ses-maskot", title: "settings2.section.sesMaskot", pages: ["Settings › Voice", "Settings › Mascot and sound"] },
      { id: "sorular-medya", title: "settings2.section.sorularMedya", pages: ["Settings › Questions and media", "Settings › Voice and video"] },
      { id: "cocuklar", title: "settings2.section.cocuklar", pages: ["Settings › Children"] },
      { id: "ozellikler", title: "settings2.section.ozellikler", pages: ["Settings › Features", "Settings › Interview"], secrets: ["mascot.generator_key"] },
      // Owner decision 197: the host and colleague are the kiosk's, not the system's.
      { id: "sunucu", title: "settings2.section.sunucu", pages: ["Settings › Host and colleague"] },
    ],
  },
  {
    id: "sistem",
    title: "settings2.group.system",
    sections: [
      { id: "erisim", title: "settings2.section.erisim", pages: ["Access"] },
      { id: "veritabani", title: "settings2.section.veritabani", pages: ["Database"], probe: "database" },
      // Owner decision 186: the backups' copy folder off the server.
      { id: "yedekler", title: "settings2.section.yedekler", pages: ["Settings › Backups"] },
      { id: "sinirlar", title: "settings2.section.sinirlar", pages: ["Settings › Limits"] },
    ],
  },
];

export const ALL_SECTIONS: ReadonlyArray<SettingsSection> = SETTINGS_SECTIONS.flatMap((g) => g.sections);
const FALLBACK_SECTION = ALL_SECTIONS[ALL_SECTIONS.length - 1]!;

/** The section a registry page belongs to. */
export function sectionOfPage(page: string): SettingsSection {
  return ALL_SECTIONS.find((s) => s.pages.includes(page)) ?? FALLBACK_SECTION;
}

/** The section a write-only key belongs to, or null (a key of a paid cloud provider: off on the pod). */
export function sectionOfSecret(name: string): SettingsSection | null {
  return ALL_SECTIONS.find((s) => s.secrets?.includes(name)) ?? null;
}

export const sectionAnchor = (id: string) => `bolum-${id}`;

/** The section an address fragment (`#bolum-tts`) or a search link (`?hl=setting:tts.wire`) names. */
export function sectionFromAddress(hash: string, search: string, items: ReadonlyArray<SettingItem>): SettingsSection {
  const hl = new URLSearchParams(search).get("hl");
  if (hl?.startsWith("setting:")) {
    const item = items.find((i) => i.key === hl.slice("setting:".length));
    if (item) return sectionOfPage(item.page);
  }
  const id = hash.replace(/^#/, "").replace(/^bolum-/, "");
  return ALL_SECTIONS.find((s) => s.id === id) ?? ALL_SECTIONS[0]!;
}

/** The first sentence of a help text: the one line shown next to the label (the rest is under "Teknik ayrıntı"). */
export function helpLine(help: string): { line: string; rest: string } {
  const text = help.trim();
  const m = /^(.+?[.!?])(\s+|$)/su.exec(text);
  if (!m || m[1]!.length >= text.length) return { line: text, rest: "" };
  return { line: m[1]!, rest: text.slice(m[0].length).trim() };
}

/** The settings matching a search (every section), or the section's own, with "only off their default". */
export function sectionItems(doc: SettingsDoc, section: SettingsSection, query: string, onlyChanged: boolean, lang: Lang): SettingItem[] {
  const words = foldText(query).split(/\s+/).filter(Boolean);
  return doc.items.filter((item) => {
    if (onlyChanged && !doc.changed.includes(item.key)) return false;
    if (!words.length) return sectionOfPage(item.page).id === section.id;
    const hay = foldText([settingLabel(lang, item.key), settingHelp(lang, item.key), item.key, translateOr(lang, `page.${item.page}`, pageTail(item.page))].join(" "));
    return words.every((w) => hay.includes(w));
  });
}

/** The section a key most likely sits in, from its name alone (the search's breadcrumb, before the registry is read). */
export function sectionOfKey(key: string): SettingsSection | null {
  const rules: Array<[RegExp, string]> = [
    [/^appointments\./, "randevu"],
    [/^model\./, "model"],
    [/^stt\./, "stt"],
    [/^tts\./, "tts"],
    [/^(voice\.|vela\.|mascot\.clips_enabled$|pen_sound\.|ui\.|celebrations\.|stage\.)/, "ses-maskot"],
    [/^(media\.|followup\.blocked_items$)/, "sorular-medya"],
    [/^child\./, "cocuklar"],
    [/^access\./, "erisim"],
    [/^database\./, "veritabani"],
    [/^(lookup\.|booth\.|previsit\.retention_days$)/, "sinirlar"],
    [/^(host\.|colleague\.)/, "sunucu"],
  ];
  const id = rules.find(([re]) => re.test(key))?.[1] ?? "ozellikler";
  return ALL_SECTIONS.find((s) => s.id === id) ?? null;
}
