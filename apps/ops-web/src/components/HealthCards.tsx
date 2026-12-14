"use client";
import { StatusBadge } from "@onvizit/ui";
import { DataCard } from "@/components/DataCard";
import { HEALTH_BADGE, sinceText } from "@/lib/health";
import { severityLabel } from "@/lib/status";
import type { Alerts, ComponentState, Health } from "@/lib/types";
import { useOps } from "@/lib/useOps";

const ORDER: Record<ComponentState, number> = { error: 0, warning: 1, unknown: 2, ok: 3 };
const COUNT_WORD: Record<ComponentState, string> = { ok: "çalışıyor", warning: "uyarı", error: "hata", unknown: "bilinmiyor" };

/** One row per platform component: state, a one-line plain reason, since when, and what to do. */
export function HealthCard() {
  const health = useOps<Health>("health");
  return (
    <DataCard id="sistem-durumu" title="Sistem durumu" icon="platform" meta="Yoklamalar, ölçüm hedefleri ve alarmlar · son 24 saat" state={health} skeleton="row">
      {(h) => {
        const rows = [...h.components].sort((a, b) => ORDER[a.state] - ORDER[b.state]);
        return (
          <>
            <p className="ops-statuscount">
              {(["ok", "warning", "error", "unknown"] as const).map((k, i) =>
                h.counts[k] > 0 || k !== "unknown" ? (
                  <span key={k} data-state={k === "error" ? "alarm" : k}>
                    {i ? " · " : ""}
                    {h.counts[k]} {COUNT_WORD[k]}
                  </span>
                ) : null,
              )}
            </p>
            {rows.length ? (
              <ul className="ops-health" aria-label="Bileşenler: durum, neden, başlangıç ve yapılacak">
                {rows.map((c) => {
                  const b = HEALTH_BADGE[c.state];
                  return (
                    <li key={c.id} className="ops-health__row" data-state={c.state}>
                      <span className="ops-health__name">{c.name_tr}</span>
                      <span className="ops-health__badge">
                        <StatusBadge status={b.status} label={b.label} size="sm" />
                      </span>
                      <span className="ops-health__reason">{c.reason_tr}</span>
                      <span className="ops-health__since">{sinceText(c.since, c.since_exact)}</span>
                      {c.state !== "ok" ? <span className="ops-health__action">Ne yapmalı: {c.action_tr}</span> : null}
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p>İzlenen bileşen tanımı bulunamadı.</p>
            )}
          </>
        );
      }}
    </DataCard>
  );
}

/** Prometheus alerts that are firing or about to fire, by rule name with a human explanation. */
export function AlertsCard() {
  const alerts = useOps<Alerts>("alerts");
  return (
    <DataCard id="etkin-alarmlar" title="Etkin alarmlar" icon="bell" meta="Prometheus kuralları · şu an" state={alerts} skeleton="row">
      {(a) =>
        a.alerts.length ? (
          <ul className="ops-health" aria-label="Etkin alarmlar: ad, açıklama ve yapılacak">
            {a.alerts.map((al) => (
              <li key={`${al.name}-${al.labels.instance ?? al.component ?? ""}-${al.state}`} className="ops-health__row" data-state={al.state === "firing" ? "error" : "warning"}>
                <span className="ops-health__name ops-health__name--code">{al.name}</span>
                <span className="ops-health__badge">
                  <StatusBadge status={al.state === "firing" ? "alarm" : "waiting"} label={al.state === "firing" ? "Tetiklendi" : "Bekliyor"} size="sm" />
                </span>
                <span className="ops-health__reason">{al.text_tr}</span>
                <span className="ops-health__since">
                  {[severityLabel(al.severity), al.since ? sinceText(al.since, true) : null].filter(Boolean).join(" · ")}
                </span>
                {al.action_tr ? <span className="ops-health__action">Ne yapmalı: {al.action_tr}</span> : null}
              </li>
            ))}
          </ul>
        ) : (
          <p>Şu anda tetiklenmiş alarm yok.</p>
        )
      }
    </DataCard>
  );
}
