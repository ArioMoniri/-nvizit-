import type { Status } from "@onvizit/ui";
import type { MonitorState } from "./types";

export const MONITOR_BADGE: Record<MonitorState, { status: Status; label: string }> = {
  ok: { status: "ok", label: "OK" },
  warning: { status: "waiting", label: "Uyarı" },
  alarm: { status: "alarm", label: "Alarm" },
  unknown: { status: "neutral", label: "Veri yok" },
};
