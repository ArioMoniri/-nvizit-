"use client";
import { useEffect, useRef, useState } from "react";
import { usePrefersReducedMotion } from "@onvizit/ui";
import { OrbHalo } from "@onvizit/ui/brand";
import { OrbIntro } from "@/brand/OrbIntro";
import { OrbTcFill } from "@/brand/OrbTcFill";
import { OrbWipe } from "@/brand/OrbWipe";
import { useI18n } from "@/i18n/context";
import { api, ApiError, phraseClipUrl, type BoothErrorReport } from "@/lib/api";
import { voicePlayer } from "@/lib/voiceUnlock";
import { tr } from "@/i18n/tr";
import { logBoothEvent } from "@/lib/boothEvents";
import { hostLines, type Presentation } from "@/lib/presentation";
import type { LanguageInfo, LookupAppointment, LookupResponse } from "@/lib/schemas";
import { LanguageSelect } from "@/components/Shell";
import { Key, Keypad } from "./Dock";
import { eyesFrame, eyesPreload } from "./eyes";
import { Glass } from "./Glass";
import { useLineVideos } from "./lineVideos";
import { tcDigits } from "./inputMode";
import { keyClip, phraseClipKey } from "./tcLines";
import { Mascot } from "./Mascot";
import { StageRoot } from "./StageRoot";
import { useEyes } from "./useEyes";
import { useTcIntro } from "./useTcIntro";
import { TcSlots } from "./TcSlots";
import { Tick } from "./icons";
import { MANIFEST, frame, initialMascot } from "./mascot";
import { TcNotice } from "./TcNotice";
import { HaltScreen, useHaltReference } from "./HaltScreen";
import { BACK_TO_NUMBER, HALT, TC_DIGITS, boothErrorSigned, completedLine, haltLines, lookupOutcome, maskTc, reportClass, startOutcome, tcChecksumOk, tcState, type TcAction, type TcOutcome, type TcState } from "./tcErrors";

/** A failed lookup keeps the typed digits for a correction this long, then the screen forgets them. */
const KEEP_MS = 60_000;
/** Under this age the appointment is a child's: the verification screen speaks to the parent. */
const ADULT_AGE = 18;
/** The T.C. screen's signed lines with a stored clip (`services/api` `booth_phrase_clips.PHRASES`). */
const PHRASE_KEYS = ["ask", "pick", "found", "exists", "notFound", "invalid", "expired", "gone"] as const;

export interface Verified {
  lookupId: string;
  appointment: LookupAppointment;
}

