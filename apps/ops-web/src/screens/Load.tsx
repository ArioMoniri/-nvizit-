"use client";
import { CompareTable, KpiCard } from "@onvizit/ui";
import { Funnel as FunnelChart } from "@onvizit/ui/charts/Funnel";
import { Sparkline } from "@onvizit/ui/charts/Sparkline";
import { fmtDuration, fmtNumber, fmtPercent } from "@onvizit/ui/format";
import { DataCard, OpsErrorBox } from "@/components/DataCard";
import { TrendPanels } from "@/components/TrendPanels";
import { Screen } from "@/components/Screen";
import { SentenceText } from "@/components/Sentence";
import { useRange } from "@/components/useRange";
import { departmentLabel, dimensionLabel, modeLabel, stepLabel } from "@/lib/labels";
import { metaLine } from "@/lib/meta";
import { fatigueSentence, loadSentence } from "@/lib/sentence";
import type { Fatigue, Funnel, Load } from "@/lib/types";
import { useOps } from "@/lib/useOps";

/** Count-weighted mean of per-group medians: a summary figure, labelled as such. */
function overallMedian(rows: Load["completion"]): number | null {
  const ok = rows.filter((r) => r.median_s !== null && r.count > 0);
  const n = ok.reduce((a, r) => a + r.count, 0);
  return n ? ok.reduce((a, r) => a + (r.median_s ?? 0) * r.count, 0) / n : null;
}

const dur = (s: number | null) => (s === null ? "—" : fmtDuration(s * 1000));

