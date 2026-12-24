"use client";
import { useEffect, useRef, useState } from "react";
import { OrbHalo } from "@onvizit/ui/brand";
import { OrbIntro } from "@/brand/OrbIntro";
import { OrbTcFill } from "@/brand/OrbTcFill";
import { OrbWipe } from "@/brand/OrbWipe";
import { useI18n } from "@/i18n/context";
import { api, ApiError } from "@/lib/api";
import { logBoothEvent } from "@/lib/boothEvents";
import type { Presentation } from "@/lib/presentation";
import type { LookupAppointment, LookupResponse } from "@/lib/schemas";
import { Key, Keypad } from "./Dock";
import { Glass } from "./Glass";
import { tcKey } from "./inputMode";
import { Mascot } from "./Mascot";
import { StageRoot } from "./StageRoot";
import { TcSlots } from "./TcSlots";
import { Tick } from "./icons";
import { frame, initialMascot } from "./mascot";
import { TcNotice } from "./TcNotice";
import { BACK_TO_NUMBER, TC_DIGITS, boothErrorSigned, lookupOutcome, startOutcome, tcChecksumOk, tcState, type TcAction, type TcOutcome, type TcState } from "./tcErrors";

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
 * refused number is kept for a correction for at most a minute. Its digits show as typed in the 11 slots
 * (owner decision 190, as decision 9); a screen reader hears how many are in, and after a refusal its last
 * two digits (the signed line of decision 166).
 * "Evet, benim randevum" calls `onVerified` (the caller starts the session; `restart` once the patient chose
 * to redo a pre-visit already filled). Every refusal is one clear state (stage/tcErrors.ts, TcNotice.tsx);
 * the api's code goes to the booth event log only.
 */
export function StageOnboarding({ presentation, onVerified }: { presentation: Presentation; onVerified: (v: Verified, restart: boolean) => Promise<void> }) {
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
  /** Keys pressed on the keypad (the colourful Ö waits while the patient types). */
  const [keys, setKeys] = useState(0);
  /** Refused numbers so far (the slots shake once for each). */
  const [refused, setRefused] = useState(0);

  const fail = (outcome: TcOutcome, code: string, status: number | null, extra: { n?: number; wait?: number | null } = {}) => {
    const trace = logBoothEvent("tc", code, status);
    const state = tcState(outcome, code, t, extra);
    if (!state.keep) setDigits("");
    setNote({ ...state, trace });
    // A number that is wrong (its length, its check digit, or no appointment for it): the slots shake once.
    if (outcome === "short" || outcome === "checksum" || outcome === "notFound") setRefused((n) => n + 1);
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
  // The T.C. number from a physical keyboard too (pod report, kit 3c): digits, Backspace, Enter.
  const keysRef = useRef({ on: false, digits, busy, lookup });
  useEffect(() => {
    keysRef.current = { on: step === "tc", digits, busy, lookup };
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
      // A physical key holds the colourful Ö back too, as a tap on the keypad does.
      setKeys((n) => n + 1);
      setDigits(next.digits);
      k.digits = next.digits;
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const mine = found?.appointments.find((a) => a.choice_id === choice) ?? null;
  // Nothing is said or asked on these screens, so she stands still (her pose, breathing; stage.css). Her idle
  // loop (`idle.mp4`) dips her head and winks every 6 s, which read as a nod to nothing at the T.C. number.
  const settings = { clips: false, penSound: false, penVolume: 0, rate: 1 };
  const who = (a: LookupAppointment) => [a.doctor, o.today].filter(Boolean).join(" · ");
  const child = mine?.age_years != null && mine.age_years < ADULT_AGE;
  const ce = t.boothErrors.tc;
  const line = step === "tc" ? o.ask : step === "appt2" ? o.pick : exists ? o.exists : child ? ce.childFound : o.found;
  // After a refusal the kept number stays in its slots; a screen reader is told its last two digits.
  const shown = !!note?.keep && digits.length === TC_DIGITS;
  const keypad = {
    busy,
    canGo: digits.length > 0,
    onDigit: (d: string) => {
      setNote(null);
      setKeys((k) => k + 1);
      setDigits((v) => (v.length < TC_DIGITS ? v + d : v));
    },
    onErase: () => {
      setNote(null);
      setKeys((k) => k + 1);
      setDigits((v) => v.slice(0, -1));
    },
    onGo: () => void lookup(),
  };

  return (
    <StageRoot stage="pip" m={step === "tc" ? "onb" : step} alt={step === "appt"} label={t.stage.call} vars={{ "--dh": `${size.h}px`, "--dkw": `${size.w}px` }}>
      {({ lens }) => (
        <>
          {presentation.mascot.enabled ? <Mascot className="sg-viva" frame={frame(initialMascot, settings)} /> : null}
          {/* Owner decision 156: the welcome orb and the orb wipe between these pages. */}
          <OrbIntro greeting={o.welcome} />
          <OrbWipe step={step} content=".sg-say__turn" />
          {/* The colourful Ö fills now and then on the T.C. screen only (never during the pre-visit). */}
          {step === "tc" ? <OrbTcFill keys={keys} notice={!!note} busy={busy} /> : null}
          <main className="sg-say" aria-live="polite">
            <div className="sg-say__turn" key={step}>
              <h1 className="sg-line">{line}</h1>
              <div className="sg-content">
                {step === "tc" ? (
                  <>
                    <TcSlots digits={digits} length={TC_DIGITS} label={`${o.tc}. ${o.tcProgress(digits.length)}${shown && boothErrorSigned("tc.masked") ? `. ${ce.masked(digits[9]!, digits[10]!)}` : ""}`} shake={refused} />
                    {/* The lookup in progress is said right under the slots, in a line kept for it (nothing moves). */}
                    <div className="sg-tcnote-slot">
                      {busy ? (
                        <p className="sg-tcwait" role="status">
                          {o.looking}
                        </p>
                      ) : null}
                    </div>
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
              <Keypad {...keypad} />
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
          <OrbHalo className="ob-halo--dock" hollow={false} shape="panel" />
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
