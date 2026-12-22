"use client";
import { Card, CardHeader, EmptyState, InlineError, Skeleton, StatusBadge } from "@onvizit/ui";
import { Button } from "@/components/ui";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useRef, useState } from "react";
import { ShortId } from "@/components/ShortId";
import { can, fieldTr } from "@/lib/catalogue";
import { roleLabel } from "@/lib/labels";
import { CLIP_TR, type Clips, type DeltaResult } from "@/lib/questionAdmin";
import type { Load } from "@/lib/useCatalogue";

type Props = {
  clips: Load<Clips>;
  roles: string[];
  busy: boolean;
  onExport: () => Promise<unknown>;
  onImport: (delta: unknown) => Promise<DeltaResult | null>;
  onRetry: () => void;
};

const REFUSED_TR: Record<string, string> = {
  hash_mismatch: "dosyanın özeti tutmuyor",
  not_requested: "bu talepte istenmemiş",
  text_changed: "metin talepten sonra değişti",
  not_mp3: "MP3 değil",
  not_mp4: "MP4 değil",
  bad_file: "dosya okunamadı",
  bad_item: "öğe bozuk",
  qc_failed: "süre ya da boyut denetimi geçmedi",
  no_voice_clip: "önce sesi gerekli",
};

/** Klipler: the lines whose clip in Viva's voice is out of date, the clip request to carry to a connected
 * machine, and the media delta it comes back as. The pod never calls the voice or lip-sync provider. */
