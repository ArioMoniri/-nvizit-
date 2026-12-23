"use client";
import { useEffect, useState } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";
import { OrbHalo } from "@onvizit/ui/brand";
import { OrbIntro } from "@/brand/OrbIntro";
import { OrbWipe } from "@/brand/OrbWipe";
import { useI18n } from "@/i18n/context";
import { api, ApiError } from "@/lib/api";
import { hostLines, type Presentation } from "@/lib/presentation";
import type { LanguageInfo, LookupAppointment, LookupResponse } from "@/lib/schemas";
import { LanguageSelect } from "@/components/Shell";
import { Key, Keypad } from "./Dock";
import { eyesFrame, eyesPreload } from "./eyes";
import { Glass } from "./Glass";
import { useLineVideos } from "./lineVideos";
import { Mascot } from "./Mascot";
import { StageRoot } from "./StageRoot";
import { useEyes } from "./useEyes";
import { useTcIntro } from "./useTcIntro";
import { Tick } from "./icons";
import { MANIFEST, frame, initialMascot } from "./mascot";

const TC_DIGITS = 11;

export interface Verified {
  lookupId: string;
  appointment: LookupAppointment;
}

/** Refusals of the session start (onprem-v1 section 5.4) that send the patient back to the number. */
const BACK_TO_NUMBER = new Set(["lookup_expired", "choice_unknown", "department_unavailable", "previsit_busy", "not_found"]);

/**
 * The first screens of the on-prem booth (owner decisions 9, 15, 18): the T.C. number on a keypad, the
 * day's appointment(s) from `POST /booth/lookup`, and the verification screen that shows who the
 * appointment is for. "Benim değil" deletes the lookup (`…/reject`) and returns to the number. The number
 * lives only in this component's state until it is sent, and is cleared the moment the answer arrives.
 * "Evet, benim randevum" calls `onVerified` (the caller starts the session; `restart` once the patient chose
 * to redo a pre-visit already filled); its refusals are said here in plain words.
 */
