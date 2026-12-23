"use client";
import { useEffect, useRef, useState } from "react";
import { OrbHalo } from "@onvizit/ui/brand";
import { OrbIntro } from "@/brand/OrbIntro";
import { OrbWipe } from "@/brand/OrbWipe";
import { useI18n } from "@/i18n/context";
import { api, ApiError } from "@/lib/api";
import { logBoothEvent } from "@/lib/boothEvents";
import type { Presentation } from "@/lib/presentation";
import type { LanguageInfo, LookupAppointment, LookupResponse } from "@/lib/schemas";
import { LanguageSelect } from "@/components/Shell";
import { Key, Keypad } from "./Dock";
import { Glass } from "./Glass";
import { Mascot } from "./Mascot";
import { StageRoot } from "./StageRoot";
import { Tick } from "./icons";
import { frame, initialMascot } from "./mascot";
import { TcNotice } from "./TcNotice";
import { BACK_TO_NUMBER, TC_DIGITS, boothErrorSigned, lookupOutcome, maskTc, startOutcome, tcChecksumOk, tcState, type TcAction, type TcOutcome, type TcState } from "./tcErrors";

/** A failed lookup keeps the typed digits for a correction this long, then the screen forgets them. */
const KEEP_MS = 60_000;
/** Under this age the appointment is a child's: the verification screen speaks to the parent. */
const ADULT_AGE = 18;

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
 * the api's code goes to the booth event log only.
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
  const { t } = useI18n();
  const o = t.stage.onboarding;
  const [digits, setDigits] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<(TcState & { trace: string }) | null>(null);
  const [found, setFound] = useState<LookupResponse | null>(null);
  const [choice, setChoice] = useState<string | null>(null);
  const [picked, setPicked] = useState(false);
  const [exists, setExists] = useState(false);
  const [size, setSize] = useState({ h: 0, w: 0 });

  const fail = (outcome: TcOutcome, code: string, status: number | null, extra: { n?: number; wait?: number | null } = {}) => {
    const trace = logBoothEvent("tc", code, status);
    const state = tcState(outcome, code, t, extra);
    if (!state.keep) setDigits("");
    setNote({ ...state, trace });
  };
  const lookup = async () => {
    if (busy || digits.length === 0) return;
    // Checked here first: a wrong length or check digit is said at once and costs no lookup.
    if (digits.length !== TC_DIGITS) return fail("short", "tc_short", null, { n: digits.length });
    if (!tcChecksumOk(digits)) return fail("checksum", "tc_checksum", null);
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
      fail(outcome, code, status, { wait: e instanceof ApiError ? e.retryAfter : null });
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
      const { outcome, code, status } = startOutcome(e);
      if (outcome === "exists") setExists(true);
      else {
        if (BACK_TO_NUMBER.has(outcome)) back();
        fail(outcome, code, status);
      }
    } finally {
      setBusy(false);
    }
  };

  const step = !found ? "tc" : picked ? "appt" : "appt2";
  const mine = found?.appointments.find((a) => a.choice_id === choice) ?? null;
  // Nothing is said or asked on these screens, so she stands still (her pose, breathing; stage.css). Her idle
  // loop (`idle.mp4`) dips her head and winks every 6 s, which read as a nod to nothing at the T.C. number.
  const settings = { clips: false, penSound: false, penVolume: 0, rate: 1 };
  const who = (a: LookupAppointment) => [a.doctor, o.today].filter(Boolean).join(" · ");
  const child = mine?.age_years != null && mine.age_years < ADULT_AGE;
  const ce = t.boothErrors.tc;
  const line = step === "tc" ? o.ask : step === "appt2" ? o.pick : exists ? o.exists : child ? ce.childFound : o.found;
  // After a refusal the kept number shows its last two digits, so the patient can tell it is theirs.
  const shown = note?.keep && digits.length === TC_DIGITS ? maskTc(digits) : null;

  return (
    <StageRoot stage="pip" m={step === "tc" ? "onb" : step} alt={step === "appt"} label={t.stage.call} vars={{ "--dh": `${size.h}px`, "--dkw": `${size.w}px` }}>
      {({ lens }) => (
        <>
          {presentation.mascot.enabled ? <Mascot className="sg-viva" frame={frame(initialMascot, settings)} /> : null}
          {/* Owner decision 156: the welcome orb and the orb wipe between these pages. */}
          <OrbIntro greeting={o.welcome} />
          <OrbWipe step={step} content=".sg-say__turn" />
          <main className="sg-say" aria-live="polite">
            <div className="sg-say__turn" key={step}>
              <h1 className="sg-line">{line}</h1>
              <div className="sg-content">
                {step === "tc" ? (
                  <>
                    <div className="sg-tc" role="img" data-masked={shown ? "" : undefined} aria-label={`${o.tc}. ${o.tcProgress(digits.length)}${shown && boothErrorSigned("tc.masked") ? `. ${ce.masked(digits[9]!, digits[10]!)}` : ""}`}>
                      {Array.from({ length: TC_DIGITS }, (_, i) => (
                        <i key={i} className={i < digits.length ? (shown && i >= TC_DIGITS - 2 ? "is-d" : "is-f") : i === digits.length ? "is-c" : ""}>
                          {shown && i >= TC_DIGITS - 2 ? shown[i] : null}
                        </i>
                      ))}
                    </div>
                    {busy ? <p className="sg-tcwait" role="status">{o.looking}</p> : null}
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
          <Glass fit lens={lens} variant="tray" className={step === "tc" && !note ? "sg-dock is-flat" : "sg-dock"} data-d={note ? "notice" : step === "tc" ? "keypad" : "cta"} onSize={setSize}>
            {note ? (
              <TcNotice key={note.trace} state={note} trace={note.trace} onAction={act} />
            ) : step === "tc" ? (
              <Keypad
                busy={busy}
                canGo={digits.length > 0}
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
          <OrbHalo className="ob-halo--dock" hollow={false} />
          {step === "appt" ? (
            <button type="button" className="sg-alt" onClick={notMine}>
              {exists ? o.keep : child ? ce.childNotMine : o.notMine}
            </button>
          ) : null}
        </>
      )}
    </StageRoot>
  );
}