/**
 * The first screens of the on-prem booth (owner decisions 9, 15, 18): the T.C. number on a keypad, the
 * day's appointment(s) from `POST /booth/lookup`, and the verification screen that shows who the
 * appointment is for. "Benim değil" deletes the lookup (`…/reject`) and returns to the number. The number
 * lives only in this component's state until it is sent; it is cleared once appointments are found, and a
 * refused number is kept (masked but for its last two digits) for a correction for at most a minute.
 * "Evet, benim randevum" calls `onVerified` (the caller starts the session; `restart` once the patient chose
 * to redo a pre-visit already filled). Every refusal is one clear state (stage/tcErrors.ts, TcNotice.tsx);
 * the api's code goes to the booth event log only. Owner rules of 24 Dec 2026: a completed pre-visit
 * (`previsit_done`) is said kindly with its signed line, as an info screen and not an error, with two
 * choices: «Tamam» (finish) and «Yeniden doldur» (redo: a new interview that replaces the old one), no
 * detail of it and no staff call; a pre-visit left mid-way comes back by itself, at any booth.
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
  const [note, setNote] = useState<(TcState & { trace: string }) | null>(null);
  const [found, setFound] = useState<LookupResponse | null>(null);
  const [choice, setChoice] = useState<string | null>(null);
  const [picked, setPicked] = useState(false);
  const [exists, setExists] = useState(false);
  const [completed, setCompleted] = useState(false);
  const [size, setSize] = useState({ h: 0, w: 0 });
  /** Mascot clips that would not play here (the gesture then swaps her pose without the turn). */
  const [failed, setFailed] = useState<readonly string[]>([]);
  const reduced = usePrefersReducedMotion();
  // She introduces herself once, after the first touch, in her first signed intro line (owner decision 45) in the
  // patient's language (none in that language: no intro, never the Turkish line).
  const introText = hostLines(presentation, uiLang).intro_lines[0]?.trim() || null;
  const intro = useTcIntro(introText, uiLang, true);
  const introVideo = useLineVideos(introText ? [introText] : []).videoFor(introText ?? "", intro.clip);
  /** Decision 168: a failure the patient cannot fix; the calm screen with its reference code. */
  const [halt, setHalt] = useState<{ trace: string; reference: string | null; report: BoothErrorReport | null } | null>(null);
  const reference = useHaltReference(halt);
  /** Keys pressed on the keypad (the colourful Ö waits while the patient types). */
  const [keys, setKeys] = useState(0);
  /** Refused numbers so far (the slots shake once for each). */
  const [refused, setRefused] = useState(0);

  const fail = (outcome: TcOutcome, code: string, status: number | null, extra: { n?: number; wait?: number | null; error?: unknown; endpoint?: string } = {}) => {
    const trace = logBoothEvent("tc", code, status);
    if (HALT.has(outcome)) {
      // The number is never kept behind the calm screen; the details go to the admin panel under the code.
      setDigits("");
      setNote(null);
      const given = extra.error instanceof ApiError ? extra.error.reference : null;
      const report: BoothErrorReport | null = given ? null : { error_class: reportClass(code), endpoint: extra.endpoint ?? "/api/v1/booth/lookup", method: "POST", code, status: status ?? 0 };
      return setHalt({ trace, reference: given, report });
    }
    const state = tcState(outcome, code, t, extra);
    if (!state.keep) setDigits("");
    setNote({ ...state, trace });
  };
  const lookup = async () => {
    if (busy || digits.length === 0) return;
    // Checked here first: a wrong length or check digit is said at once and costs no lookup.
    // #413: a refused number shakes the slots once, the booth's own checks too.
    if (digits.length !== TC_DIGITS) {
      setRefused((n) => n + 1);
      return fail("short", "tc_short", null, { n: digits.length });
    }
    if (!tcChecksumOk(digits)) {
      setRefused((n) => n + 1);
      return fail("checksum", "tc_checksum", null);
    }
    setBusy(true);
    setNote(null);
    try {
      const r = await api.lookup(digits);
      setDigits("");
      setFound(r);
      const only = r.appointments.length === 1 ? r.appointments[0]! : null;
      setChoice(only?.choice_id ?? null);
      setPicked(!!only);
    } catch (e) {
      const { outcome, code, status } = lookupOutcome(e);
      fail(outcome, code, status, { wait: e instanceof ApiError ? e.retryAfter : null, error: e, endpoint: "/api/v1/booth/lookup" });
      if (code !== "lookup_rate_limited") setRefused((n) => n + 1); // #413: the slots shake once
    } finally {
      setBusy(false);
    }
  };
  const act = (a: TcAction) => {
    if (a === "retry") return void (found ? confirm(exists) : lookup());
    if (a === "clear" || a === "again") setDigits("");
    setNote(null);
  };
  // A refused number is not kept for the next person at the booth.
  useEffect(() => {
    if (!note || !digits) return;
    const id = window.setTimeout(() => {
      setDigits("");
      setNote(null);
    }, KEEP_MS);
    return () => window.clearTimeout(id);
  }, [note, digits]);
  // On-site spec D2: digits from a physical keyboard or a card/barcode reader fill the eleven boxes without a
  // tap; Backspace deletes, Enter sends, any other key is ignored; the on-screen pad keeps working. A field
  // with the focus (none on this step) keeps its keys. The number stays in this component's state only.
  const lookupRef = useRef(lookup);
  const noteRef = useRef(note);
  useEffect(() => {
    lookupRef.current = lookup;
    noteRef.current = note;
  });
  const onNumberStep = !found;
  useEffect(() => {
    if (!onNumberStep) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
      const el = e.target as HTMLElement | null;
      if (el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName))) return;
      if (/^[0-9]$/.test(e.key)) {
        e.preventDefault();
        setNote(null);
        setDigits((v) => (v.length < TC_DIGITS ? v + e.key : v));
      } else if (e.key === "Backspace") {
        e.preventDefault();
        setDigits((v) => v.slice(0, -1));
      } else if (e.key === "Enter" && !noteRef.current && !(el && ["BUTTON", "A"].includes(el.tagName))) {
        // A refusal's card (and a focused button) keeps its own Enter.
        e.preventDefault();
        void lookupRef.current();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onNumberStep]);
  // Kit 3f.1 (owner): the number pasted, from Cmd/Ctrl+V, the field's context menu or a tablet keyboard's
  // suggestion bar: its digits only fill the slots; nothing is looked up until "Devam" (or Enter), and the
  // booth's own length and check-digit checks then say what they always say.
  const tcField = useRef<HTMLInputElement>(null);
  const busyRef = useRef(busy);
  useEffect(() => {
    busyRef.current = busy;
  });
  const fill = (text: string) => {
    if (busyRef.current) return;
    setNote(null);
    setDigits(tcDigits(text, TC_DIGITS));
  };
  // A paste with nothing focused (Chromium sends it to the page); Safari needs the field, focused below.
  useEffect(() => {
    if (!onNumberStep) return;
    const onPaste = (e: ClipboardEvent) => {
      if ((e.target as HTMLElement | null)?.closest?.("input, textarea, [contenteditable]")) return;
      const text = e.clipboardData?.getData("text") ?? "";
      if (!text) return;
      e.preventDefault();
      fill(text);
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, [onNumberStep]);
  const back = () => {
    setFound(null);
    setChoice(null);
    setPicked(false);
    setExists(false);
    setCompleted(false);
  };
  /** "Başa dön", or 30 s on the calm screen: the start again, with no number and no ticket left behind. */
  const home = () => {
    if (found) void api.lookupReject(found.lookup_id);
    setDigits("");
    setNote(null);
    setHalt(null);
    back();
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
      const { outcome, code, status } = startOutcome(e);
      if (outcome === "exists") setExists(true);
      else if (code === "previsit_done") setCompleted(true);
      else {
        if (BACK_TO_NUMBER.has(outcome) && !HALT.has(outcome)) back();
        fail(outcome, code, status, { error: e, endpoint: "/api/v1/booth/sessions" });
      }
    } finally {
      setBusy(false);
    }
  };

  const step = !found ? "tc" : picked ? "appt" : "appt2";
  const mine = found?.appointments.find((a) => a.choice_id === choice) ?? null;
  // With a mouse or a trackpad the number's field takes the focus (Cmd+V works at once); never on a touch screen,
  // where a focused field would raise the keyboard over the keypad.
  useEffect(() => {
    if (step !== "tc" || halt || typeof window.matchMedia !== "function" || !window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    tcField.current?.focus({ preventScroll: true });
  }, [step, halt]);
  const settings = { clips: presentation.mascot.clips_enabled, penSound: false, penVolume: 0, rate: 1 };
  const { phase: introPhase, stop: introStop } = intro;
  useEffect(() => {
    if (step !== "tc" && introPhase !== "done") introStop();
  }, [step, introPhase, introStop]);
  // While the number is typed she looks away and covers her eyes (privacy), once her intro is over; she looks back after a pause,
  // once the number is complete, or when the screen moves on.
  const eyes = useEyes({ active: step === "tc" && !busy && introPhase === "done", instant: reduced || !settings.clips || failed.length > 0 });
  // #376: nothing is said or asked here, so at rest she stands still (her pose, breathing; stage.css): her idle
  // loop dips her head and winks every 6 s, which read as a nod to nothing at the T.C. number. The intro and the
  // privacy gesture still play their clips.
  const who = (a: LookupAppointment) => [a.doctor, o.today].filter(Boolean).join(" · ");
  const child = mine?.age_years != null && mine.age_years < ADULT_AGE;
  const ce = t.boothErrors.tc;
  const halted = halt ? haltLines(t, uiLang) : null;
  const line = halted ? halted.title : step === "tc" ? o.ask : step === "appt2" ? o.pick : completed || exists ? completedLine(t, uiLang) : child ? ce.childFound : o.found;
  // After a refusal the kept number shows its last two digits, so the patient can tell it is theirs.
  const shown = note?.keep && digits.length === TC_DIGITS ? maskTc(digits) : null;
  // Kit 3f.2 (owner): the screen's signed lines are said from their stored clips (`GET /booth/phrase-clips/{key}`,
  // #425) in the patient's language, as the stage's lines are said: her lip-synced line video with its voice (its
  // clip's key), else the Turkish line's video under this language's voice (C-MOTION's fallback), else the stage's
  // own way: her rest pose with the voice's mouth; only while the clip sounds. Silent, she stands still (kit hotfix 3b). Only a line shown as
  // signed is said; the T.C. number's own line is her intro here (`useTcIntro`), and the notices stay text.
  const sayKey = halted || note ? null : (PHRASE_KEYS.find((k) => (o as unknown as Record<string, string>)[k] === line && (k !== "ask" || !introText)) ?? null);
  const said = useRef<string | null>(null);
  useEffect(() => {
    if (!sayKey) {
      said.current = null;
      return;
    }
    if (sayKey === said.current || (step === "tc" && introPhase !== "done")) return;
    said.current = sayKey;
    const a = voicePlayer();
    if (!a) return;
    a.src = phraseClipUrl(sayKey, uiLang);
    a.play().catch(() => {
      // not allowed yet, or no clip on this pod (404): the line stays on the screen, silent
    });
  }, [sayKey, uiLang, step, introPhase]);
  const [voicing, setVoicing] = useState(false);
  useEffect(() => {
    const a = voicePlayer();
    if (!a) return;
    const on = () => setVoicing(a.currentSrc.includes("/booth/phrase-clips/"));
    const off = () => setVoicing(false);
    a.addEventListener("playing", on);
    for (const e of ["ended", "pause", "error", "emptied"]) a.addEventListener(e, off);
    return () => {
      a.removeEventListener("playing", on);
      for (const e of ["ended", "pause", "error", "emptied"]) a.removeEventListener(e, off);
      // The session's own voice takes over: nothing of these screens keeps sounding.
      if (a.currentSrc.includes("/booth/phrase-clips/")) a.pause();
    };
  }, []);
  const [lineKeys, setLineKeys] = useState<{ say: string; lang: string; own: string | null; tr: string | null } | null>(null);
  useEffect(() => {
    if (!sayKey) return;
    let live = true;
    const own = (o as unknown as Record<string, string>)[sayKey] ?? "";
    const base = (tr.stage.onboarding as unknown as Record<string, string>)[sayKey] ?? "";
    void Promise.all([phraseClipKey(own, uiLang), phraseClipKey(base, "tr")]).then(([a, b]) => live && setLineKeys({ say: sayKey, lang: uiLang, own: a, tr: b }));
    return () => {
      live = false;
    };
  }, [sayKey, uiLang, o]);
  const lineVideos = useLineVideos([]);
  const lk = lineKeys && lineKeys.say === sayKey && lineKeys.lang === uiLang ? lineKeys : null;
  const lip = voicing && lk ? (lineVideos.videoFor("", keyClip(lk.own)) ?? lineVideos.videoFor("", keyClip(lk.tr))) : null;
  const base = intro.voiced
    ? frame({ ...initialMascot, want: "speaking", playing: "speaking", lip: introVideo }, settings)
    : voicing && settings.clips
      ? frame({ ...initialMascot, want: "speaking", playing: "speaking", lip, failed: [...failed] }, settings)
      : frame(initialMascot, { ...settings, clips: false });
  const viva = eyesFrame(base, eyes.phase, { clips: settings.clips, still: reduced, failed });

  return (
    <StageRoot stage="pip" m={step === "tc" ? "onb" : step} alt={step === "appt"} label={t.stage.call} vars={{ "--dh": `${size.h}px`, "--dkw": `${size.w}px` }} flags={{ voice: voicing ? (lip ? "lips" : "mouth") : undefined }}>
      {({ lens }) => (
        <>
          {presentation.mascot.enabled ? <Mascot className="sg-viva" frame={viva} eyes={introPhase === "speaking" ? "intro" : eyes.phase} preload={[MANIFEST.clips.speaking.file, ...eyesPreload()]} onEnded={eyes.ended} onFailed={(c) => setFailed((l) => (l.includes(c) ? l : [...l, c]))} /> : null}
          {/* Owner decision 156: the welcome orb and the orb wipe between these pages. */}
          <OrbIntro greeting={o.welcome} />
          <OrbWipe step={step} content=".sg-say__turn" />
          {/* The colourful Ö fills now and then on the T.C. screen only (never during the pre-visit). */}
          {step === "tc" ? <OrbTcFill keys={keys} notice={!!note} busy={busy} /> : null}
          <main className="sg-say" aria-live="polite">
            <div className="sg-say__turn" key={step}>
              <h1 className="sg-line">{line}</h1>
              <div className="sg-content">
                {halted ? (
                  <HaltScreen lines={halted} reference={halt?.reference ?? reference} trace={halt?.trace ?? ""} onHome={home} />
                ) : step === "tc" ? (
                  <>
                    {/* #413: the digit slots (decision 9: the number is shown); after a refusal the kept number shows its
                        last two digits only (#363). */}
                    <div className="sg-tc-wrap">
                      <TcSlots
                        digits={digits}
                        hide={shown ? TC_DIGITS - 2 : 0}
                        length={TC_DIGITS}
                        label={`${o.tc}. ${o.tcProgress(digits.length)}${shown && boothErrorSigned("tc.masked") ? `. ${ce.masked(digits[9]!, digits[10]!)}` : ""}`}
                        shake={refused}
                      />
                      {/* The number's own field over the slots (unseen): typing and paste, never a lookup by itself. */}
                      <input
                        ref={tcField}
                        className="sg-tc-field"
                        data-paste=""
                        aria-label={o.tc}
                        value={shown ? "" : digits}
                        inputMode="numeric"
                        autoComplete="off"
                        autoCorrect="off"
                        spellCheck={false}
                        disabled={busy}
                        onChange={(e) => fill(e.target.value)}
                        onPaste={(e) => {
                          e.preventDefault();
                          fill(e.clipboardData.getData("text"));
                        }}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" && !noteRef.current) {
                            e.preventDefault();
                            void lookupRef.current();
                          }
                        }}
                      />
                    </div>
                    {/* The lookup's wait stands directly under the slots, in a line kept for it (nothing moves when it comes). */}
                    <div className="sg-tcnote-slot">
                      {busy ? (
                        <p className="sg-tcnote" role="status">
                          {o.looking}
                        </p>
                      ) : null}
                    </div>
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
                    {busy ? <p className="sg-tcwait" role="status">{o.starting}</p> : null}
                  </div>
                ) : null}
              </div>
            </div>
          </main>
          {/* A refusal takes the tray: the keypad (or the confirm key) becomes the state card, on glass; "Numarayı
              düzelt" brings the keypad back with the number kept. */}
          <Glass fit lens={lens} variant="tray" className={step === "tc" && !note && !halted ? "sg-dock is-flat" : "sg-dock"} data-d={halted ? "halt" : note ? "notice" : step === "tc" ? "keypad" : "cta"} onSize={setSize}>
            {halted ? (
              <Key kind="pri" grow data-halt-home="" onClick={home}>
                {halted.home}
              </Key>
            ) : note ? (
              <TcNotice key={note.trace} state={note} trace={note.trace} onAction={act} />
            ) : step === "tc" ? (
              <Keypad
                busy={busy}
                canGo={digits.length > 0}
                onDigit={(d) => {
                  setNote(null);
                  eyes.press(digits.length + 1 >= TC_DIGITS);
                  setKeys((k) => k + 1);
                  setDigits((v) => (v.length < TC_DIGITS ? v + d : v));
                }}
                onErase={() => {
                  eyes.press(false);
                  setKeys((k) => k + 1);
                  setDigits((v) => v.slice(0, -1));
                }}
                onGo={() => void lookup()}
              />
            ) : step === "appt2" ? (
              <Key kind="pri" disabled={!choice} onClick={() => setPicked(true)}>
                {o.go}
              </Key>
            ) : completed ? (
              <Key kind="pri" onClick={home}>
                {o.doneOk}
              </Key>
            ) : exists ? (
              <Key kind="pri" disabled={busy} onClick={() => void confirm(true)}>
                {o.restart}
              </Key>
            ) : (
              <Key kind="pri" disabled={busy} onClick={() => void confirm(false)}>
                {child ? ce.childMine : o.mine}
              </Key>
            )}
          </Glass>
          {/* Owner decision 156: the halo behind the tray (anchored to it, so after it in the page). */}
          <OrbHalo className="ob-halo--dock" hollow={false} shape="panel" />
          {step === "appt" && !halted && completed ? (
            <button type="button" className="sg-alt" disabled={busy} onClick={() => void confirm(true)}>
              {o.redo}
            </button>
          ) : step === "appt" && !halted ? (
            <button type="button" className="sg-alt" onClick={notMine}>
              {exists ? o.keep : child ? ce.childNotMine : o.notMine}
            </button>
          ) : null}
        </>
      )}
    </StageRoot>
  );
}
