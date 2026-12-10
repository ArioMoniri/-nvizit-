import "server-only";
import { z } from "zod";
import { Department, LanguageList, PhraseList, type LanguageInfo } from "@/lib/schemas";
import { env } from "./env";
import { callApi } from "./upstream";

/** How long the api's department and language lists are reused in this server process. */
export const CATALOG_TTL_MS = 60_000;
/** After a failed fetch, the fallback is used this long before the api is asked again. */
const FAILURE_TTL_MS = 10_000;
/** /bff/context waits on this list: fail fast and fall back. */
const TIMEOUT_MS = 3_000;

const cache = new Map<string, { until: number; value: unknown }>();

/** Tests only. */
export function clearCatalogCache(): void {
  cache.clear();
}

/** GET a booth list from services/api (device token); null on any failure. Both outcomes are cached briefly. */
async function cachedList<S extends z.ZodTypeAny>(path: string, schema: S): Promise<z.infer<S> | null> {
  const hit = cache.get(path);
  if (hit && Date.now() < hit.until) return hit.value as z.infer<S> | null;
  let value: z.infer<S> | null = null;
  try {
    const { res } = await callApi(path, { method: "GET", timeoutMs: TIMEOUT_MS });
    const parsed = res.ok ? schema.safeParse(await res.json()) : null;
    if (parsed?.success) value = parsed.data;
  } catch {
    value = null;
  }
  cache.set(path, { until: Date.now() + (value === null ? FAILURE_TTL_MS : CATALOG_TTL_MS), value });
  return value;
}

/** Departments from the content packs (api); BOOTH_DEPARTMENTS only when the api cannot be reached. */
export async function departments(): Promise<Department[]> {
  return (await cachedList("/booth/departments", z.array(Department))) ?? env.departments();
}

/** Turkish only: what an older api (no /booth/languages) or an unreachable one supports. */
export const FALLBACK_LANGUAGES: LanguageInfo[] = [{ code: "tr", name: "Türkçe", dir: "ltr", reviewed: true }];

export async function languages(): Promise<LanguageInfo[]> {
  const list = await cachedList("/booth/languages", LanguageList);
  return list && list.length > 0 ? list : FALLBACK_LANGUAGES;
}

/** Assistant phrases in one session language; null on an older api or any failure (the booth uses its dictionary). */
export async function phrases(lang: string): Promise<PhraseList | null> {
  return cachedList(`/booth/phrases?lang=${encodeURIComponent(lang)}`, PhraseList);
}
