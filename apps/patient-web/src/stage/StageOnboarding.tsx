"use client";
import { useState } from "react";
import { useI18n } from "@/i18n/context";
import { api, ApiError } from "@/lib/api";
import type { Presentation } from "@/lib/presentation";
import type { LookupAppointment, LookupResponse } from "@/lib/schemas";
import { Key, Keypad } from "./Dock";
import { Glass } from "./Glass";
import { Mascot } from "./Mascot";
import { StageRoot } from "./StageRoot";
import { Tick } from "./icons";
import { frame, initialMascot } from "./mascot";

const TC_DIGITS = 11;

export interface Verified {
  lookupId: string;
  appointment: LookupAppointment;
}

/**
 * The first screens of the on-prem booth (owner decisions 9, 15, 18): the T.C. number on a keypad, the
 * day's appointment(s) from `POST /booth/lookup`, and the verification screen that shows who the
 * appointment is for. "Benim değil" deletes the lookup (`…/reject`) and returns to the number. The number
 * lives only in this component's state until it is sent, and is cleared the moment the answer arrives.
 * What happens after "Evet, benim randevum" belongs to the caller (`onVerified`).
 */
export function StageOnboarding({ presentation, onVerified }: { presentation: Presentation; onVerified: (v: Verified) => void }) {
  const { t } = useI18n();
  const o = t.stage.onboarding;
  const [digits, setDigits] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [found, setFound] = useState<LookupResponse | null>(null);
  const [choice, setChoice] = useState<string | null>(null);
  const [picked, setPicked] = useState(false);
  const [size, setSize] = useState({ h: 0, w: 0 });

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
  const notMine = () => {
    if (found) void api.lookupReject(found.lookup_id);
    setFound(null);
    setChoice(null);
    setPicked(false);
  };

  const step = !found ? "tc" : picked ? "appt" : "appt2";
  const mine = found?.appointments.find((a) => a.choice_id === choice) ?? null;
  const settings = { clips: presentation.mascot.clips_enabled, penSound: false, penVolume: 0, rate: 1 };
  const who = (a: LookupAppointment) => [a.doctor, o.today].filter(Boolean).join(" · ");
  const line = step === "tc" ? o.ask : step === "appt2" ? o.pick : o.found;

  return (
    <StageRoot stage="pip" m={step === "tc" ? "onb" : step} alt={step === "appt"} label={t.stage.call} vars={{ "--dh": `${size.h}px`, "--dkw": `${size.w}px` }}>
      {({ lens }) => (
        <>
          {presentation.mascot.enabled ? <Mascot className="sg-viva" frame={frame(initialMascot, settings)} /> : null}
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
          <Glass fit lens={lens} variant="tray" className={step === "tc" ? "sg-dock is-flat" : "sg-dock"} data-d={step === "tc" ? "keypad" : "cta"} onSize={setSize}>
            {step === "tc" ? (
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
            ) : (
              <Key kind="pri" onClick={() => found && mine && onVerified({ lookupId: found.lookup_id, appointment: mine })}>
                {o.mine}
              </Key>
            )}
          </Glass>
          {step === "appt" ? (
            <button type="button" className="sg-alt" onClick={notMine}>
              {o.notMine}
            </button>
          ) : null}
        </>
      )}
    </StageRoot>
  );
}
