"use client";
import { useEffect, useState } from "react";
import { useI18n } from "@/i18n/context";
import type { Milestone as MilestoneKind } from "@/lib/journey";
import { CheckDraw } from "./CheckDraw";

export const MILESTONE_MS = 3600;

/**
 * Small celebratory moment when a section completes: a check draws itself, one line of thanks.
 * No confetti, no sound. Announced politely; disappears on its own.
 */
export function Milestone({ kind, id }: { kind: MilestoneKind | null; id: number }) {
  const { t } = useI18n();
  // Mounted fresh right after a forward step (the chat page has no milestone slot): show it at once.
  const [shown, setShown] = useState<number | null>(kind ? id : null);
  const [prevId, setPrevId] = useState(id);
  if (id !== prevId) {
    setPrevId(id);
    setShown(kind ? id : null);
  }
  useEffect(() => {
    if (shown == null) return;
    const t = window.setTimeout(() => setShown(null), MILESTONE_MS);
    return () => window.clearTimeout(t);
  }, [shown]);

  const text = kind ? t.milestone[kind] : null;
  return (
    <div className="pw-milestone-slot" role="status" aria-live="polite">
      {shown != null && text ? (
        <div className="pw-milestone glass-pill" key={shown}>
          <CheckDraw size={36} />
          <div>
            <p className="pw-milestone__title">{text.title}</p>
            <p className="pw-milestone__body">{text.body}</p>
          </div>
        </div>
      ) : null}
    </div>
  );
}
