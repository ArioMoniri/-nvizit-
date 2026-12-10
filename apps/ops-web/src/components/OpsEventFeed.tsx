"use client";
import { EventFeed, type FeedEvent, type Status } from "@onvizit/ui";
import { departmentLabel } from "@/lib/labels";
import type { OpsEvent } from "@/lib/types";
import { useOps } from "@/lib/useOps";
import { DataCard } from "./DataCard";

const LEVEL: Record<OpsEvent["level"], { status: Status; label: string }> = {
  info: { status: "info", label: "Bilgi" },
  warning: { status: "waiting", label: "Uyarı" },
  alarm: { status: "alarm", label: "Alarm" },
};

export function toFeed(events: OpsEvent[]): FeedEvent[] {
  return events.map((e, i) => ({
    id: `${e.at}-${e.event}-${i}`,
    at: e.at,
    title: e.text_tr ?? e.event,
    detail: [e.department ? departmentLabel(e.department) : null, e.ref.session_id ?? e.ref.run_id ?? e.ref.action_id ?? null]
      .filter(Boolean)
      .join(" · "),
    status: LEVEL[e.level].status,
    statusLabel: LEVEL[e.level].label,
  }));
}

/** "Olay akışı": live operational events from Loki (ids and codes only). */
export function OpsEventFeed({ topic }: { topic?: string }) {
  const state = useOps<OpsEvent[]>("events", { limit: "12", topic });
  return (
    <DataCard id="olay-akisi" title="Olay akışı" icon="bell" meta="Son 24 saat" state={state} skeleton="row">
      {(events) => (
        <EventFeed
          label="Olay akışı"
          showHeading={false}
          events={toFeed(events)}
          empty={{ title: "Son 24 saatte olay yok", description: "Servisler bir olay kaydettiğinde burada en yenisi üstte görünür." }}
        />
      )}
    </DataCard>
  );
}