export function StageOnboarding({
  presentation,
  onVerified,
  languages = [],
  lang = "tr",
  onLanguage,
}: {
  presentation: Presentation;
  onVerified: (v: Verified, restart: boolean) => Promise<void>;
  /** Site N6: the languages installed and offered on this server (`GET /booth/languages`); a picker only with more than Turkish. */
  languages?: readonly LanguageInfo[];
  lang?: string;
  onLanguage?: (code: string) => void;
}) {
  const { t, lang: uiLang } = useI18n();
  const o = t.stage.onboarding;
  const [digits, setDigits] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [found, setFound] = useState<LookupResponse | null>(null);
  const [choice, setChoice] = useState<string | null>(null);
  const [picked, setPicked] = useState(false);
  const [exists, setExists] = useState(false);
  const [size, setSize] = useState({ h: 0, w: 0 });
  /** Mascot clips that would not play here (the gesture then swaps her pose without the turn). */
  const [failed, setFailed] = useState<readonly string[]>([]);
  const reduced = usePrefersReducedMotion();
  // She introduces herself once, after the first touch, in her first signed intro line (owner decision 45) in the
  // patient's language (none in that language: no intro, never the Turkish line).
  const introText = hostLines(presentation, uiLang).intro_lines[0]?.trim() || null;
  const intro = useTcIntro(introText, uiLang, true);
  const introVideo = useLineVideos(introText ? [introText] : []).videoFor(introText ?? "", intro.clip);

  const lookup = async () => {
    if (digits.length !== TC_DIGITS || busy) return;
    setBusy(true);
    setNote(null);
    try {
      const r = await api.lookup(digits);
      setFound(r);
      const only = r.appointments.length === 1 ? r.appointments[0]! : null;
      setChoice(only?.choice_id ?? null);
      setPicked(!!only);
    } catch (e) {
      const code = e instanceof ApiError ? e.code : "";
      setNote(code === "tc_invalid" ? o.invalid : code === "lookup_rate_limited" ? o.busy : o.notFound);
    } finally {
      setDigits("");
      setBusy(false);
    }
  };
  const back = () => {
    setFound(null);
    setChoice(null);
    setPicked(false);
    setExists(false);
  };
  const notMine = () => {
    if (found) void api.lookupReject(found.lookup_id);
    setNote(null);
    back();
  };
  const confirm = async (restart: boolean) => {
    if (!found || !mine || busy) return;
    setBusy(true);
    setNote(null);
    try {
      await onVerified({ lookupId: found.lookup_id, appointment: mine }, restart);
    } catch (e) {
      const code = e instanceof ApiError ? e.code : "";
      if (code === "previsit_exists") setExists(true);
      else {
        const text = { lookup_expired: o.expired, choice_unknown: o.gone, not_found: o.gone, department_unavailable: o.unavailable, previsit_busy: o.elsewhere }[code] ?? o.failed;
        if (BACK_TO_NUMBER.has(code)) back();
        setNote(text);
      }
    } finally {
      setBusy(false);
    }
  };

  const step = !found ? "tc" : picked ? "appt" : "appt2";
  const mine = found?.appointments.find((a) => a.choice_id === choice) ?? null;
  const settings = { clips: presentation.mascot.clips_enabled, penSound: false, penVolume: 0, rate: 1 };
  const { phase: introPhase, stop: introStop } = intro;
  useEffect(() => {
    if (step !== "tc" && introPhase !== "done") introStop();
  }, [step, introPhase, introStop]);
  // While the number is typed she looks away and covers her eyes (privacy), once her intro is over; she looks back after a pause,
  // once the number is complete, or when the screen moves on.
  const eyes = useEyes({ active: step === "tc" && !busy && introPhase === "done", instant: reduced || !settings.clips || failed.length > 0 });
  const base = intro.voiced ? frame({ ...initialMascot, want: "speaking", playing: "speaking", lip: introVideo }, settings) : frame(initialMascot, settings);
  const viva = eyesFrame(base, eyes.phase, { clips: settings.clips, still: reduced, failed });
  const who = (a: LookupAppointment) => [a.doctor, o.today].filter(Boolean).join(" · ");
  const line = step === "tc" ? o.ask : step === "appt2" ? o.pick : exists ? o.exists : o.found;

  return (
    <StageRoot stage="pip" m={step === "tc" ? "onb" : step} alt={step === "appt"} label={t.stage.call} vars={{ "--dh": `${size.h}px`, "--dkw": `${size.w}px` }}>
      {({ lens }) => (
        <>
          {presentation.mascot.enabled ? <Mascot className="sg-viva" frame={viva} eyes={introPhase === "speaking" ? "intro" : eyes.phase} preload={[MANIFEST.clips.speaking.file, ...eyesPreload()]} onEnded={eyes.ended} onFailed={(c) => setFailed((l) => (l.includes(c) ? l : [...l, c]))} /> : null}
          {/* Owner decision 156: the welcome orb and the orb wipe between these pages. */}
          <OrbIntro greeting={o.welcome} />
          <OrbWipe step={step} content=".sg-say__turn" />
          <main className="sg-say" aria-live="polite">
            <div className="sg-say__turn" key={step}>
              <h1 className="sg-line">{line}</h1>
              <div className="sg-content">
                {step === "tc" ? (
                  <>
                    <div className="sg-tc" role="img" aria-label={`${o.tc}. ${o.tcProgress(digits.length)}`}>
                      {Array.from({ length: TC_DIGITS }, (_, i) => (
                        <i key={i} className={i < digits.length ? "is-f" : i === digits.length ? "is-c" : ""} />
                      ))}
                    </div>
                    {busy ? <p className="sg-note">{o.looking}</p> : note ? <p className="sg-note" role="alert">{note}</p> : null}
                    {languages.length > 1 && onLanguage ? <LanguageSelect languages={languages} value={lang} onChange={onLanguage} label={t.language.label} /> : null}
                  </>
                ) : step === "appt2" && found ? (
                  <div className="sg-pick" role="radiogroup" aria-label={o.pick}>
                    {found.appointments.map((a, i) => (
                      <button key={a.choice_id} type="button" role="radio" aria-checked={choice === a.choice_id} style={{ "--i": i } as React.CSSProperties} onClick={() => setChoice(a.choice_id)}>
                        <span className="tm">{a.time ?? ""}</span>
                        <span className="wh">
                          {a.department}
                          <small>{who(a)}</small>
                        </span>
                        <span className="rd">
                          <Tick className="" />
                        </span>
                      </button>
                    ))}
                  </div>
                ) : mine ? (
                  <div className="sg-appt">
                    {mine.time ? <p className="sg-xl">{mine.time}</p> : null}
                    <p className="sg-dep" style={{ "--i": 1 } as React.CSSProperties}>
                      {mine.department}
                    </p>
                    <p className="sg-sub" style={{ "--i": 2 } as React.CSSProperties}>
                      {who(mine)}
                    </p>
                    <p className="sg-sub" style={{ "--i": 3 } as React.CSSProperties} data-who>
                      {[mine.display_name, mine.sex === "F" || mine.sex === "M" ? o.sex[mine.sex] : null, mine.age_years != null ? o.age(mine.age_years) : null].filter(Boolean).join(" · ")}
                    </p>
                    {busy ? <p className="sg-note">{o.starting}</p> : note ? <p className="sg-note" role="alert">{note}</p> : null}
                  </div>
                ) : null}
              </div>
            </div>
          </main>
          <Glass fit lens={lens} variant="tray" className={step === "tc" ? "sg-dock is-flat" : "sg-dock"} data-d={step === "tc" ? "keypad" : "cta"} onSize={setSize}>
            {step === "tc" ? (
              <Keypad
                busy={busy}
                canGo={digits.length === TC_DIGITS}
                onDigit={(d) => {
                  setNote(null);
                  eyes.press(digits.length + 1 >= TC_DIGITS);
                  setDigits((v) => (v.length < TC_DIGITS ? v + d : v));
                }}
                onErase={() => {
                  eyes.press(false);
                  setDigits((v) => v.slice(0, -1));
                }}
                onGo={() => void lookup()}
              />
            ) : step === "appt2" ? (
              <Key kind="pri" disabled={!choice} onClick={() => setPicked(true)}>
                {o.go}
              </Key>
            ) : exists ? (
              <Key kind="pri" disabled={busy} onClick={() => void confirm(true)}>
                {o.restart}
              </Key>
            ) : (
              <Key kind="pri" disabled={busy} onClick={() => void confirm(false)}>
                {o.mine}
              </Key>
            )}
          </Glass>
          {/* Owner decision 156: the halo behind the tray (anchored to it, so after it in the page). */}
          <OrbHalo className="ob-halo--dock" hollow={false} />
          {step === "appt" ? (
            <button type="button" className="sg-alt" onClick={notMine}>
              {exists ? o.keep : o.notMine}
            </button>
          ) : null}
        </>
      )}
    </StageRoot>
  );
}
