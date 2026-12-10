"use client";
import { useEffect, useState } from "react";

/** Current time, re-rendered every `ms` (countdowns, data age). */
export function useNow(ms = 1000): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), ms);
    return () => window.clearInterval(id);
  }, [ms]);
  return now;
}

export function countdown(target: string | null | undefined, now: Date): { text: string; expired: boolean } {
  if (!target) return { text: "—", expired: false };
  const ms = new Date(target).getTime() - now.getTime();
  if (!Number.isFinite(ms)) return { text: "—", expired: false };
  if (ms <= 0) return { text: "süre doldu", expired: true };
  const s = Math.floor(ms / 1000);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const mmss = `${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
  return { text: h ? `${h}:${mmss}` : mmss, expired: false };
}
