"use client";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useI18n } from "@/i18n/context";
import { api, phraseClipUrl, type BoothErrorReport } from "@/lib/api";
import { isUnlockSound, voicePlayer } from "@/lib/voiceUnlock";
import type { Presentation } from "@/lib/presentation";
import type { LanguageInfo, LookupAppointment, LookupResponse } from "@/lib/schemas";
import { LanguageSelect } from "@/components/Shell";
import { Key, Keypad } from "./Dock";
import { Glass } from "./Glass";
import { tcDigits, tcKey } from "./inputMode";
import { Mascot } from "./Mascot";
import { StageRoot } from "./StageRoot";
import { Tick } from "./icons";
import { frame, initialMascot } from "./mascot";
import { useLineVideos } from "./lineVideos";
import { keyClip, phraseClipKey } from "./tcLines";
import { tr } from "@/i18n/tr";
import { HaltScreen, useHaltReference } from "./HaltScreen";
import { completedLine, haltLines, lookupRoute, reportOf, startRoute } from "./halt";

const TC_DIGITS = 11;

/** What the start does with a pre-visit already there: write a new one, go on with the open one here, or neither. */
export type OnExisting = "restart" | "resume" | null;

export interface Verified {
  lookupId: string;
  appointment: LookupAppointment;
}


/**
 * The first screens of the on-prem booth (owner decisions 9, 15, 18): the T.C. number on a keypad, the
 * day's appointment(s) from `POST /booth/lookup`, and the verification screen that shows who the
 * appointment is for. "Benim değil" deletes the lookup (`…/reject`) and returns to the number. The number
 * lives only in this component's state until it is sent, and is cleared the moment the answer arrives.
 * "Evet, benim randevum" calls `onVerified` (the caller starts the session; `restart` once the patient chose
 * to redo a pre-visit already filled); its refusals are said here in plain words. One pre-visit per
 * appointment (owner decision 168): a completed one (`previsit_done`) is said with its signed line and
 * "Başa dön" only, no detail of it and no staff call; a pre-visit left mid-way comes back by itself.
 */
