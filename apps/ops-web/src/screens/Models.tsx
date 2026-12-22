"use client";
import { Card, CardHeader, CompareTable, Drawer, KpiCard, Skeleton, SourceFooter, StatusBadge, type Status } from "@onvizit/ui";
import { Button } from "@/components/ui";
import { fmtDateTime, fmtDuration, fmtNumber } from "@onvizit/ui/format";
import { useState, type FormEvent } from "react";
import { DataCard, OpsErrorBox } from "@/components/DataCard";
import { ResetStats } from "@/components/ResetStats";
import { DAYS, estimatePlan, scheduleText, validWindows } from "@/lib/gpuPlan";
import { Screen } from "@/components/Screen";
import { laneLabel, SOURCE_LABEL } from "@/lib/labels";
import { metaLine } from "@/lib/meta";
import { gpuStateLabel, modelsSentence } from "@/lib/sentence";
import type { Gpu, GpuWindow, LaneUsage, ModelLane, ModelLines } from "@/lib/types";
import { countdown, useNow } from "@/lib/useNow";
import { sendOps, useOps, type OpsError } from "@/lib/useOps";

const GPU_BADGE: Record<string, Status> = { cold: "neutral", launching: "waiting", loading: "waiting", ready: "ok", draining: "waiting" };

export function ModelsScreen() {
  const models = useOps<ModelLines>("models");
  const gpu = useOps<Gpu>("gpu");
  const lanes = models.status === "ready" ? models.data.data.lines : [];
  const g = gpu.status === "ready" ? gpu.data.data : null;
  const [editing, setEditing] = useState<ModelLane | null>(null);

  return (
    <Screen
      title="Modeller"
      meta={metaLine(models.status === "ready" ? models.data.updated_at : null, "Model kaydı", models.status === "ready" ? `${lanes.length} hat` : null)}
      source={models.status === "ready" ? models.data : null}
      focal={
        models.status === "error"
          ? { state: "error", error: <OpsErrorBox error={models.error} onRetry={models.reload} /> }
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
                    rows={lanes.flatMap((l) => {
                      const p95 = l.usage["1h"].p95_ms;
                      return p95 === null
                        ? []
                        : [
                            {
                              id: l.lane,
                              label: laneLabel(l.lane),
                              value: p95,
                              display: `${fmtNumber(p95)} ms`,
                              delta: l.timeout_ms === null ? undefined : p95 - l.timeout_ms,
                            },
                          ];
                    })}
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
      <DataCard
        title="Model kaydı"
        meta="Sunucu yapılandırmasından kaydedilen hatlar; çağrı / hata ve p95 Postgres kayıtlarından; değişiklik dört göz ister"
        state={models}
        skeleton="row"
      >
        {(d) => (
          <>
            {d.lines.length ? (
              <div className="ops-table-scroll" role="region" aria-label="Model kaydı tablosu" tabIndex={0}>
                <table className="ops-table ops-table--registry">
                  <caption className="ops-visually-hidden">Hatlara göre model ayarları ve kullanım</caption>
                  <thead>
                    <tr>
                      <th scope="col">Hat</th>
                      <th scope="col">Sağlayıcı · model</th>
                      <th scope="col">Uç nokta</th>
                      <th scope="col" className="num">Zaman aşımı</th>
                      <th scope="col">Durum</th>
                      <th scope="col" className="num">1 sa çağrı / hata</th>
                      <th scope="col" className="num">24 sa çağrı / hata</th>
                      <th scope="col" className="num">7 gün çağrı / hata</th>
                      <th scope="col" className="num">p95 (1 sa · 24 sa · 7 gün)</th>
                      <th scope="col">Son kullanım</th>
                      <th scope="col">
                        <span className="ops-visually-hidden">İşlem</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.lines.map((l) => (
                      <tr key={l.lane}>
                        <th scope="row">
                          {laneLabel(l.lane)}
                          <div className="ops-sub">{l.source === "override" ? "panelden değiştirildi" : "sunucu yapılandırması"}</div>
                        </th>
                        <td>
                          <code>{l.provider ?? "—"}</code> · <code>{l.model ?? "—"}</code>
                        </td>
                        <td>
                          <code>{l.endpoint_host ?? "—"}</code>
                        </td>
                        <td className="num">{l.timeout_ms === null ? "—" : `${fmtNumber(l.timeout_ms)} ms`}</td>
                        <td>
                          <StatusBadge status={LINE_STATUS[l.status ?? ""]?.status ?? "neutral"} label={LINE_STATUS[l.status ?? ""]?.label ?? "Bilinmiyor"} size="sm" />
                        </td>
                        <td className="num">{callsText(l.usage["1h"])}</td>
                        <td className="num">{callsText(l.usage["24h"])}</td>
                        <td className="num">{callsText(l.usage["7d"])}</td>
                        <td className="num">{(["1h", "24h", "7d"] as const).map((w) => p95Text(l.usage[w])).join(" · ")}</td>
                        <td>{l.last_used_at ? fmtDateTime(l.last_used_at) : "kullanılmadı"}</td>
                        <td>
                          <Button variant="tertiary" onClick={() => setEditing(l)} aria-label={`${laneLabel(l.lane)} hattını düzenle`}>
                            Düzenle
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p>Model kaydında hat yok. Inference servisi açılışta yapılandırılmış hatlarını kaydeder; henüz kayıt gelmedi.</p>
            )}
            <ResetStats group="models" reset={d.reset} />
          </>
        )}
      </DataCard>
      <GpuScheduleCard state={gpu} />
      <EditLane lane={editing} onClose={() => setEditing(null)} />
    </Screen>
  );
}

type GpuEstimate = { usd_per_hour: number | null; today_cost_usd: number | null; daily_cost_cap_usd: number | null };

/** Money in tr-TR with exactly two decimals ("$15,00"). */
const usd = (n: number) => `$${new Intl.NumberFormat("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n)}`;

/** The cost figures services/api wrote to the audit record with the command. */
function estimateText(e: GpuEstimate | undefined): string {
  if (!e) return "";
  const parts = [
    e.usd_per_hour == null ? "saatlik fiyat henüz ölçülmedi" : `tahmini ${usd(e.usd_per_hour)}/sa`,
    e.today_cost_usd == null ? null : `bugün ${usd(e.today_cost_usd)}`,
    e.daily_cost_cap_usd == null ? "günlük sınır yok" : `günlük sınır ${usd(e.daily_cost_cap_usd)}`,
  ].filter(Boolean);
  return ` ${parts.join(" · ")}.`;
}

const LINE_STATUS: Record<string, { status: Status; label: string }> = {
  ok: { status: "ok", label: "Çalışıyor" },
  errors: { status: "waiting", label: "Hata var" },
  idle: { status: "neutral", label: "Boşta" },
  disabled: { status: "neutral", label: "Kapalı" },
};

const callsText = (u: LaneUsage) => (u.calls === null ? "—" : `${fmtNumber(u.calls)} / ${fmtNumber(u.errors ?? 0)}`);
const p95Text = (u: LaneUsage) => (u.p95_ms === null ? "—" : `${fmtNumber(u.p95_ms)} ms`);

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
      const res = await sendOps<{ data?: { estimate?: GpuEstimate } }>("POST", `gpu/${kind}`);
      const what = kind === "warm" ? "GPU başlatma" : "GPU kapatma";
      setMessage({ ok: true, text: `${what} isteği gönderildi; GPU denetleyicisi birkaç saniye içinde uygular.${estimateText(res?.data?.estimate)} Denetim kaydına yazıldı.` });
      state.reload();
    } catch (e) {
      setMessage({ ok: false, text: (e as OpsError).message });
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card as="section" aria-labelledby="gpu-title" className="ops-card glass-thick" id="gpu">
      <CardHeader title="LLM GPU" id="gpu-title" meta="İsteğe bağlı, boşta kapanır; başlatma ve kapatma denetim kaydına yazılır" />
      {state.status === "loading" ? <Skeleton variant="kpi" label="GPU durumu yükleniyor" /> : null}
      {state.status === "error" ? <OpsErrorBox error={state.error} onRetry={state.reload} /> : null}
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
                <dt>Son 7 gün</dt>
                <dd>
                  {g.week_hours == null ? "—" : `${fmtNumber(g.week_hours, { digits: 1 })} sa`}
                  {g.week_cost_usd == null ? "" : ` · $${fmtNumber(g.week_cost_usd, { digits: 2 })}`}
                </dd>
                <dt>Sıfırlamadan beri</dt>
                <dd>
                  {g.total_hours == null ? "—" : `${fmtNumber(g.total_hours, { digits: 1 })} sa`}
                  {g.total_cost_usd == null ? "" : ` · $${fmtNumber(g.total_cost_usd, { digits: 2 })}`}
                </dd>
                <dt>Örnek tipi</dt>
                <dd>
                  <code>{s?.instance_type ?? "—"}</code> {s?.region ? <code>{s.region}</code> : null}
                </dd>
                <dt>Son kullanım</dt>
                <dd>{s?.last_used_at ? fmtDateTime(s.last_used_at) : "—"}</dd>
              </dl>
              <div className="ops-actions">
                <Button variant="secondary" onClick={() => act("warm")} disabled={busy !== null || st !== "cold" || s?.cost_cap_reached === true} loading={busy === "warm"}>
                  Şimdi başlat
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
                    Şimdi kapat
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
                    <Button variant="tertiary" onClick={() => setConfirming(false)}>
                      Vazgeç
                    </Button>
                  </div>
                </div>
              ) : null}
              {s?.cost_cap_reached ? <p className="ops-bad">Günlük maliyet sınırına ulaşıldı; GPU bugün yeniden açılmaz.</p> : null}
              {message ? (
                <p role="status" className={message.ok ? "ops-ok" : "ops-bad"}>
                  {message.text}
                </p>
              ) : null}
              <ResetStats group="gpu" reset={g.reset ?? null} />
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
            <input name="endpoint" type="url" defaultValue="" placeholder={lane.endpoint_host ? `https://${lane.endpoint_host}/…` : undefined} required autoComplete="off" />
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

type Draft = { windows: GpuWindow[]; idle: string; cap: string };

const optionalNumber = (v: string) => (v.trim() === "" ? null : Number(v));

/** Weekly keep-warm schedule (Europe/Istanbul), idle shutdown and daily cost cap. Changes are four-eyes
 * actions; the server-side GPU controller enforces the approved policy. No schedule = on demand. */
function GpuScheduleCard({ state }: { state: ReturnType<typeof useOps<Gpu>> }) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const [sending, setSending] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const edit = (g: Gpu) => {
    const p = g.policy;
    setMessage(null);
    setDraft({
      windows: (p?.schedule ?? []).map((w) => ({ ...w, days: [...w.days] })),
      idle: p?.idle_minutes == null ? "" : String(p.idle_minutes),
      cap: p?.daily_cost_cap_usd == null ? "" : String(p.daily_cost_cap_usd),
    });
  };
  const setWindow = (i: number, w: Partial<GpuWindow>) =>
    setDraft((d) => (d ? { ...d, windows: d.windows.map((x, j) => (j === i ? { ...x, ...w } : x)) } : d));
  const toggleDay = (i: number, day: string, on: boolean) =>
    setDraft((d) => {
      if (!d) return d;
      const cur = d.windows[i]!;
      const days = DAYS.map((x) => x.id).filter((id) => (id === day ? on : cur.days.includes(id)));
      return { ...d, windows: d.windows.map((x, j) => (j === i ? { ...x, days } : x)) };
    });

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!draft) return;
    if (!validWindows(draft.windows)) {
      setMessage({ ok: false, text: "Her pencerede en az bir gün seçilmeli ve bitiş saati başlangıçtan sonra olmalı." });
      return;
    }
    setSending(true);
    setMessage(null);
    try {
      await sendOps("PUT", "gpu/policy", {
        schedule: draft.windows,
        idle_minutes: optionalNumber(draft.idle),
        daily_cost_cap_usd: optionalNumber(draft.cap),
      });
      setMessage({ ok: true, text: "GPU takvimi onaya gönderildi. Başka bir platform operatörü 15 dakika içinde onaylamalı." });
      setDraft(null);
    } catch (err) {
      setMessage({ ok: false, text: (err as OpsError).message });
    } finally {
      setSending(false);
    }
  };

  return (
    <DataCard id="gpu-takvim" title="GPU takvimi" meta="Haftalık sıcak tutma pencereleri (İstanbul saati), boşta kapanma ve günlük maliyet sınırı" state={state} skeleton="row">
      {(g) => {
        const p = g.policy;
        const plan = draft ? estimatePlan(draft.windows, g.usd_per_hour, optionalNumber(draft.cap)) : null;
        return (
          <>
            <dl className="ops-kv">
              <dt>Takvim</dt>
              <dd>{scheduleText(p?.schedule ?? [])}</dd>
              <dt>Boşta kapanma</dt>
              <dd>{p?.idle_minutes == null ? "sunucu varsayılanı" : `${fmtNumber(p.idle_minutes)} dk`}</dd>
              <dt>Günlük maliyet sınırı</dt>
              <dd>{p?.daily_cost_cap_usd == null ? "yok" : `$${fmtNumber(p.daily_cost_cap_usd, { digits: 2 })}`}</dd>
              <dt>Saatlik fiyat</dt>
              <dd>{g.usd_per_hour == null ? "henüz ölçülmedi" : `$${fmtNumber(g.usd_per_hour, { digits: 2 })}/sa (son 30 gün)`}</dd>
              <dt>Son değişiklik</dt>
              <dd>{p?.updated_at ? `${fmtDateTime(p.updated_at)}${p.updated_by ? ` · ${p.updated_by}` : ""}` : "—"}</dd>
            </dl>
            {draft ? (
              <form className="ops-form" onSubmit={submit} noValidate>
                {draft.windows.map((w, i) => (
                  <fieldset key={i} className="ops-fieldset">
                    <legend>{i + 1}. pencere</legend>
                    <div className="ops-days">
                      {DAYS.map((d) => (
                        <label key={d.id} className="ops-check">
                          <input type="checkbox" aria-label={`${i + 1}. pencere ${d.short}`} checked={w.days.includes(d.id)} onChange={(e) => toggleDay(i, d.id, e.currentTarget.checked)} /> {d.short}
                        </label>
                      ))}
                    </div>
                    <label>
                      Başlangıç
                      <input type="time" aria-label={`${i + 1}. pencere başlangıç`} value={w.start} onChange={(e) => setWindow(i, { start: e.currentTarget.value })} required />
                    </label>
                    <label>
                      Bitiş
                      <input type="time" aria-label={`${i + 1}. pencere bitiş`} value={w.end} onChange={(e) => setWindow(i, { end: e.currentTarget.value })} required />
                    </label>
                    <Button variant="tertiary" onClick={() => setDraft({ ...draft, windows: draft.windows.filter((_, j) => j !== i) })}>
                      Pencereyi kaldır
                    </Button>
                  </fieldset>
                ))}
                {draft.windows.length < 14 ? (
                  <Button variant="secondary" onClick={() => setDraft({ ...draft, windows: [...draft.windows, { days: ["mon", "tue", "wed", "thu", "fri"], start: "08:00", end: "17:00" }] })}>
                    Pencere ekle
                  </Button>
                ) : null}
                <label>
                  Boşta kapanma (dk)
                  <input type="number" min={5} max={240} value={draft.idle} onChange={(e) => setDraft({ ...draft, idle: e.currentTarget.value })} placeholder="sunucu varsayılanı" />
                </label>
                <label>
                  Günlük maliyet sınırı ($)
                  <input type="number" min={0} max={1000} step="0.01" value={draft.cap} onChange={(e) => setDraft({ ...draft, cap: e.currentTarget.value })} placeholder="sınır yok" />
                </label>
                {plan ? (
                  <p className="ops-sub" aria-live="polite">
                    Tahmin: {fmtNumber(plan.hoursPerWeek, { digits: 1 })} sa/hafta
                    {plan.usdPerWeek === null
                      ? " · saatlik fiyat henüz ölçülmediği için maliyet hesaplanamıyor"
                      : ` · $${fmtNumber(plan.usdPerWeek, { digits: 2 })}/hafta · günlük en çok $${fmtNumber(plan.usdPerDayMax ?? 0, { digits: 2 })}`}
                    . Pencere dışındaki isteğe bağlı kullanım dahil değildir.
                  </p>
                ) : null}
                <div className="ops-actions">
                  <Button type="submit" variant="primary" loading={sending}>
                    Onaya gönder
                  </Button>
                  <Button variant="tertiary" onClick={() => setDraft(null)}>
                    Vazgeç
                  </Button>
                </div>
              </form>
            ) : (
              <div className="ops-actions">
                <Button variant="secondary" onClick={() => edit(g)}>
                  Takvimi düzenle
                </Button>
              </div>
            )}
            {message ? (
              <p role="status" className={message.ok ? "ops-ok" : "ops-bad"}>
                {message.text}
              </p>
            ) : null}
          </>
        );
      }}
    </DataCard>
  );
}
