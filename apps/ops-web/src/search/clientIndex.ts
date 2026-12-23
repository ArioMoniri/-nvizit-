/**
 * The sources the panel searches itself (`where: "client"` in searchSources.json): its pages, its safe
 * actions, the runtime settings (key, Turkish and English name and help) and the endpoints. Nothing here
 * comes from the API, so it answers offline and at once. Each entry carries the roles that may see it:
 * a page or action a role cannot open is never offered.
 */
import { PANEL_PAGES, ACCOUNT_MANAGERS, RECORD_VIEWERS, SETTINGS_WRITERS, hasRole } from "@/onprem/nav";
import { translate, type Lang } from "@/onprem/i18n";
import { SETTING_TEXT_EN, SETTING_TEXT_TR } from "@/onprem/settingTexts";
import { sectionOfKey } from "@/onprem/settingsModel";
import { ENDPOINT_TR, PROBE_TARGETS } from "@/screens/onprem/Connections";
import { fold, words } from "./fold";
import type { SourceId } from "./searchSources";

export type ClientAction = { kind: "probe"; target: string } | { kind: "lang"; lang: Lang };

export type SearchResult = {
  source: SourceId;
  ref: string;
  title: string;
  detail: string;
  href: string | null;
  department?: string | null;
  date?: string;
  clinical_severity?: "red" | "non_red";
  completion?: string | null;
  action?: ClientAction;
};

type Entry = SearchResult & { roles: ReadonlyArray<string>; haystack: string; head: string };

const OPERATOR = ["platform_operator"];

const settingKeys = (): string[] =>
  Object.keys(SETTING_TEXT_TR)
    .filter((k) => k.startsWith("setting.") && !k.endsWith(".help") && !k.includes("="))
    .map((k) => k.slice("setting.".length));

const text = (table: Record<string, string>, key: string) => table[key] ?? "";

function localDay(now: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}

const built = new Map<string, Entry[]>();

/** Every client entry for one language (the other language's words find it too), built once a day. */
export function clientEntries(lang: Lang, now: Date = new Date()): Entry[] {
  const key = `${lang}:${localDay(now)}`;
  let entries = built.get(key);
  if (!entries) {
    entries = buildEntries(lang, now);
    built.set(key, entries);
  }
  return entries;
}

