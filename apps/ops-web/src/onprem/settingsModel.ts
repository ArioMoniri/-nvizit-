/**
 * Turning a registry entry (`GET /admin/v1/settings`) into an input and back. No key is named here:
 * the kind of input, its limits and its group all come from the registry, so a setting added on the
 * server shows up without a change to this app.
 */
import type { SettingItem, SettingLimits, SettingValue, SettingsDoc } from "@/lib/adminApi";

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
    if (entries.some(([, v]) => typeof v !== "string")) return bad("settings.invalid.json");
    if (limits?.maxProperties !== undefined && entries.length > limits.maxProperties) return bad("settings.invalid.maxItems", { max: limits.maxProperties });
    return { ok: true, value: Object.fromEntries(entries) as Record<string, string> };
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
