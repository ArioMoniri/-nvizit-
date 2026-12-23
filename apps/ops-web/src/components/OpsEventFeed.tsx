"use client";
import { EventFeed, type FeedEvent, type Status } from "@onvizit/ui";
import { departmentLabel } from "@/lib/labels";
import type { Envelope, OpsEvent } from "@/lib/types";
import { RefreshContext, useOps, type OpsState } from "@/lib/useOps";
import { adminApi, isAdminApiError } from "@/lib/adminApi";
import { useOptionalAdminSession } from "@/onprem/session";
import { useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { DataCard } from "./DataCard";
import { ShortId } from "./ShortId";

const LEVEL: Record<OpsEvent["level"], { status: Status; label: string }> = {
  info: { status: "info", label: "Bilgi" },
  warning: { status: "waiting", label: "Uyarı" },
  alarm: { status: "alarm", label: "Alarm" },
};

function feedDetail(dept: string | null, ref: string | null): ReactNode {
  if (!ref) return dept ?? undefined;
  return (
    <>
      {dept ? `${dept} · ` : null}
      <ShortId id={ref} />
    </>
  );
}

export function toFeed(events: OpsEvent[]): FeedEvent[] {
  return events.map((e, i) => ({
    id: `${e.at}-${e.event}-${i}`,
    at: e.at,
    title: e.text_tr ?? e.event,
    detail: feedDetail(e.department ? departmentLabel(e.department) : null, e.ref.session_id ?? e.ref.run_id ?? e.ref.action_id ?? null),
    status: LEVEL[e.level].status,
    statusLabel: LEVEL[e.level].label,
  }));
}

/** The pod's events (`GET /admin/v1/events`: the admin audit chain, ids and codes only), in the card's state. */
function useAdminEvents(on: boolean, topic: string | undefined): OpsState<OpsEvent[]> & { reload: () => void } {
  const refreshToken = useContext(RefreshContext).token;
  const [state, setState] = useState<OpsState<OpsEvent[]>>({ status: "loading" });
  const [nonce, setNonce] = useState(0);
  const reload = useCallback(() => setNonce((n) => n + 1), []);
  useEffect(() => {
    if (!on) return;
    const ctrl = new AbortController();
    const q = new URLSearchParams({ limit: "12", ...(topic ? { topic } : {}) });
    adminApi
      .get<Envelope<OpsEvent[]>>(`/events?${q.toString()}`, ctrl.signal)
      .then((data) => setState({ status: "ready", data }))
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError") return;
        const known = isAdminApiError(e);
        setState({
          status: "error",
          error: {
            code: known ? e.code : "network",
            message: known ? (e.serverMessage ?? "Veri alınamadı.") : "Bağlantı kurulamadı.",
            retryable: known ? e.retryable : true,
            source: "api",
          },
        });
      });
    return () => ctrl.abort();
  }, [on, topic, refreshToken, nonce]);
  return { ...state, reload };
}

/**
 * "Olay akışı": operational events, ids and codes only. In the cloud console they come from Loki through the
 * metrics service (`/bff/ops/events`); in the pod's admin panel, which has neither, from the api's audit chain.
 */
export function OpsEventFeed({ topic }: { topic?: string }) {
  const onPod = useOptionalAdminSession() !== null;
  const cloud = useOps<OpsEvent[]>(onPod ? null : "events", { limit: "12", topic });
  const pod = useAdminEvents(onPod, topic);
  const state = onPod ? pod : cloud;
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