export function ClipsView({ clips, roles, busy, onExport, onImport, onRetry }: Props) {
  const file = useRef<HTMLInputElement>(null);
  const [result, setResult] = useState<DeltaResult | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  if (clips.status === "loading") return <Skeleton variant="card" label="Klipler yükleniyor" />;
  if (clips.status === "error") return <InlineError reason={clips.message} onRetry={onRetry} />;
  const c = clips.data;
  const allowed = can.regenerate(roles);
  return (
    <div className="qa-tree">
      <Card as="section" aria-label="Klibi güncel olmayan satırlar" className="ops-card glass-thick qa-group">
        <CardHeader label="Klibi güncel olmayan satırlar" icon="speaker" tone="neutral" meta={`${fmtNumber(c.count)} satır`} />
        <p className="ops-sub">
          Panelde değişen bir satır hemen kurum içi sesle canlı okunur (Vela); eski klip hiç çalınmaz. Viva’nın kendi sesi ve dudak eşlemeli videosu internet bağlantısı olan bir bilgisayarda üretilir: talebi dışa aktarın,
          <code> scripts/media/render-clip-requests.py</code> ile önce kuru çalıştırıp fiyatı görün, <code>--confirm</code> ile üretin ve çıkan medya paketini buradan içe aktarın.
        </p>
        {c.count ? (
          <ul className="qa-rules">
            {c.outdated.map((x) => (
              <li key={`${x.department}/${x.language}/${x.key}`} className={x.red_flag ? "qa-rule qa-rule--red" : "qa-rule"}>
                <div className="qa-rule__head">
                  <strong>{x.label}</strong>
                  <span className="ops-sub">
                    {x.department} · {x.language} · {fieldTr({ field: (x.key.split(":")[2] ?? "text") as never, part: x.key.split(":")[3] ?? "" })}
                  </span>
                  <StatusBadge status="waiting" label={CLIP_TR.outdated} size="sm" />
                  {x.red_flag ? <StatusBadge status="alarm" label="Kırmızı bayrak" size="sm" /> : null}
                </div>
                <p className="ops-sub">
                  Klip anahtarı <ShortId id={x.clip.clip_sha256} /> · {x.clip.live_tts ? "şu an canlı okunuyor" : "kurum içi kayıt var, Viva’nın sesi yok"}
                </p>
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState compact title="Bütün klipler güncel" description="Panelde değişen her satırın Viva sesiyle klibi var." />
        )}
        {allowed ? (
          <div className="ops-actions">
            <Button variant="primary" disabled={busy || !c.count} onClick={() => void onExport()}>
              Klip talebi dışa aktar
            </Button>
          </div>
        ) : null}
        <p className="ops-sub">
          Ses ayarları (paketle gelen kliplerle aynı): {c.voice.voice_id ? <code>{c.voice.voice_id}</code> : "kayıtlı ses yok, betiğe --voice-id verin"} · {c.voice.model_id ?? "—"} · {c.voice.output_format}
          {c.voice.settings_sha ? (
            <>
              {" "}
              · parmak izi <code>{c.voice.settings_sha}</code>
            </>
          ) : null}
        </p>
        <p className="ops-sub">Kurum içi ses servisi bağlıysa yalnızca sesi pod üzerinde yenilemek için Sorular sayfasında “Eski sesleri yenile” kullanılabilir; bu ses Vela’nındır, Viva’nın kliplerinin yerini tutmaz.</p>
      </Card>

      {allowed ? (
        <Card as="section" aria-label="Medya paketini içe aktar" className="ops-card glass-thick qa-group">
          <CardHeader label="Medya paketini içe aktar" icon="arrow-up" tone="neutral" />
          <p className="ops-sub">Paketteki her dosyanın özeti, talepte istenip istenmediği ve metnin talepten beri değişip değişmediği denetlenir; geçen satır “Klip güncel” olur.</p>
          <div className="ops-form">
            <label>
              Medya paketi (JSON)
              <input
                ref={file}
                type="file"
                accept="application/json,.json"
                disabled={busy}
                onChange={async (e) => {
                  const picked = e.target.files?.[0];
                  setFileError(null);
                  setResult(null);
                  if (!picked) return;
                  let body: unknown;
                  try {
                    body = JSON.parse(await picked.text());
                  } catch {
                    setFileError("Dosya bir JSON medya paketi değil.");
                    return;
                  }
                  setResult(await onImport(body));
                  if (file.current) file.current.value = "";
                }}
              />
            </label>
          </div>
          {fileError ? (
            <p role="alert" className="ops-note ops-note--warn">
              {fileError}
            </p>
          ) : null}
          {result ? (
            <div role="status" className="qa-graph">
              <p className="ops-sub">
                {fmtNumber(result.accepted)} dosya alındı, {fmtNumber(result.refused)} dosya geri çevrildi.
              </p>
              {result.results.some((r) => r.reason) ? (
                <ul>
                  {result.results
                    .filter((r) => r.reason)
                    .map((r, n) => (
                      <li key={`${r.line_id}:${r.kind}:${n}`}>
                        {r.key ?? r.line_id?.slice(0, 12)} ({r.kind === "video" ? "video" : "ses"}): {REFUSED_TR[r.reason ?? ""] ?? r.reason}
                      </li>
                    ))}
                </ul>
              ) : null}
            </div>
          ) : null}
        </Card>
      ) : null}

      <Card as="section" aria-label="Klip kitleri" className="ops-card glass-thick qa-group">
        <CardHeader label="Klip kitleri" icon="archive" tone="neutral" />
        {c.kits.length ? (
          <ul className="qa-rules">
            {c.kits.map((k) => (
              <li key={k.id} className="qa-rule">
                <div className="qa-rule__head">
                  <StatusBadge status={k.direction === "export" ? "info" : "ok"} label={k.direction === "export" ? "Talep dışa aktarıldı" : "Paket içe aktarıldı"} size="sm" />
                  <span>
                    {fmtDateTime(k.at)} · {roleLabel(k.role)}
                  </span>
                  <span className="ops-sub">{k.direction === "export" ? `${fmtNumber(k.lines)} satır` : `${fmtNumber(k.accepted)}/${fmtNumber(k.lines)} dosya alındı`}</span>
                  <ShortId id={k.file_sha256} />
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <p className="ops-sub">Henüz klip kiti yok.</p>
        )}
      </Card>
    </div>
  );
}
