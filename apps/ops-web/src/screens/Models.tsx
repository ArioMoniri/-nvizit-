"use client";
import { Button, Card, CardHeader, CompareTable, Drawer, InlineError, KpiCard, Skeleton, SourceFooter, StatusBadge, type Status } from "@onvizit/ui";
import { fmtDateTime, fmtDuration, fmtNumber, fmtPercent } from "@onvizit/ui/format";
import { useState, type FormEvent } from "react";
import { DataCard } from "@/components/DataCard";
import { Screen } from "@/components/Screen";
import { laneLabel, SOURCE_LABEL } from "@/lib/labels";
import { metaLine } from "@/lib/meta";
import { gpuStateLabel, modelsSentence } from "@/lib/sentence";
import type { Gpu, ModelLane } from "@/lib/types";
import { countdown, useNow } from "@/lib/useNow";
import { sendOps, useOps, type OpsError } from "@/lib/useOps";

const GPU_BADGE: Record<string, Status> = { cold: "neutral", launching: "waiting", loading: "waiting", ready: "ok", draining: "waiting" };

export function ModelsScreen() {
  const models = useOps<ModelLane[]>("models");
  const gpu = useOps<Gpu>("gpu");
  const lanes = models.status === "ready" ? models.data.data : [];
  const g = gpu.status === "ready" ? gpu.data.data : null;
  const [editing, setEditing] = useState<ModelLane | null>(null);

  return (
    <Screen
      title="Modeller"
      meta={metaLine(models.status === "ready" ? models.data.updated_at : null, "Model kaydı", models.status === "ready" ? `${lanes.length} hat` : null)}
      source={models.status === "ready" ? models.data : null}
      focal={
        models.status === "error"
          ? { state: "error", error: <InlineError reason={models.error.message} onRetry={models.reload} /> }
          : models.status === "ready"
            ? {
                state: "ready",
                label: "Model hatları",
                icon: "spark",
                sentence: modelsSentence(lanes, g),
                kpis: [
                  { label: "Açık hat", value: `${lanes.filter((l) => l.enabled).length}/${lanes.length}`, context: "model kaydı" },
                  { label: "GPU bugün", value: g?.today_hours == null ? "—" : `${fmtNumber(g.today_hours, { digits: 1 })} sa`, context: "çalışma süresi" },
                  { label: "Tahmini maliyet", value: g?.today_cost_usd == null ? "—" : `$${fmtNumber(g.today_cost_usd, { digits: 2 })}`, context: "bugün" },
                ],
                chart: (
                  <CompareTable
                    caption="Hatlara göre p95 gecikme (son 1 saat)"
                    meaning="good-down"
                    columns={{ label: "Hat", value: "p95", delta: "Zaman aşımına göre" }}
                    deltaUnit="ms"
                    describeDelta={headroomText}
                    rows={lanes.flatMap((l) =>
                      l.p95_ms === null
                        ? []
                        : [
                            {
                              id: l.lane,
                              label: laneLabel(l.lane),
                              value: l.p95_ms,
                              display: `${fmtNumber(l.p95_ms)} ms`,
                              delta: l.timeout_ms === null ? undefined : l.p95_ms - l.timeout_ms,
                            },
                          ],
                    )}
                  />
                ),
              }
            : { state: "loading" }
      }
      side={
        <>
          <GpuCard state={gpu} />
          <KpiCard className="glass" label="Azaltılmış mod" value={g?.degraded_today == null ? "—" : fmtNumber(g.degraded_today)} context="bugün GPU olmadan yanıt" href="#gpu" />
        </>
      }
    >
      <DataCard title="Model kaydı" meta="Hat başına sağlayıcı, uç nokta, model, zaman aşımı; değişiklik dört göz ister" state={models} skeleton="row">
        {(rows) =>
          rows.length ? (
            <div className="ops-table-scroll" role="region" aria-label="Model kaydı tablosu" tabIndex={0}>
            <table className="ops-table ops-table--registry">
              <caption className="ops-visually-hidden">Hatlara göre model ayarları ve sağlık</caption>
              <thead>
                <tr>
                  <th scope="col">Hat</th>
                  <th scope="col">Sağlayıcı · model</th>
                  <th scope="col">Uç nokta</th>
                  <th scope="col" className="num">Zaman aşımı</th>
                  <th scope="col">Durum</th>
                  <th scope="col" className="num">Başarı</th>
                  <th scope="col" className="num">p95</th>
                  <th scope="col">
                    <span className="ops-visually-hidden">İşlem</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((l) => (
                  <tr key={l.lane}>
                    <th scope="row">{laneLabel(l.lane)}</th>
                    <td>
                      <code>{l.provider ?? "—"}</code> · <code>{l.model ?? "—"}</code>
                    </td>
                    <td>
                      <code>{l.endpoint ?? "—"}</code>
                    </td>
                    <td className="num">{l.timeout_ms === null ? "—" : `${fmtNumber(l.timeout_ms)} ms`}</td>
                    <td>
                      <StatusBadge status={l.enabled ? "ok" : "neutral"} label={l.enabled ? "Açık" : "Kapalı"} size="sm" />
                    </td>
                    <td className="num">{l.success_ratio === null ? "—" : fmtPercent(l.success_ratio, { digits: 1 })}</td>
                    <td className="num">{l.p95_ms === null ? "—" : `${fmtNumber(l.p95_ms)} ms`}</td>
                    <td>
                      <Button variant="ghost" onClick={() => setEditing(l)} aria-label={`${laneLabel(l.lane)} hattını düzenle`}>
                        Düzenle
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          ) : (
            <p>Model kaydında hat bulunmuyor.</p>
          )
        }
      </DataCard>
      <EditLane lane={editing} onClose={() => setEditing(null)} />
    </Screen>
  );
}

/** Screen-reader text for p95 − timeout: a margin to a limit, not a change over time. */
export function headroomText(delta: number): string {
  const n = fmtNumber(Math.abs(delta));
  if (delta === 0) return "zaman aşımına eşit";
  return delta < 0 ? `zaman aşımının ${n} ms altında` : `zaman aşımını ${n} ms aşıyor`;
}

function GpuCard({ state }: { state: ReturnType<typeof useOps<Gpu>> }) {
  const now = useNow(1000);
  const [busy, setBusy] = useState<"warm" | "terminate" | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const act = async (kind: "warm" | "terminate") => {
    setConfirming(false);
    setBusy(kind);
    setMessage(null);
    try {
      await sendOps("POST", `gpu/${kind}`);
      setMessage({ ok: true, text: kind === "warm" ? "GPU başlatma isteği gönderildi." : "GPU kapatma isteği gönderildi." });
      state.reload();
    } catch (e) {
      setMessage({ ok: false, text: (e as OpsError).message });
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card as="section" aria-labelledby="gpu-title" className="ops-card glass-thick" id="gpu">
      <CardHeader title="LLM GPU" id="gpu-title" meta="İsteğe bağlı, boşta kapanır" />
      {state.status === "loading" ? <Skeleton variant="kpi" label="GPU durumu yükleniyor" /> : null}
      {state.status === "error" ? <InlineError reason={state.error.message} onRetry={state.reload} /> : null}
      {state.status === "ready" ? (
        (() => {
          const g = state.data.data;
          const s = g.status;
          const st = s?.state ?? null;
          const idle = countdown(s?.idle_terminate_at, now);
          const up = s?.since && st && st !== "cold" ? fmtDuration(now.getTime() - new Date(s.since).getTime()) : "—";
          return (
            <>
              <p>
                <StatusBadge status={st ? (GPU_BADGE[st] ?? "neutral") : "neutral"} label={`GPU ${gpuStateLabel(st)}`} />
              </p>
              <dl className="ops-kv">
                <dt>Çalışma süresi</dt>
                <dd>{up}</dd>
                <dt>Boşta kapanmaya</dt>
                <dd className="ops-countdown" aria-live="off">
                  {st === "ready" ? idle.text : "—"}
                </dd>
                <dt>Bugün</dt>
                <dd>
                  {g.today_hours === null ? "—" : `${fmtNumber(g.today_hours, { digits: 1 })} sa`}
                  {g.today_cost_usd === null ? "" : ` · $${fmtNumber(g.today_cost_usd, { digits: 2 })}`}
                </dd>
                <dt>Örnek tipi</dt>
                <dd>
                  <code>{s?.instance_type ?? "—"}</code> {s?.region ? <code>{s.region}</code> : null}
                </dd>
                <dt>Son kullanım</dt>
                <dd>{s?.last_used_at ? fmtDateTime(s.last_used_at) : "—"}</dd>
              </dl>
              <div className="ops-actions">
                <Button variant="secondary" onClick={() => act("warm")} disabled={busy !== null || st !== "cold"} loading={busy === "warm"}>
                  Başlat
                </Button>
                {confirming ? null : (
                  <Button
                    variant="danger"
                    onClick={() => {
                      setMessage(null);
                      setConfirming(true);
                    }}
                    disabled={busy !== null || st === null || st === "cold" || st === "draining"}
                    loading={busy === "terminate"}
                  >
                    Kapat
                  </Button>
                )}
              </div>
              {confirming ? (
                <div className="ops-confirm" role="group" aria-labelledby="gpu-confirm-title">
                  <p id="gpu-confirm-title" className="ops-confirm__title">
                    GPU kapatılsın mı?
                  </p>
                  <p className="ops-sub">Açık istekler bitince örnek kapanır; yeniden başlatmak birkaç dakika sürer ve bu sürede yanıtlar azaltılmış modda verilir.</p>
                  <div className="ops-actions">
                    <Button variant="danger" onClick={() => act("terminate")} disabled={busy !== null}>
                      Evet, kapat
                    </Button>
                    <Button variant="ghost" onClick={() => setConfirming(false)}>
                      Vazgeç
                    </Button>
                  </div>
                </div>
              ) : null}
              {message ? (
                <p role="status" className={message.ok ? "ops-ok" : "ops-bad"}>
                  {message.text}
                </p>
              ) : null}
              <SourceFooter source={SOURCE_LABEL[state.data.source] ?? state.data.source} updatedAt={state.data.updated_at} />
            </>
          );
        })()
      ) : null}
    </Card>
  );
}

function EditLane({ lane, onClose }: { lane: ModelLane | null; onClose: () => void }) {
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [sending, setSending] = useState(false);

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!lane) return;
    const f = new FormData(e.currentTarget);
    setSending(true);
    setMessage(null);
    try {
      await sendOps("PUT", `models/${lane.lane}`, {
        provider: String(f.get("provider") ?? ""),
        endpoint: String(f.get("endpoint") ?? ""),
        model: String(f.get("model") ?? ""),
        timeout_ms: Number(f.get("timeout_ms")),
        enabled: f.get("enabled") === "on",
      });
      setMessage({ ok: true, text: "Değişiklik onaya gönderildi. Başka bir platform operatörü 15 dakika içinde onaylamalı." });
    } catch (err) {
      setMessage({ ok: false, text: (err as OpsError).message });
    } finally {
      setSending(false);
    }
  };

  return (
    <Drawer
      open={lane !== null}
      onClose={() => {
        setMessage(null);
        onClose();
      }}
      title={lane ? `${laneLabel(lane.lane)} hattı` : ""}
      description="Değişiklik hemen uygulanmaz; dört göz onayı ister."
    >
      {lane ? (
        <form className="ops-form" onSubmit={submit} key={lane.lane}>
          <label>
            Sağlayıcı
            <input name="provider" defaultValue={lane.provider ?? ""} required pattern="[a-z0-9_\-]+" autoComplete="off" />
          </label>
          <label>
            Uç nokta
            <input name="endpoint" type="url" defaultValue={lane.endpoint ?? ""} required autoComplete="off" />
          </label>
          <label>
            Model
            <input name="model" defaultValue={lane.model ?? ""} required autoComplete="off" />
          </label>
          <label>
            Zaman aşımı (ms)
            <input name="timeout_ms" type="number" min={50} max={120000} defaultValue={lane.timeout_ms ?? ""} required />
          </label>
          <label className="ops-check">
            <input name="enabled" type="checkbox" defaultChecked={lane.enabled ?? false} /> Hat açık
          </label>
          <div className="ops-actions">
            <Button type="submit" variant="primary" loading={sending}>
              Onaya gönder
            </Button>
          </div>
          {message ? (
            <p role="status" className={message.ok ? "ops-ok" : "ops-bad"}>
              {message.text}
            </p>
          ) : null}
        </form>
      ) : null}
    </Drawer>
  );
}
