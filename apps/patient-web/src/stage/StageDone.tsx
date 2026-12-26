"use client";
import { useCallback, useEffect, useState } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import { fmtDayMonth, fmtTime } from "@/i18n/format";
import { api } from "@/lib/api";
import { resetBooth } from "@/lib/reset";
import { useLoad } from "@/hooks/useLoad";
import type { ScreenProps } from "@/booth/types";
import type { Presentation } from "@/lib/presentation";
import { DONE_LEAD_MS, DONE_RESET_S, doneAnnouncement } from "@/screens/DoneScreen";
import { childModeOf } from "@/child/childMode";
import { CelebrationLayer } from "./Celebration";
import { CONFETTI_MS, FINISH_PARTICLES_AT, reward } from "./celebrate";
import { Key } from "./Dock";
import { Glass } from "./Glass";
import { Mascot } from "./Mascot";
import { StageRoot } from "./StageRoot";
import { finishFrame } from "./mascot";
import { toldQuiet, wasRecorded } from "./session";
import { useStageLayout } from "./useStageLayout";

/**
 * The end of the visit on the stage, three seconds and then stillness: the ring closes and the check
 * draws itself, "Tamamlandı" rises, then what happens next (the owner's own lines: what was told went to
 * the doctor, where to wait, and thanks for the research recording only when one was really made), and
 * one key. Once the tick has drawn, real colourful confetti is thrown up from it, once (owner, 2026-12-26; a
 * lighter burst at `subtle`, none at `off`); a child's finish keeps the light motes. `GET /done` closes the session
 * exactly as the chat view's last screen does; the booth returns to its start after the same 45 seconds.
 * After a red-flag fact or the RED core the same words stand in ink, by a fade: no green, no confetti, and no word, colour
 * or icon that tells the patient why.
 */
export default function StageDone({ sessionId, state, presentation, consents }: ScreenProps & { presentation: Presentation }) {
  const { t, lang } = useI18n();
  const s = t.stage.done;
  const load = useCallback(() => api.done(sessionId).catch(() => null), [sessionId]);
  const { data } = useLoad(load);
  // RB-67: the countdown back to the start is `booth.done_reset_s` (45 s, as the chat view's).
  const [left, setLeft] = useState(presentation.booth.done_reset_s ?? DONE_RESET_S);
  // A red-flag fact told in this visit, or a visit that reached the RED core: nothing celebrates.
  const [quiet] = useState(() => toldQuiet(sessionId) || !!state.red || state.screen === "red_core");
  const [recorded] = useState(() => wasRecorded(sessionId));
  const reduced = usePrefersReducedMotion();
  // Child mode (playful or teen, the server's call): they keep their stars and get no confetti.
  const child = childModeOf(state) !== "off";
  const end = reward("visitDone", { level: presentation.celebrations.level, quiet, still: reduced, child });
  const [size, setSize] = useState({ h: 0, w: 0 });
  const [failed, setFailed] = useState<string[]>([]);
  // She closes her notepad once, then rests in her idle loop: a cross-fade (the clip before stays whole
  // under the new one), never a cut, since the closing clip ends a little larger in frame.
  const [closed, setClosed] = useState(false);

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
  // What happens next. The time and the place only when the server really sends them.
  const rows = [
    s.sent,
    s.wait,
    ...(recorded && consents.includes("research") ? [s.research] : []),
    ...(visit ? [`${t.done.visitTime}: ${visit}`] : []),
    ...(data?.location_tr ? [`${t.done.location}: ${data.location_tr}`] : []),
  ];
  // She keeps clear of the words and the key: placed from what is measured, as in the call.
  const rootRef = useStageLayout("host", `${rows.length}|${data ? 1 : 0}`);
  return (
    <StageRoot rootRef={rootRef} stage="done" m="done" label={s.title} vars={{ "--dh": `${size.h}px`, "--dkw": `${size.w}px` }} flags={{ quiet: quiet ? "" : undefined, level: presentation.celebrations.level }}>
      {({ lens, still }) => (
        <>
          {still ? null : end.confetti > 0 ? (
            <CelebrationLayer kind="confetti" count={end.confetti} ms={CONFETTI_MS} delay={FINISH_PARTICLES_AT} id="finish" origin="page" />
          ) : (
            <CelebrationLayer count={end.motes} ms={1500} delay={FINISH_PARTICLES_AT} id="finish" origin="page" />
          )}
          {presentation.mascot.enabled ? (
            <Mascot
              className="sg-viva"
              frame={finishFrame({ clips: presentation.mascot.clips_enabled, penSound: false, penVolume: 0, rate: 1 }, closed ? [...failed, "close_proud"] : failed)}
              onEnded={() => setClosed(true)}
              onFailed={(c) => setFailed((f) => [...f, c])}
            />
          ) : null}
          <main className="sg-say">
            <div className="sg-content">
              <div className="sg-fin" data-quiet={end.disc === "ink" || undefined}>
                {end.disc === "none" ? null : (
                  <svg viewBox="0 0 48 48" aria-hidden="true">
                    <circle className="rg" cx="24" cy="24" r="21" pathLength={100} />
                    <path className="ck" d="m14.5 24.8 6.3 6.3 12.8-13.4" pathLength={1} />
                  </svg>
                )}
                <h1 className="sg-xl">{s.title}</h1>
                <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
                  {rows.map((row, i) => (
                    <li key={row} className="sg-sub sg-next" style={{ "--i": i } as React.CSSProperties}>
                      {row}
                    </li>
                  ))}
                </ul>
                <p className="sg-sub sg-next" style={{ "--i": rows.length } as React.CSSProperties} aria-hidden="true">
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