export function LoadScreen() {
  const [range, setRange] = useRange();
  const load = useOps<Load>("load", { range });
  const usualLoad = useOps<Load>("load", { range: "6m" });
  const funnel = useOps<Funnel>("funnel", { range });
  const usualFunnel = useOps<Funnel>("funnel", { range: "6m" });
  const fatigue = useOps<Fatigue>("fatigue", { range });
  const d = load.status === "ready" ? load.data.data : null;
  const usual = usualLoad.status === "ready" ? overallMedian(usualLoad.data.data.completion) : null;
  const f = funnel.status === "ready" ? funnel.data.data : null;
  const fu = usualFunnel.status === "ready" ? usualFunnel.data.data : null;
  const fat = fatigue.status === "ready" ? fatigue.data.data : null;
  const total = d ? d.completion.reduce((a, r) => a + r.count, 0) : null;

  return (
    <Screen
      title="Hasta yükü ve tamamlama"
      meta={metaLine(load.status === "ready" ? load.data.updated_at : null, "Tüm bölümler", total ? `${fmtNumber(total)} önvizit` : null)}
      range={{ value: range, onChange: setRange }}
      source={load.status === "ready" ? load.data : null}
      focal={
        load.status === "error"
          ? { state: "error", error: <OpsErrorBox error={load.error} onRetry={load.reload} /> }
          : d
            ? {
                state: "ready",
                label: "Tamamlama",
                icon: "hospital",
                sentence: loadSentence(d),
                kpis: [
                  { label: "Şimdi", value: dur(overallMedian(d.completion)), context: "ortanca süre (ağırlıklı)" },
                  { label: "Olağan", value: dur(usual), context: "son 6 ay" },
                  { label: "Hedef", value: "—", context: "süre hedefi tanımlı değil" },
                ],
                chart: (
                  <table className="ops-table">
                    <caption>Bölüm ve yönteme göre tamamlama süresi</caption>
                    <thead>
                      <tr>
                        <th scope="col">Bölüm</th>
                        <th scope="col">Yöntem</th>
                        <th scope="col" className="num">Önvizit</th>
                        <th scope="col" className="num">Ortanca</th>
                        <th scope="col" className="num">p90</th>
                      </tr>
                    </thead>
                    <tbody>
                      {d.completion.length ? (
                        d.completion.map((r) => (
                          <tr key={`${r.department}-${r.mode}`}>
                            <th scope="row">{departmentLabel(r.department)}</th>
                            <td>{modeLabel(r.mode)}</td>
                            <td className="num">{fmtNumber(r.count)}</td>
                            <td className="num">{dur(r.median_s)}</td>
                            <td className="num">{dur(r.p90_s)}</td>
                          </tr>
                        ))
                      ) : (
                        <tr>
                          <td colSpan={5}>Bu aralıkta tamamlanan önvizit yok.</td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                ),
              }
            : { state: "loading" }
      }
      kpis={
        <>
          <KpiCard className="glass"
            label="Tamamlama oranı"
            value={f && f.steps.length ? fmtPercent((f.steps.at(-1)?.count ?? 0) / (f.steps[0]?.count || 1)) : "—"}
            context="bağlantıdan onaya"
            href="#huni"
          />
          <KpiCard className="glass"
            label="“Yoruldum, bitir”"
            value={fat?.finish_early ? fmtPercent(fat.finish_early.rate, { digits: 1 }) : "—"}
            context={fat?.finish_early ? `${fmtNumber(fat.finish_early.count)} / ${fmtNumber(fat.finish_early.sessions)} oturum` : "ölçüm yok"}
            trend={fat?.per_turn.map((t) => t.fatigue_mean)}
            trendLabel="Tur başına yorgunluk eğilimi"
            trendRole="orange"
            href="#yorgunluk"
          />
        </>
      }
    >
      <TrendPanels panels={["sessions"]} />
      <DataCard id="huni" title="Tamamlama hunisi" meta="Bağlantı → onam → anlatım → temel → ek → gözden geçirme → onay" state={funnel}>
        {(x) => (
          <FunnelChart
            ariaLabel="Önvizit tamamlama hunisi"
            steps={x.steps.map((s) => ({ label: stepLabel(s.step), value: s.count }))}
            empty={{ title: "Huni verisi yok", description: "Hastalar önvizit bağlantısını açtıkça adımlar burada sayılır." }}
          />
        )}
      </DataCard>
      <DataCard title="Bölümlere göre tamamlama" meta="Son 6 aya göre değişim, puan" state={funnel} skeleton="row">
        {(x) => {
          const usualRate = new Map((fu?.by_department ?? []).map((r) => [r.department, r.completion_rate]));
          return (
            <CompareTable
              caption="Bölümlere göre tamamlama oranı"
              hideCaption
              meaning="good-up"
              columns={{ label: "Bölüm", value: "Tamamlama", delta: "6 aya göre" }}
              max={1}
              rows={x.by_department.flatMap((r) => {
                if (r.completion_rate === null) return [];
                const u = usualRate.get(r.department);
                return [
                  {
                    id: r.department,
                    label: departmentLabel(r.department),
                    value: r.completion_rate,
                    display: fmtPercent(r.completion_rate),
                    delta: u === null || u === undefined ? undefined : Math.round((r.completion_rate - u) * 100),
                  },
                ];
              })}
            />
          );
        }}
      </DataCard>
      <DataCard id="yorgunluk" title="Yorgunluk" meta="Tur başına yorgunluk, erken bitirme ve dakika başına değer" state={fatigue}>
        {(x) => (
          <>
            <p className="ops-lead">
              <SentenceText sentence={fatigueSentence(x)} />
            </p>
            {x.per_turn.length > 1 ? (
              <figure>
                <Sparkline data={x.per_turn.map((t) => t.fatigue_mean)} ariaLabel="Tur başına ortalama yorgunluk" width={520} height={64} role="orange" />
                <figcaption className="ops-sub">Tur başına ortalama yorgunluk (1. turdan {x.per_turn.length}. tura)</figcaption>
              </figure>
            ) : null}
            <table className="ops-table">
              <caption>“Yoruldum, bitir” nerede oluyor</caption>
              <thead>
                <tr>
                  <th scope="col">Boyut</th>
                  <th scope="col">Değer</th>
                  <th scope="col" className="num">Sayı</th>
                  <th scope="col" className="num">Oran</th>
                </tr>
              </thead>
              <tbody>
                {x.where.length ? (
                  x.where.map((w) => (
                    <tr key={`${w.dimension}-${w.key}`}>
                      <th scope="row">{dimensionLabel(w.dimension)}</th>
                      <td>
                        <code>{w.dimension === "department" ? departmentLabel(w.key) : w.key}</code>
                      </td>
                      <td className="num">{fmtNumber(w.count)}</td>
                      <td className="num">{fmtPercent(w.rate, { digits: 1 })}</td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={4}>Bu aralıkta erken bitirme yok.</td>
                  </tr>
                )}
              </tbody>
            </table>
            <table className="ops-table">
              <caption>Dakika başına değer (yanıtlanan bilgi / dk) · bölüm, yöntem, yaş grubu</caption>
              <thead>
                <tr>
                  <th scope="col">Boyut</th>
                  <th scope="col">Grup</th>
                  <th scope="col" className="num">Şimdi</th>
                  <th scope="col" className="num">Olağan</th>
                </tr>
              </thead>
              <tbody>
                {x.value_per_minute.length ? (
                  x.value_per_minute.map((v) => (
                    <tr key={`${v.dimension}-${v.key}`}>
                      <th scope="row">{dimensionLabel(v.dimension)}</th>
                      <td>{v.dimension === "department" ? departmentLabel(v.key) : v.dimension === "mode" ? modeLabel(v.key) : v.key}</td>
                      <td className="num">{fmtNumber(v.value, { digits: 1 })}</td>
                      <td className="num">{v.usual === null ? "—" : fmtNumber(v.usual, { digits: 1 })}</td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={4}>Dakika başına değer henüz hesaplanmadı.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </>
        )}
      </DataCard>
    </Screen>
  );
}
