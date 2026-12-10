"use client";
import { Button, Card, CardHeader, CompareTable, InlineError, KpiCard, SegmentedControl, Skeleton } from "@onvizit/ui";
import { fmtNumber, fmtPercent } from "@onvizit/ui/format";
import { useRef, useState, type FormEvent } from "react";
import { DataCard } from "@/components/DataCard";
import { Screen } from "@/components/Screen";
import { useRange } from "@/components/useRange";
import { laneLabel } from "@/lib/labels";
import { metaLine } from "@/lib/meta";
import { medlogSentence } from "@/lib/sentence";
import type { Medlog } from "@/lib/types";
import { useOps } from "@/lib/useOps";

const LANES = ["all", "ranker", "planner", "extraction", "stt", "triage"] as const;
type LaneFilter = (typeof LANES)[number];
const RUN_ID = /^[A-Za-z0-9-]{8,64}$/;
const DECISION_TR: Record<string, string> = { confirm: "Onay", reject: "Ret", edit: "Düzeltme", accept: "Kabul" };

const rate = (v: number | null | undefined) => (v === null || v === undefined ? "—" : fmtPercent(v, { digits: 1 }));

function flatten(obj: unknown, prefix = ""): Array<[string, string]> {
  if (obj === null || typeof obj !== "object") return [[prefix, String(obj)]];
  return Object.entries(obj as Record<string, unknown>).flatMap(([k, v]) => flatten(v, prefix ? `${prefix}.${k}` : k));
}

