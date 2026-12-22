"use client";
import { Card, CardHeader, InlineError, KpiCard } from "@onvizit/ui";
import { Button } from "@/components/ui";
import { fmtDate, fmtNumber } from "@onvizit/ui/format";
import { useEffect, useState } from "react";
import { DataCard } from "@/components/DataCard";
import { Screen } from "@/components/Screen";
import { ShortId } from "@/components/ShortId";
import { departmentLabel, languageLabel, redactionLabel, voiceLabel } from "@/lib/labels";
import { metaLine } from "@/lib/meta";
import { researchSentence } from "@/lib/sentence";
import type { Research, ResearchError, ResearchItem, ResearchTranscript } from "@/lib/types";
import { goToLogin, opsCredentials, opsUrl, readError, useOps, type OpsError } from "@/lib/useOps";

/** Operator-facing text for each consent/integrity check of services/api research_corpus. */
export function errorText(e: ResearchError): string {
  switch (e.code) {
    case "consent_count_mismatch":
      return `Araştırma onayı olmayan kayıt var: ${fmtNumber(e.records ?? 0)} kayıt, ${fmtNumber(e.active_consents ?? 0)} geçerli araştırma onayı. Hiçbir kayıt gösterilmiyor; kayıt sorumlusu ve veri koruma görevlisi incelemeli.`;
    case "consent_version_missing":
      return "Kayıtta araştırma onay metni sürümü yok; kayıt gösterilmiyor.";
    case "record_incomplete":
      return "Kayıt bir günden uzun süredir tamamlanmadı (arka plan işi yarım kaldı).";
    case "record_unreadable":
      return "Kayıt dosyası okunamadı.";
    case "unexpected_object":
      return "Kayıt altında beklenmeyen dosya var (ham ses ya da bilinmeyen biçim); kayıt gösterilmiyor.";
    case "retention_overdue":
      return "Saklama süresi geçmiş; kayıt silinmeliydi.";
    default:
      return e.code;
  }
}

function redactions(item: ResearchItem): string {
  const r = item.anonymisation.text_redactions;
  if (r === null) return "Kural sayımı yok (eski kayıt)";
  const parts = Object.entries(r).map(([k, n]) => `${redactionLabel(k)} ${fmtNumber(n)}`);
  return parts.length ? parts.join(" · ") : "Değiştirilen metin yok";
}

type Reading = { id: string; state: "loading" } | { id: string; state: "ready"; transcript: ResearchTranscript } | { id: string; state: "error"; error: OpsError };
type Playing = { id: string; clip: string; url?: string; error?: OpsError };

async function fetchOrThrow(url: string, accept: string): Promise<Response> {
  const r = await fetch(url, { headers: { Accept: accept }, cache: "no-store", ...opsCredentials() });
  if (r.status === 401) {
    goToLogin();
    throw { code: "unauthorized", message: "Oturum sona erdi.", retryable: false } satisfies OpsError;
  }
  if (!r.ok) throw await readError(r);
  return r;
}

const asError = (e: unknown): OpsError =>
  typeof e === "object" && e !== null && "message" in e ? (e as OpsError) : { code: "network", message: "Bağlantı kurulamadı.", retryable: true };

/** What a batch download asks for: chosen records, or every record created in a span of days. */
type BatchSelection = { research_ids: string[] } | { date_from: string; date_to: string };
type BatchState = { state: "idle" } | { state: "loading" } | { state: "done"; name: string } | { state: "error"; error: OpsError };
const DEFAULT_BATCH_LIMIT = 200;

function archiveName(r: Response): string {
  const m = /filename="([A-Za-z0-9._-]+\.zip)"/.exec(r.headers.get("content-disposition") ?? "");
  return m?.[1] ?? "onvizit-arastirma.zip";
}

