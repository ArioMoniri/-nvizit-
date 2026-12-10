"use client";
import { EmptyState, InlineError, KpiCard, StatusBadge } from "@onvizit/ui";
import { Histogram } from "@onvizit/ui/charts/Histogram";
import { fmtDateTime, fmtNumber, fmtPercent } from "@onvizit/ui/format";
import { DataCard } from "@/components/DataCard";
import { Screen } from "@/components/Screen";
import { useRange } from "@/components/useRange";
import { histBins, percentiles } from "@/lib/charts";
import { metaLine } from "@/lib/meta";
import { voiceSentence } from "@/lib/sentence";
import type { Voice } from "@/lib/types";
import { useOps } from "@/lib/useOps";

const JOB_BADGE = {
  succeeded: { status: "ok", label: "Tamamlandı" },
  running: { status: "waiting", label: "Sürüyor" },
  failed: { status: "alarm", label: "Başarısız" },
} as const;

const ms = (s: number | null) => (s === null ? "—" : `${fmtNumber(s * 1000)} ms`);

export function VoiceScreen() {
  const [range, setRange] = useRange();
  const voice = useOps<Voice>("voice", { range });
  const d = voice.status === "ready" ? voice.data.data : null;

  return (
    <Screen
      title="Ses"
      meta={metaLine(voice.status === "ready" ? voice.data.updated_at : null, "Seslendirme ve ses tanıma", d?.clips.requests ? `${fmtNumber(d.clips.requests)} klip isteği` : null)}
      range={{ value: range, onChange: setRange }}
      source={voice.status === "ready" ? voice.data : null}
      focal={
        voice.status === "error"
          ? { state: "error", error: <InlineError reason={voice.error.message} onRetry={voice.reload} /> }
          : d
            ? {
                state: "ready",
                label: "Ses hattı",
                icon: "mic",
                sentence: voiceSentence(d),
                kpis: [
                  { label: "Şimdi", value: d.clips.coverage === null ? "—" : fmtPercent(d.clips.coverage, { digits: 1 }), context: "hazır klip kapsamı" },
                  { label: "Karma uyuşmazlığı", value: d.clips.hash_mismatches === null ? "—" : fmtNumber(d.clips.hash_mismatches), context: "hedef 0 (P11)" },
                  { label: "STT ilk sonuç p95", value: ms(d.stt_latency.p95), context: "ses tanıma gecikmesi" },
                ],
                chart: (
                  <Histogram
                    ariaLabel="Ses tanıma ilk kısmi sonuç gecikmesinin dağılımı, milisaniye"
                    bins={histBins(d.stt_latency, 1000)}
                    percentiles={percentiles(d.stt_latency, 1000)}
                    unit="ms"
                    height={220}
                    empty={{ title: "Ses tanıma ölçümü yok", description: "Sesli oturumlar başladığında ilk kısmi sonuç gecikmesi burada dağılım olarak görünür." }}
                  />
                ),
              }
            : { state: "loading" }
      }
      kpis={
        <>
          <KpiCard className="glass"
            label="HB-C10 değerlendirmesi"
            value={d?.hb_c10 ? (d.hb_c10.passed ? "Geçti" : "Kaldı") : "—"}
            context={d?.hb_c10?.wer !== undefined ? `WER ${fmtPercent(d.hb_c10.wer, { digits: 1 })}` : "henüz değerlendirme yok"}
            href="#hb-c10"
          />
          <KpiCard className="glass"
            label="Klip derlemeleri"
            value={d ? fmtNumber(d.build_jobs.length) : "—"}
            context="ElevenLabs derleme işi"
            href="#derlemeler"
          />
        </>
      }
    >
      <DataCard title="Ses tanıma güveni" meta="Dağılım · p50 · p95 · p99" state={voice}>
        {(v) => (
          <Histogram
            ariaLabel="Ses tanıma güven puanı dağılımı"
            bins={histBins(v.stt_confidence)}
            percentiles={percentiles(v.stt_confidence)}
            empty={{ title: "Güven ölçümü yok", description: "Ses tanıma sonuç verdikçe güven dağılımı burada görünür." }}
          />
        )}
      </DataCard>
      <DataCard id="hb-c10" title="HB-C10 değerlendirmesi" meta="Geçerli ses tanıma modeli" state={voice} skeleton="row">
        {(v) =>
          v.hb_c10 ? (
            <dl className="ops-kv">
              <dt>Sonuç</dt>
              <dd>
                <StatusBadge status={v.hb_c10.passed ? "ok" : "alarm"} label={v.hb_c10.passed ? "Geçti" : "Kaldı"} size="sm" />
              </dd>
              <dt>Model</dt>
              <dd>
                <code>{v.hb_c10.model ?? "—"}</code>
              </dd>
              <dt>WER</dt>
              <dd>
                {v.hb_c10.wer === undefined ? "—" : fmtPercent(v.hb_c10.wer, { digits: 1 })}
                {v.hb_c10.threshold_wer === undefined ? "" : ` (eşik ${fmtPercent(v.hb_c10.threshold_wer, { digits: 1 })})`}
              </dd>
              <dt>Tarih</dt>
              <dd>{v.hb_c10.at ? fmtDateTime(v.hb_c10.at) : "—"}</dd>
            </dl>
          ) : (
            <EmptyState
              compact
              title="Henüz değerlendirme yok"
              description="Geçerli model için HB-C10 değerlendirmesi çalıştırıldığında sonuç burada görünür."
            />
          )
        }
      </DataCard>
      <DataCard id="derlemeler" title="ElevenLabs klip derlemeleri" meta="Dış ağ çıkışı engel kanıtıyla" state={voice} skeleton="row">
        {(v) =>
          v.build_jobs.length ? (
            <table className="ops-table">
              <caption className="ops-visually-hidden">Klip derleme işleri</caption>
              <thead>
                <tr>
                  <th scope="col">İş</th>
                  <th scope="col">Durum</th>
                  <th scope="col" className="num">Klip</th>
                  <th scope="col">Çıkış engeli</th>
                  <th scope="col">Bitiş</th>
                </tr>
              </thead>
              <tbody>
                {v.build_jobs.map((j) => {
                  const b = JOB_BADGE[j.status as keyof typeof JOB_BADGE] ?? { status: "neutral" as const, label: j.status };
                  const proof = j.egress_deny_proof;
                  return (
                    <tr key={j.job_id}>
                      <th scope="row">
                        <code>{j.job_id}</code>
                      </th>
                      <td>
                        <StatusBadge status={b.status} label={b.label} size="sm" />
                      </td>
                      <td className="num">{j.clips === null ? "—" : fmtNumber(j.clips)}</td>
                      <td>
                        {proof ? (
                          <>
                            <StatusBadge status={proof.denied ? "ok" : "alarm"} label={proof.denied ? "Engellendi" : "Engellenmedi"} size="sm" />
                            <div className="ops-sub">
                              <code>{proof.evidence_ref}</code> · {fmtDateTime(proof.checked_at)}
                            </div>
                          </>
                        ) : (
                          <StatusBadge status="alarm" label="Kanıt yok" size="sm" />
                        )}
                      </td>
                      <td>{j.finished_at ? fmtDateTime(j.finished_at) : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          ) : (
            <p>Kayıtlı klip derleme işi yok.</p>
          )
        }
      </DataCard>
    </Screen>
  );
}