export function MedlogScreen() {
  const [range, setRange] = useRange();
  const [lane, setLane] = useState<LaneFilter>("all");
  const [runId, setRunId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [invalid, setInvalid] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const medlog = useOps<Medlog>("medlog", { range, lane: lane === "all" ? undefined : lane });
  const record = useOps<Medlog>(runId ? "medlog" : null, { range, run_id: runId ?? undefined });
  const d = medlog.status === "ready" ? medlog.data.data : null;
  const calls = d?.lanes.reduce((a, l) => a + l.calls, 0) ?? null;

  const search = (e: FormEvent) => {
    e.preventDefault();
    const v = draft.trim();
    if (!RUN_ID.test(v)) {
      setInvalid(true);
      return;
    }
    setInvalid(false);
    setRunId(v);
  };

  return (
    <Screen
      title="Yapay zekâ kayıtları"
      meta={metaLine(medlog.status === "ready" ? medlog.data.updated_at : null, lane === "all" ? "Tüm hatlar" : laneLabel(lane), calls ? `${fmtNumber(calls)} çağrı` : null)}
      range={{ value: range, onChange: setRange }}
      primary={
        <Button variant="primary" className="ops-primary" onClick={() => input.current?.focus()}>
          Kayıt ara
        </Button>
      }
      source={medlog.status === "ready" ? medlog.data : null}
      focal={
        medlog.status === "error"
          ? { state: "error", error: <InlineError reason={medlog.error.message} onRetry={medlog.reload} /> }
          : d
            ? {
                state: "ready",
                label: "Yapay zekâ çağrıları",
                icon: "spark",
                sentence: medlogSentence(d),
                kpis: [
                  { label: "Şimdi", value: calls === null ? "—" : fmtNumber(calls), context: "model çağrısı" },
                  { label: "Hasta onayı", value: rate(d.patient_confirmations.rates.confirm), context: "çıkarılan bilgiler" },
                  { label: "Klinisyen düzeltmesi", value: rate(d.clinician_reviews.rates.edit), context: "özet maddeleri" },
                ],
                chart: (
                  <CompareTable
                    caption="Hatlara göre şemaya uygunluk"
                    meaning="good-up"
                    max={1}
                    columns={{ label: "Hat", value: "Şemaya uygun", delta: "Değişim" }}
                    rows={d.lanes.flatMap((l) =>
                      l.schema_valid_rate === null
                        ? []
                        : [{ id: l.lane, label: laneLabel(l.lane), value: l.schema_valid_rate, display: rate(l.schema_valid_rate) }],
                    )}
                  />
                ),
              }
            : { state: "loading" }
      }
      side={
        <>
          <KpiCard
            label="Hasta ret oranı"
            value={rate(d?.patient_confirmations.rates.reject)}
            context={d?.patient_confirmations.total ? `${fmtNumber(d.patient_confirmations.total)} karar` : "karar yok"}
            href="#kararlar"
          />
          <KpiCard
            label="Klinisyen ret oranı"
            value={rate(d?.clinician_reviews.rates.reject)}
            context={d?.clinician_reviews.total ? `${fmtNumber(d.clinician_reviews.total)} inceleme` : "inceleme yok"}
            href="#kararlar"
          />
        </>
      }
    >
      <SegmentedControl<LaneFilter>
        label="Hat"
        value={lane}
        onChange={setLane}
        options={LANES.map((l) => ({ value: l, label: l === "all" ? "Tümü" : laneLabel(l) }))}
      />
      <DataCard title="Hatlara göre çağrılar" meta="Çağrı sayısı, şemaya uygunluk, sonuç dağılımı" state={medlog} skeleton="row">
        {(m) =>
          m.lanes.length ? (
            <table className="ops-table">
              <caption className="ops-visually-hidden">Hatlara göre MEDLOG kayıtları</caption>
              <thead>
                <tr>
                  <th scope="col">Hat</th>
                  <th scope="col" className="num">Çağrı</th>
                  <th scope="col" className="num">Şemaya uygun</th>
                  <th scope="col">Sonuçlar</th>
                </tr>
              </thead>
              <tbody>
                {m.lanes.map((l) => (
                  <tr key={l.lane}>
                    <th scope="row">{laneLabel(l.lane)}</th>
                    <td className="num">{fmtNumber(l.calls)}</td>
                    <td className="num">{rate(l.schema_valid_rate)}</td>
                    <td>{l.outcomes.length ? l.outcomes.map((o) => `${o.outcome} ${fmtNumber(o.count)}`).join(" · ") : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p>Bu aralıkta ve hatta MEDLOG kaydı yok.</p>
          )
        }
      </DataCard>
      <Card as="section" aria-labelledby="kayit-title" className="ops-card">
        <CardHeader title="Kayıt gezgini" id="kayit-title" />
        <p className="ops-sub">run_id ile tek bir MEDLOG kaydını açın. Yalnızca kimlikler ve kodlar gösterilir; hasta içeriği gösterilmez.</p>
        <form className="ops-form ops-actions" onSubmit={search} role="search">
          <label>
            run_id
            <input
              ref={input}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              aria-invalid={invalid}
              aria-describedby={invalid ? "runid-hata" : undefined}
              autoComplete="off"
              spellCheck={false}
              inputMode="text"
            />
          </label>
          <Button type="submit" variant="secondary">
            Aç
          </Button>
        </form>
        {invalid ? (
          <p id="runid-hata" role="alert">
            run_id 8–64 karakterlik bir kimlik olmalı.
          </p>
        ) : null}
        {runId ? (
          record.status === "loading" ? (
            <Skeleton variant="row" label="Kayıt yükleniyor" />
          ) : record.status === "error" ? (
            <InlineError reason={record.error.message} onRetry={record.reload} />
          ) : record.data.data.record && Object.keys(record.data.data.record).length ? (
            <dl className="ops-kv" aria-label={`MEDLOG kaydı ${runId}`}>
              {flatten(record.data.data.record).map(([k, v]) => (
                <div key={k} style={{ display: "contents" }}>
                  <dt>{k}</dt>
                  <dd>
                    <code>{v}</code>
                  </dd>
                </div>
              ))}
            </dl>
          ) : (
            <p>Bu run_id için kayıt bulunamadı.</p>
          )
        ) : null}
      </Card>
      <DataCard id="kararlar" title="Hasta ve klinisyen kararları" meta="Onay · ret · düzeltme oranları" state={medlog} skeleton="row">
        {(m) => (
          <div className="ops-row">
            <CompareTable
              caption="Hasta kararları (çıkarılan bilgiler)"
              meaning="neutral"
              max={1}
              columns={{ label: "Karar", value: "Oran", delta: "Değişim" }}
              rows={Object.entries(m.patient_confirmations.rates).flatMap(([k, v]) =>
                v === null ? [] : [{ id: k, label: DECISION_TR[k] ?? k, value: v, display: rate(v) }],
              )}
            />
            <CompareTable
              caption="Klinisyen kararları (özet)"
              meaning="neutral"
              max={1}
              columns={{ label: "Karar", value: "Oran", delta: "Değişim" }}
              rows={Object.entries(m.clinician_reviews.rates).flatMap(([k, v]) =>
                v === null ? [] : [{ id: k, label: DECISION_TR[k] ?? k, value: v, display: rate(v) }],
              )}
            />
          </div>
        )}
      </DataCard>
    </Screen>
  );
}
