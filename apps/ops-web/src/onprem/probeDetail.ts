/**
 * What a speech or de-identification probe found (`detail` of `POST /admin/v1/probe/{target}`), as one line
 * for the administrator and as the settings "Bunu kullan" saves. Field names, kinds and paths only: the
 * answer never carries a key, an address or content.
 */
import type { SettingValue } from "@/lib/adminApi";

export type ProbeDetail = {
  request?: { wire?: string; file_field?: string; content_type?: string; audio_format?: string; fields?: string[]; mode?: string };
  configured?: boolean;
  response?: { status?: number; content_type?: string; keys?: string[]; text_path?: string | null; kind?: string; audio_path?: string };
  audio?: { format?: string | null; bytes?: number; duration_ms?: number | null; output?: string | null };
};

const KIND_TR: Record<string, string> = { audio: "ses dosyası", base64: "base64", url: "adres", file: "dosya yolu" };

/** "İstek: multipart (file), wav16k · Yanıt 200 application/json, metin: result.text · Ses: wav, 1.000 ms → mp3" */
export function describeDetail(d: ProbeDetail, fmt: (n: number) => string): string {
  const parts: string[] = [];
  const q = d.request;
  if (q?.mode) parts.push(`İstek: ${q.mode}`);
  else if (q?.wire) {
    const extra = q.file_field ? ` (${q.file_field})` : q.content_type ? ` (${q.content_type})` : "";
    const fields = q.fields?.length ? ` {${q.fields.join(", ")}}` : "";
    parts.push(`İstek: ${q.wire}${extra}${q.audio_format ? `, ${q.audio_format}` : ""}${fields}`);
  }
  const r = d.response;
  if (r) {
    let line = `Yanıt${r.status ? ` ${r.status}` : ""}${r.content_type ? ` ${r.content_type}` : ""}`;
    if (r.text_path !== undefined) line += r.text_path === null ? ", metin bulunamadı" : `, metin: ${r.text_path || "gövdenin kendisi"}`;
    if (r.kind) line += `, ${KIND_TR[r.kind] ?? r.kind}${r.audio_path ? `: ${r.audio_path}` : ""}`;
    const nothingFound = r.text_path === null || (r.text_path === undefined && !r.kind);
    if (r.keys?.length && nothingFound) line += ` (alanlar: ${r.keys.slice(0, 12).join(", ")})`;
    parts.push(line);
  }
  const a = d.audio;
  if (a?.format || a?.duration_ms) {
    const length = a.duration_ms != null ? `, ${fmt(a.duration_ms)} ms` : "";
    parts.push(`Ses: ${a.format ?? "?"}${length}${a.output && a.output !== a.format ? ` → ${a.output}` : ""}`);
  }
  return parts.join(" · ");
}

/** The settings that keep what the probe found; null when there is nothing to keep. */
export function detectedSettings(target: string, d: ProbeDetail | undefined): Record<string, SettingValue> | null {
  if (!d) return null;
  const out: Record<string, SettingValue> = {};
  if (target === "stt") {
    const q = d.request;
    if (q?.wire && d.configured === false) {
      out["stt.wire"] = q.wire;
      if (q.file_field) out["stt.file_field"] = q.file_field;
    }
    const path = d.response?.text_path;
    if (typeof path === "string" && path) out["stt.text_path"] = path;
  } else if (target === "tts" || target === "tts_secondary") {
    const r = d.response;
    if (target === "tts" && r?.kind && ["audio", "base64", "url", "file"].includes(r.kind)) out["tts.response"] = r.kind;
    if (r?.audio_path) out[target === "tts" ? "tts.audio_path" : "tts.secondary_audio_path"] = r.audio_path;
  }
  return Object.keys(out).length ? out : null;
}