function buildEntries(lang: Lang, now: Date): Entry[] {
  const other: Lang = lang === "tr" ? "en" : "tr";
  const out: Entry[] = [];
  const add = (e: Omit<Entry, "haystack" | "head">, extra: string[] = []) => out.push({ ...e, head: fold(e.title), haystack: fold([e.title, e.detail, ...extra].join(" ")) });

  for (const p of PANEL_PAGES) {
    add({ source: "page", ref: p.id, title: translate(lang, p.label), detail: translate(other, p.label), href: p.href, roles: p.roles }, [p.id]);
  }

  const en = SETTING_TEXT_EN as Record<string, string>;
  const trT = SETTING_TEXT_TR as Record<string, string>;
  for (const key of settingKeys()) {
    const [label, help] = lang === "en" ? [text(en, `setting.${key}`), text(en, `setting.${key}.help`)] : [text(trT, `setting.${key}`), text(trT, `setting.${key}.help`)];
    const otherLabel = lang === "en" ? text(trT, `setting.${key}`) : text(en, `setting.${key}`);
    const otherHelp = lang === "en" ? text(trT, `setting.${key}.help`) : text(en, `setting.${key}.help`);
    // "Ayarlar › Randevu servisi": the section it opens at (on-site spec B: "randevu süre" finds its field).
    const section = sectionOfKey(key);
    const where = section ? `${translate(lang, "nav.settings")} › ${translate(lang, section.title)} · ${key}` : key;
    const otherWhere = section ? translate(other, section.title) : "";
    add({ source: "setting", ref: key, title: label || key, detail: where, href: `/ayarlar/?hl=${encodeURIComponent(`setting:${key}`)}`, roles: [] }, [key, help, otherLabel, otherHelp, otherWhere]);
  }

  for (const [id, label] of Object.entries(ENDPOINT_TR)) {
    add({ source: "connection", ref: id, title: label, detail: id, href: `/baglantilar/?hl=${encodeURIComponent(`connection:${id}`)}`, roles: [] });
  }

  const probe = lang === "en" ? "Test connection" : "Bağlantıyı dene";
  for (const target of PROBE_TARGETS) {
    add({ source: "action", ref: `probe:${target}`, title: `${probe}: ${ENDPOINT_TR[target] ?? target}`, detail: target, href: null, roles: SETTINGS_WRITERS, action: { kind: "probe", target } }, ["Bağlantıyı dene", "Test connection", "probe"]);
  }
  const today = localDay(now);
  const actions: Array<[string, string, string, string, ReadonlyArray<string>, string[]]> = [
    ["add-account", lang === "en" ? "Add an account" : "Hesap ekle", translate(lang, "nav.accounts"), "/hesaplar/?hl=action%3Aadd-account", ACCOUNT_MANAGERS, ["Hesap ekle", "Add account"]],
    ["records-today", lang === "en" ? "Today's records" : "Bugünün kayıtları", today, `/kayitlar/?from=${today}&to=${today}`, RECORD_VIEWERS, ["Bugünün kayıtları", "Today's records", "bugun"]],
    ["red-traces", lang === "en" ? "Red traces" : "Kırmızı izler", translate(lang, "nav.traces"), "/izler/?red=true", OPERATOR, ["Kırmızı izler", "Red traces"]],
    ["open-reports", lang === "en" ? "Line reports not handled" : "İşlenmemiş satır bildirimleri", translate(lang, "nav.reports"), "/bildirimler/?handled=false", OPERATOR, ["İşlenmemiş bildirimler", "unhandled reports"]],
  ];
  for (const [ref, title, detail, href, roles, extra] of actions) add({ source: "action", ref, title, detail, href, roles }, extra);
  add({ source: "action", ref: `lang:${other}`, title: other === "en" ? "Language: English" : "Dil: Türkçe", detail: lang === "en" ? "Panel language" : "Panelin dili", href: null, roles: [], action: { kind: "lang", lang: other } }, ["dil", "language", "english", "türkçe", "ingilizce"]);
  return out;
}

/**
 * The client entries a role may see that match every word of the query, best first: the name starts with
 * the first word, then the name holds every word, then the rest.
 */
export function searchClient(query: string, roles: ReadonlyArray<string>, lang: Lang, types: ReadonlyArray<SourceId> = [], now?: Date): Map<SourceId, SearchResult[]> {
  const ws = words(query);
  const groups = new Map<SourceId, SearchResult[]>();
  if (ws.length === 0) return groups;
  const scored: Array<[number, Entry]> = [];
  for (const e of clientEntries(lang, now)) {
    if (types.length && !types.includes(e.source)) continue;
    if (!hasRole(roles, e.roles)) continue;
    if (!ws.every((w) => e.haystack.includes(w))) continue;
    const score = (e.head.startsWith(ws[0]!) ? 4 : 0) + (ws.every((w) => e.head.includes(w)) ? 2 : 0) + (e.detail && fold(e.detail) === ws.join(" ") ? 1 : 0);
    scored.push([score, e]);
  }
  scored.sort((a, b) => b[0] - a[0] || a[1].title.localeCompare(b[1].title, "tr"));
  for (const [, e] of scored) {
    const result: SearchResult = { source: e.source, ref: e.ref, title: e.title, detail: e.detail, href: e.href, ...(e.action ? { action: e.action } : {}) };
    const list = groups.get(e.source) ?? [];
    list.push(result);
    groups.set(e.source, list);
  }
  return groups;
}

/** The element a `hl` anchor names on the page it opened: a settings row by its key, else the marked row. */
export function anchorSelector(anchor: string): string {
  const [kind, ...rest] = anchor.split(":");
  const value = rest.join(":");
  const quoted = value.replace(/["\\]/g, "\\$&");
  if (kind === "setting") return `[data-key="${quoted}"]`;
  return `[data-search-anchor="${anchor.replace(/["\\]/g, "\\$&")}"]`;
}
