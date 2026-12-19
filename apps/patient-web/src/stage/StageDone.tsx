"use client";
import { useCallback, useEffect, useState } from "react";
import { useI18n } from "@/i18n/context";
import { fmtDayMonth, fmtTime } from "@/i18n/format";
import { api } from "@/lib/api";
import { resetBooth } from "@/lib/reset";
import { useLoad } from "@/hooks/useLoad";
import type { ScreenProps } from "@/booth/types";
import type { Presentation } from "@/lib/presentation";
import { DONE_LEAD_MS, DONE_RESET_S, doneAnnouncement } from "@/screens/DoneScreen";
import { Key } from "./Dock";
import { Glass } from "./Glass";
import { Mascot } from "./Mascot";
import { StageRoot } from "./StageRoot";
import { frame, initialMascot } from "./mascot";
import { toldQuiet } from "./session";

/**
 * The end of the visit on the stage: the finish moment (a ring that closes and a check that draws itself,
 * once, quietly), one line, and "Bitir". `GET /done` closes the session exactly as the chat view's last
 * screen does; the booth returns to its start after the same 45 seconds. When a red-flag fact was told in
 * this visit nothing celebrates: the same words, no ring and no green.
 */
export default function StageDone({ sessionId, presentation }: ScreenProps & { presentation: Presentation }) {
  const { t, lang } = useI18n();
  const s = t.stage.done;
  const load = useCallback(() => api.done(sessionId).catch(() => null), [sessionId]);
  const { data } = useLoad(load);
  const [left, setLeft] = useState(DONE_RESET_S);
  const [quiet] = useState(() => toldQuiet(sessionId));
  const [size, setSize] = useState({ h: 0, w: 0 });

  useEffect(() => {
    let tick = 0;
    const lead = window.setTimeout(() => {
      tick = window.setInterval(() => setLeft((n) => Math.max(0, n - 1)), 1000);
    }, DONE_LEAD_MS);
    return () => {
      window.clearTimeout(lead);
      window.clearInterval(tick);
    };
  }, []);
  useEffect(() => {
    if (left === 0) void resetBooth();
  }, [left]);

  const visit = data?.visit_time ? `${fmtTime(data.visit_time, lang)} · ${fmtDayMonth(data.visit_time, lang)}` : null;
  return (
    <StageRoot stage="done" m="done" label={s.title} vars={{ "--dh": `${size.h}px`, "--dkw": `${size.w}px` }}>
      {({ lens }) => (
        <>
          {presentation.mascot.enabled ? <Mascot className="sg-viva" frame={frame(initialMascot, { clips: presentation.mascot.clips_enabled, penSound: false, penVolume: 0, rate: 1 })} /> : null}
          <main className="sg-say">
            <div className="sg-content">
              <div className="sg-fin" data-quiet={quiet || undefined}>
                {quiet ? null : (
                  <svg viewBox="0 0 48 48" aria-hidden="true">
                    <circle className="rg" cx="24" cy="24" r="21" pathLength={100} />
                    <path className="ck" d="m14.5 24.8 6.3 6.3 12.8-13.400" pathLength={1} />
                  </svg>
                )}
                <h1 className="sg-xl">{s.title}</h1>
                <p className="sg-sub">{s.body}</p>
                {visit ? (
                  <p className="sg-sub">
                    {t.done.visitTime}: {visit}
                  </p>
                ) : null}
                {data?.location_tr ? (
                  <p className="sg-sub">
                    {t.done.location}: {data.location_tr}
                  </p>
                ) : null}
                <p className="sg-sub" aria-hidden="true">
                  {t.done.reset(left)}
                </p>
                <p className="sg-sr" aria-live="polite" aria-atomic="true">
                  {t.done.reset(doneAnnouncement(left))}
                </p>
              </div>
            </div>
          </main>
          <Glass fit lens={lens} variant="tray" className="sg-dock" data-d="cta" onSize={setSize}>
            <Key kind="pri" onClick={() => void resetBooth()}>
              {s.finish}
            </Key>
          </Glass>
        </>
      )}
    </StageRoot>
  );
}