export function StageOnboarding({
  presentation,
  onVerified,
  languages = [],
  lang = "tr",
  onLanguage,
}: {
  presentation: Presentation;
  onVerified: (v: Verified, existing: OnExisting) => Promise<void>;
  /** Site N6: the languages installed and offered on this server (`GET /booth/languages`); a picker only with more than Turkish. */
  languages?: readonly LanguageInfo[];
  lang?: string;
  onLanguage?: (code: string) => void;
}) {
  const { t, lang: screenLang } = useI18n();
  const o = t.stage.onboarding;
  const [digits, setDigits] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [found, setFound] = useState<LookupResponse | null>(null);
  const [choice, setChoice] = useState<string | null>(null);
  const [picked, setPicked] = useState(false);
  const [exists, setExists] = useState(false);
  /** `previsit_busy`: the visit is open on another booth; the patient may go on with it here. */
  const [elsewhere, setElsewhere] = useState(false);
  const [completed, setCompleted] = useState(false);
  const [size, setSize] = useState({ h: 0, w: 0 });
  /** Owner decision 168: a failure the patient cannot fix; the calm screen with its reference code. */
  const [halt, setHalt] = useState<{ trace: string; reference: string | null; report: BoothErrorReport | null } | null>(null);
  const reference = useHaltReference(halt);
  const stop = (e: unknown, endpoint: string) => {
    setNote(null);
    setHalt({ trace: `${Date.now()}`, ...reportOf(e, endpoint) });
  };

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
      const route = lookupRoute(e);
      if (route === "halt") stop(e, "/api/v1/booth/lookup");
      else setNote(route === "invalid" ? o.invalid : o.notFound);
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
    setElsewhere(false);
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
  const confirm = async (existing: OnExisting) => {
    if (!found || !mine || busy) return;
    setBusy(true);
    setNote(null);
    try {
      await onVerified({ lookupId: found.lookup_id, appointment: mine }, existing);
    } catch (e) {
      const route = startRoute(e);
      if (route === "exists") setExists(true);
      else if (route === "busy" && existing !== "resume") setElsewhere(true);
      else if (route === "completed") setCompleted(true);
      else if (route === "halt" || route === "busy") stop(e, "/api/v1/booth/sessions");
      else {
        back();
        setNote(route === "expired" ? o.expired : o.gone);
      }
    } finally {
      setBusy(false);
    }
  };

  const step = !found ? "tc" : picked ? "appt" : "appt2";
  // The T.C. number from a physical keyboard too (pod report, kit 3c): digits, Backspace, Enter.
  const keysRef = useRef({ on: false, digits, busy, lookup });
  useEffect(() => {
    keysRef.current = { on: step === "tc" && !halt, digits, busy, lookup };
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const k = keysRef.current;
      if (!k.on || e.repeat) return;
      const next = tcKey({ key: e.key, ctrlKey: e.ctrlKey, metaKey: e.metaKey, altKey: e.altKey, isComposing: e.isComposing, target: e.target }, k.digits, TC_DIGITS);
      if (!next) return;
      e.preventDefault();
      if (next.go) {
        if (!k.busy) void k.lookup();
        return;
      }
      if (k.busy || next.digits === k.digits) return;
      setNote(null);
      setDigits(next.digits);
      k.digits = next.digits;
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  // Kit 3f.1 (owner): the number pasted, from Cmd/Ctrl+V, the field's context menu or a tablet keyboard's
  // suggestion bar: its digits only fill the slots; nothing is looked up until "Devam" (or Enter).
  const tcField = useRef<HTMLInputElement>(null);
  const fill = (text: string) => {
    const k = keysRef.current;
    if (!k.on || k.busy) return;
    const next = tcDigits(text, TC_DIGITS);
    if (next === k.digits) return;
    setNote(null);
    setDigits(next);
    k.digits = next;
  };
  // A paste with nothing focused (Chromium sends it to the page); Safari needs the field, focused below.
  useEffect(() => {
    const onPaste = (e: ClipboardEvent) => {
      if (!keysRef.current.on || (e.target as HTMLElement | null)?.closest?.("input, textarea, [contenteditable]")) return;
      const text = e.clipboardData?.getData("text") ?? "";
      if (!text) return;
      e.preventDefault();
      fill(text);
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, []);
  // With a mouse or a trackpad the field takes the focus (Cmd+V works at once); never on a touch screen,
  // where a focused field would raise the keyboard over the keypad.
  useEffect(() => {
    if (step !== "tc" || halt || typeof window.matchMedia !== "function" || !window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    tcField.current?.focus({ preventScroll: true });
  }, [step, halt]);
  const mine = found?.appointments.find((a) => a.choice_id === choice) ?? null;
  // Kit hotfix 3b: nothing is said or asked on these screens, so she stands still (her pose, breathing; stage.css).
  // Her idle loop (`idle.mp4`) dips her head and winks every 6 s, which read as a nod to nothing at the T.C. number.
  const settings = { clips: false, penSound: false, penVolume: 0, rate: 1 };
  const who = (a: LookupAppointment) => [a.doctor, o.today].filter(Boolean).join(" · ");
  const halted = halt ? haltLines(t, screenLang) : null;
  // One pre-visit per appointment (decision 168): a completed one says so; a reopened one asks to start over.
  const line = halted ? halted.title : step === "tc" ? o.ask : step === "appt2" ? o.pick : completed ? completedLine(t, screenLang) : exists ? o.exists : elsewhere ? t.chat.resume : o.found;
  // #425: the signed lines of these screens are said from their stored clips (`GET /booth/phrase-clips/{key}`,
  // no session yet), where the pod has them: her greeting once audio may play, the others after the touch that
  // led to them. Nothing is said while the number is typed, and a line without a clip here stays text only.
  const noteKey = note === o.notFound ? "notFound" : note === o.invalid ? "invalid" : note === o.expired ? "expired" : note === o.gone ? "gone" : null;
  const sayKey = halted || completed ? null : (noteKey ?? (step === "tc" ? (digits.length === 0 ? "ask" : null) : step === "appt2" ? "pick" : exists ? "exists" : elsewhere ? null : "found"));
  const said = useRef<string | null>(null);
  useEffect(() => {
    if (!sayKey || sayKey === said.current) return;
    said.current = sayKey;
    const a = voicePlayer();
    if (!a || (!a.paused && !isUnlockSound(a))) return;
    a.src = phraseClipUrl(sayKey, screenLang);
    try {
      void (a.play() as Promise<void> | undefined)?.catch(() => undefined);
    } catch {
      // no sound here
    }
  }, [sayKey, screenLang]);
  // Kit 3f.2 (owner): she says these lines as the stage's lines are said: her lip-synced line video with its voice
  // (its clip's key), else the Turkish line's video under this language's voice (C-MOTION's fallback), else the
  // stage's own way (her rest pose with the voice's mouth, finding 6); only while the line's clip sounds. Silent, she stands still (kit hotfix 3b).
  const [voicing, setVoicing] = useState(false);
  useEffect(() => {
    const a = voicePlayer();
    if (!a) return;
    const mine = () => a.currentSrc.includes("/booth/phrase-clips/");
    const on = () => setVoicing(mine());
    const off = () => setVoicing(false);
    a.addEventListener("playing", on);
    for (const e of ["ended", "pause", "error", "emptied"]) a.addEventListener(e, off);
    return () => {
      a.removeEventListener("playing", on);
      for (const e of ["ended", "pause", "error", "emptied"]) a.removeEventListener(e, off);
    };
  }, []);
  const [lineKeys, setLineKeys] = useState<{ say: string; own: string | null; tr: string | null } | null>(null);
  useEffect(() => {
    if (!sayKey) return;
    let live = true;
    const own = (o as unknown as Record<string, string>)[sayKey] ?? "";
    const base = (tr.stage.onboarding as unknown as Record<string, string>)[sayKey] ?? "";
    void Promise.all([phraseClipKey(own, screenLang), phraseClipKey(base, "tr")]).then(([a, b]) => live && setLineKeys({ say: sayKey, own: a, tr: b }));
    return () => {
      live = false;
    };
  }, [sayKey, screenLang, o]);
  const videos = useLineVideos([]);
  const keys = lineKeys && lineKeys.say === sayKey ? lineKeys : null;
  const lip = voicing && keys ? (videos.videoFor("", keyClip(keys.own)) ?? videos.videoFor("", keyClip(keys.tr))) : null;
  const [failed, setFailed] = useState<readonly string[]>([]);
  const speaking = voicing && presentation.mascot.clips_enabled;
  const viva = speaking
    ? frame({ ...initialMascot, want: "speaking", playing: "speaking", lip, failed: [...failed] }, { ...settings, clips: true })
    : frame(initialMascot, settings);
  useEffect(
    () => () => {
      // The session's own voice takes over: nothing of these screens keeps sounding.
      const a = voicePlayer();
      if (a && a.currentSrc.includes("/booth/phrase-clips/")) a.pause();
    },
    [],
  );

  // Kit 3f.2 (tester A, F7): these screens scroll the page itself (.stg, on a tall keypad). A new screen starts
  // at its top, so the T.C. keypad's scroll never carries over and crops her head on "Randevunuz bulundu".
  const page = useRef<HTMLDivElement>(null);
  const screenKey = `${step}:${exists}:${elsewhere}:${halt !== null}:${completed}`;
  useLayoutEffect(() => {
    const el = page.current;
    if (!el) return;
    if (typeof el.scrollTo === "function") el.scrollTo({ top: 0 });
    else el.scrollTop = 0;
  }, [screenKey]);

  return (
    <StageRoot stage="pip" rootRef={page} m={step === "tc" ? "onb" : step} alt={step === "appt"} label={t.stage.call} vars={{ "--dh": `${size.h}px`, "--dkw": `${size.w}px` }} flags={{ voice: voicing ? (lip ? "lips" : "mouth") : undefined }}>
      {({ lens }) => (
        <>
          {presentation.mascot.enabled ? <Mascot className="sg-viva" frame={viva} onFailed={(c) => setFailed((l) => (l.includes(c) ? l : [...l, c]))} /> : null}
          <main className="sg-say" aria-live="polite">
            <div className="sg-say__turn" key={step}>
              <h1 className="sg-line">{line}</h1>
              <div className="sg-content">
                {halted ? (
                  <HaltScreen lines={halted} reference={halt?.reference ?? reference} trace={halt?.trace ?? ""} onHome={home} />
                ) : step === "tc" ? (
                  <>
                    <div className="sg-tc-wrap">
                      <div className="sg-tc" role="img" aria-label={`${o.tc}. ${o.tcProgress(digits.length)}`}>
                        {Array.from({ length: TC_DIGITS }, (_, i) => (
                          <i key={i} className={i < digits.length ? "is-f" : i === digits.length ? "is-c" : ""} />
                        ))}
                      </div>
                      {/* The number's own field over the slots (unseen): typing and paste, never a lookup by itself. */}
                      <input
                        ref={tcField}
                        className="sg-tc-field"
                        data-paste=""
                        aria-label={o.tc}
                        value={digits}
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
                          if (e.key === "Enter") {
                            e.preventDefault();
                            if (!busy) void lookup();
                          }
                        }}
                      />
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
                  </div>
                ) : null}
              </div>
            </div>
          </main>
          <Glass fit lens={lens} variant="tray" className={step === "tc" && !halted ? "sg-dock is-flat" : "sg-dock"} data-d={halted ? "halt" : step === "tc" ? "keypad" : "cta"} onSize={setSize}>
            {/* The lookup's (and the start's) answer stands in the tray, above the keys, where nothing lies over it. Its own class:
                `.sg-note` is her notepad page (scene.css), which drew this line 0 px wide and transparent. */}
            {halted ? (
              <Key kind="pri" grow data-halt-home="" onClick={home}>
                {halted.home}
              </Key>
            ) : null}
            {!halted && (step === "tc" || step === "appt") && (busy || note) ? (
              <p className="sg-tcnote" role={busy ? "status" : "alert"}>
                {busy ? (step === "tc" ? o.looking : o.starting) : note}
              </p>
            ) : null}
            {halted ? null : step === "tc" ? (
              <Keypad
                busy={busy}
                canGo={digits.length === TC_DIGITS}
                onDigit={(d) => {
                  setNote(null);
                  setDigits((v) => (v.length < TC_DIGITS ? v + d : v));
                }}
                onErase={() => setDigits((v) => v.slice(0, -1))}
                onGo={() => void lookup()}
              />
            ) : step === "appt2" ? (
              <Key kind="pri" disabled={!choice} onClick={() => setPicked(true)}>
                {o.go}
              </Key>
            ) : completed ? (
              <Key kind="pri" grow onClick={home}>
                {haltLines(t, screenLang).home}
              </Key>
            ) : exists ? (
              <Key kind="pri" disabled={busy} onClick={() => void confirm("restart")}>
                {o.restart}
              </Key>
            ) : elsewhere ? (
              <Key kind="pri" disabled={busy} onClick={() => void confirm("resume")} data-testid="sg-resume-here">
                {o.go}
              </Key>
            ) : (
              <Key kind="pri" disabled={busy} onClick={() => void confirm(null)}>
                {o.mine}
              </Key>
            )}
          </Glass>
          {step === "appt" && !halted && !completed ? (
            <button type="button" className="sg-alt" onClick={notMine}>
              {exists ? o.keep : o.notMine}
            </button>
          ) : null}
        </>
      )}
    </StageRoot>
  );
}