/** Hands a fetched archive to the browser's download. */
function saveBlob(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export function ResearchScreen() {
  const research = useOps<Research>("research");
  const d = research.status === "ready" ? research.data.data : null;
  const [reading, setReading] = useState<Reading | null>(null);
  const [playing, setPlaying] = useState<Playing | null>(null);
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const [range, setRange] = useState({ from: "", to: "" });
  const [batch, setBatch] = useState<BatchState>({ state: "idle" });

  useEffect(() => () => {
    if (playing?.url) URL.revokeObjectURL(playing.url);
  }, [playing]);

  // Each read and each play is a separate request, audited by services/api with the ops user.
  const read = async (id: string) => {
    setReading({ id, state: "loading" });
    try {
      const r = await fetchOrThrow(opsUrl(`research/${id}/transcript`), "application/json");
      setReading({ id, state: "ready", transcript: (await r.json()) as ResearchTranscript });
    } catch (e) {
      setReading({ id, state: "error", error: asError(e) });
    }
  };
  const play = async (id: string, clip: string) => {
    setPlaying({ id, clip });
    try {
      const r = await fetchOrThrow(opsUrl(`research/${id}/audio/${clip}`), "audio/mpeg");
      setPlaying({ id, clip, url: URL.createObjectURL(await r.blob()) });
    } catch (e) {
      setPlaying({ id, clip, error: asError(e) });
    }
  };

  // Batch download: one request, one archive, one audit entry (services/api lists what was included).
  const limit = d?.batch_max_records ?? DEFAULT_BATCH_LIMIT;
  const listed = d?.items.filter((i) => i.status === "complete").map((i) => i.research_id) ?? [];
  const chosen = listed.filter((id) => selected.has(id));
  const overLimit = chosen.length > limit;
  const rangeBackwards = range.from !== "" && range.to !== "" && range.to < range.from;
  const toggle = (id: string, on: boolean) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  const download = async (selection: BatchSelection) => {
    setBatch({ state: "loading" });
    try {
      const r = await fetch(opsUrl("research/batch"), {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/zip, application/json" },
        body: JSON.stringify(selection),
        cache: "no-store",
        ...opsCredentials(),
      });
      if (r.status === 401) {
        goToLogin();
        return;
      }
      if (!r.ok) throw await readError(r);
      const name = archiveName(r);
      saveBlob(await r.blob(), name);
      setBatch({ state: "done", name });
    } catch (e) {
      setBatch({ state: "error", error: asError(e) });
    }
  };
  const batchControls = (
    <div className="ops-form ops-batch" role="group" aria-labelledby="toplu-indirme">
      <h4 id="toplu-indirme">Toplu indirme</h4>
      <p className="ops-sub">
        Anonimleştirilmiş sesler, döküm parçaları ve içerik listesi tek arşivde iner; dosya adlarında ve listede ad ya da kimlik numarası yoktur. Tek seferde en çok {fmtNumber(limit)} kayıt
        indirilebilir. Yalnızca platform operatörü indirebilir; her indirme, içindeki kayıtlarla birlikte denetim kaydına yazılır.
      </p>
      <div className="ops-actions">
        <Button variant="secondary" loading={batch.state === "loading"} disabled={!chosen.length || overLimit} onClick={() => void download({ research_ids: chosen })}>
          {`Seçilenleri indir (${fmtNumber(chosen.length)})`}
        </Button>
        <label>
          Başlangıç tarihi
          <input type="date" value={range.from} max={range.to || undefined} onChange={(e) => setRange({ ...range, from: e.currentTarget.value })} />
        </label>
        <label>
          Bitiş tarihi
          <input type="date" value={range.to} min={range.from || undefined} onChange={(e) => setRange({ ...range, to: e.currentTarget.value })} />
        </label>
        <Button
          variant="secondary"
          loading={batch.state === "loading"}
          disabled={!range.from || !range.to || rangeBackwards}
          onClick={() => void download({ date_from: range.from, date_to: range.to })}
        >
          Tarih aralığını indir
        </Button>
      </div>
      {overLimit ? (
        <p className="ops-sub" role="status">{`${fmtNumber(chosen.length)} kayıt seçildi; tek seferde en çok ${fmtNumber(limit)} kayıt indirilebilir. Seçimi daraltın.`}</p>
      ) : rangeBackwards ? (
        <p className="ops-sub" role="status">Bitiş tarihi başlangıçtan önce olamaz.</p>
      ) : batch.state === "loading" ? (
        <p className="ops-sub" role="status">Arşiv hazırlanıyor…</p>
      ) : batch.state === "done" ? (
        <p className="ops-sub" role="status">
          Arşiv indirildi: <code>{batch.name}</code>
        </p>
      ) : batch.state === "error" ? (
        <p className="ops-sub" role="status">{batch.error.message}</p>
      ) : null}
    </div>
  );

  return (
    <Screen
      title="Araştırma"
      meta={metaLine(research.status === "ready" ? research.data.updated_at : null, "Anonimleştirilmiş derlem", d ? `${fmtNumber(d.totals.records)} kayıt` : null)}
      source={research.status === "ready" ? research.data : null}
      focal={
        research.status === "error"
          ? { state: "error", error: <InlineError reason={research.error.message} onRetry={research.reload} /> }
          : d
            ? {
                state: "ready",
                label: "Araştırma derlemi",
                icon: "archive",
                tone: d.errors.length ? "red" : "accent",
                sentence: researchSentence(d),
                kpis: [
                  { label: "Kayıt", value: fmtNumber(d.totals.records), context: "araştırma onayıyla" },
                  { label: "Sesli", value: fmtNumber(d.totals.with_audio), context: "ses dönüştürülmüş" },
                  { label: "Okuma metni", value: fmtNumber(d.totals.with_passage), context: "sesli okuma" },
                ],
              }
            : { state: "loading" }
      }
      side={
        <KpiCard
          className="glass"
          label="Saklama süresi"
          value={d ? (d.retention_days ? `${fmtNumber(d.retention_days)} gün` : "Belirlenmedi") : "—"}
          context={d && !d.ethics_approval_ref_set ? "etik kurul onay numarası girilmemiş" : "etik kurul onayına göre"}
        />
      }
    >
      {d?.errors.length ? (
        <Card as="section" aria-labelledby="arastirma-hata" className="ops-card glass-thick">
          <CardHeader title="Denetim hataları" id="arastirma-hata" />
          <div role="alert">
            <ul>
              {d.errors.map((e, i) => (
                <li key={`${e.code}-${e.research_id ?? i}`}>
                  {errorText(e)} {e.research_id ? <ShortId id={e.research_id} /> : null}
                </li>
              ))}
            </ul>
          </div>
        </Card>
      ) : null}
      <DataCard title="Kayıtlar" meta="Ad, kimlik numarası, oturum ve personel bilgisi tutulmaz. Döküm ve ses yalnızca platform operatörü rolüne açılır; her açılış denetim kaydına yazılır." state={research} skeleton="row">
        {(r) =>
          r.items.length ? (
            <>
            {batchControls}
            <table className="ops-table">
              <caption className="ops-visually-hidden">Araştırma kayıtları</caption>
              <thead>
                <tr>
                  <th scope="col">
                    <input
                      type="checkbox"
                      aria-label="Tüm kayıtları seç"
                      checked={listed.length > 0 && chosen.length === listed.length}
                      onChange={(e) => setSelected(e.currentTarget.checked ? new Set(listed) : new Set())}
                    />
                  </th>
                  <th scope="col">Kayıt</th>
                  <th scope="col">Bölüm · dil</th>
                  <th scope="col">Onay sürümü</th>
                  <th scope="col">Anonimleştirme</th>
                  <th scope="col">Saklama sonu</th>
                  <th scope="col">Erişim</th>
                </tr>
              </thead>
              <tbody>
                {r.items.map((item) => (
                  <tr key={item.research_id}>
                    <td>
                      {item.status === "complete" ? (
                        <input
                          type="checkbox"
                          aria-label={`Kaydı seç ${item.research_id}`}
                          checked={selected.has(item.research_id)}
                          onChange={(e) => toggle(item.research_id, e.currentTarget.checked)}
                        />
                      ) : null}
                    </td>
                    <th scope="row">
                      <ShortId id={item.research_id} />
                      <div className="ops-sub">{fmtDate(item.created_at)}</div>
                    </th>
                    <td>
                      {departmentLabel(item.department)} · {languageLabel(item.language)}
                    </td>
                    <td>
                      <code>{item.terms_version ?? "—"}</code>
                    </td>
                    <td>
                      {item.status === "building" ? "Hazırlanıyor" : voiceLabel(item.anonymisation.voice)}
                      <div className="ops-sub">{redactions(item)}</div>
                    </td>
                    <td>{item.retention_due ? fmtDate(item.retention_due) : "Belirlenmedi"}</td>
                    <td>
                      <div className="ops-actions">
                        {item.status === "complete" ? (
                          <Button variant="secondary" onClick={() => void read(item.research_id)}>
                            Dökümü oku
                          </Button>
                        ) : null}
                        {Array.from({ length: item.audio_clips }, (_, n) => String(n + 1)).map((clip) => (
                          <Button key={clip} variant="secondary" onClick={() => void play(item.research_id, clip)}>
                            {`Dinle ${clip}`}
                          </Button>
                        ))}
                        {item.passage ? (
                          <Button variant="secondary" onClick={() => void play(item.research_id, "passage")}>
                            Dinle (okuma metni)
                          </Button>
                        ) : null}
                      </div>
                      {playing?.id === item.research_id ? (
                        playing.error ? (
                          <p className="ops-sub" role="status">{playing.error.message}</p>
                        ) : playing.url ? (
                          <audio controls autoPlay src={playing.url} aria-label={`Anonimleştirilmiş ses ${playing.clip}`} />
                        ) : (
                          <p className="ops-sub" role="status">Ses yükleniyor…</p>
                        )
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            </>
          ) : (
            <p>{r.totals.records ? "Gösterilebilecek kayıt yok; denetim hatalarına bakın." : "Henüz araştırma kaydı yok."}</p>
          )
        }
      </DataCard>
      {reading ? (
        <Card as="section" aria-labelledby="dokum-title" className="ops-card glass-thick">
          <CardHeader title="Anonimleştirilmiş döküm" id="dokum-title" meta={<ShortId id={reading.id} />} />
          {reading.state === "loading" ? <p role="status">Döküm yükleniyor…</p> : null}
          {reading.state === "error" ? <p role="status">{reading.error.message}</p> : null}
          {reading.state === "ready" ? (
            <div lang={reading.transcript.language}>
              <h4>Anlatım</h4>
              {reading.transcript.narrative.length ? reading.transcript.narrative.map((n, i) => <p key={i}>{n}</p>) : <p>Anlatım yok.</p>}
              {Object.keys(reading.transcript.free_text_answers).length ? (
                <>
                  <h4>Serbest yanıtlar</h4>
                  <dl>
                    {Object.entries(reading.transcript.free_text_answers).map(([k, v]) => (
                      <div key={k}>
                        <dt>
                          <code>{k}</code>
                        </dt>
                        <dd>{v}</dd>
                      </div>
                    ))}
                  </dl>
                </>
              ) : null}
              {reading.transcript.summary_text ? (
                <>
                  <h4>Özet</h4>
                  <p>{reading.transcript.summary_text}</p>
                </>
              ) : null}
            </div>
          ) : null}
        </Card>
      ) : null}
      <DataCard title="Dağılım" meta="Güne, bölüme ve dile göre kayıt sayısı" state={research} skeleton="row">
        {(r) => (
          <div className="ops-grid-3">
            <CountTable caption="Güne göre kayıtlar" head="Gün" rows={r.by_day.map((x) => [fmtDate(x.day), x.count])} />
            <CountTable caption="Bölüme göre kayıtlar" head="Bölüm" rows={r.by_department.map((x) => [departmentLabel(x.department), x.count])} />
            <CountTable caption="Dile göre kayıtlar" head="Dil" rows={r.by_language.map((x) => [languageLabel(x.language), x.count])} />
          </div>
        )}
      </DataCard>
    </Screen>
  );
}

function CountTable({ caption, head, rows }: { caption: string; head: string; rows: Array<[string, number]> }) {
  return (
    <table className="ops-table">
      <caption>{caption}</caption>
      <thead>
        <tr>
          <th scope="col">{head}</th>
          <th scope="col" className="num">
            Kayıt
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.length ? (
          rows.map(([label, n]) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              <td className="num">{fmtNumber(n)}</td>
            </tr>
          ))
        ) : (
          <tr>
            <td colSpan={2}>Kayıt yok.</td>
          </tr>
        )}
      </tbody>
    </table>
  );
}
