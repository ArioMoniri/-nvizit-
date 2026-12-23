"use client";
import { useEffect, useState } from "react";
import { api, type BoothErrorReport } from "@/lib/api";
import { HALT_RETURN_S, type HaltLines } from "./tcErrors";

/** A report that does not get through (no connection) is tried again this often while the screen is up. */
const REPORT_RETRY_MS = 5_000;
const REPORT_TRIES = 5;

/**
 * Owner decision 168: the one calm screen for a failure the patient cannot fix. The title is the page's line
 * (StageOnboarding), then "Lütfen bir görevliye başvurun." and a small "Kod: B-7K3Q" line, the reference code
 * staff find in the admin panel ("Kiosk hataları"). "Başa dön" is the tray's key; after 30 s the booth goes
 * back to the start by itself. No staff call, no code, count, status or English. Viva stays as she is (calm).
 */
export function HaltScreen({ lines, reference, trace, onHome }: { lines: HaltLines; reference: string | null; trace: string; onHome: () => void }) {
  useEffect(() => {
    const id = window.setTimeout(onHome, HALT_RETURN_S * 1000);
    return () => window.clearTimeout(id);
    // One timer per calm screen (a new failure is a new trace).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [trace]);
  return (
    <div className="sg-halt" data-trace={trace}>
      <p className="sg-halt__body">{lines.body}</p>
      {reference ? (
        <p className="sg-halt__code" data-reference={reference}>
          {lines.code(reference)}
        </p>
      ) : null}
    </div>
  );
}

/**
 * The reference code of an error no server answer carried: the booth reports it (`POST /booth/errors`) and
 * shows the code the api gives. Tried again every 5 s while the screen is up (a lost connection may come
 * back); without an answer the code line is simply not shown.
 */
export function useHaltReference(halt: { trace: string; reference: string | null; report: BoothErrorReport | null } | null): string | null {
  const [got, setGot] = useState<{ trace: string; reference: string } | null>(null);
  const trace = halt?.trace ?? null;
  useEffect(() => {
    if (!halt || halt.reference || !halt.report) return;
    const report = halt.report;
    let tries = 0;
    let stop = false;
    let timer: number | undefined;
    const attempt = async () => {
      tries += 1;
      const ref = await api.reportError(report);
      if (stop) return;
      if (ref) setGot({ trace: halt.trace, reference: ref });
      else if (tries < REPORT_TRIES) timer = window.setTimeout(() => void attempt(), REPORT_RETRY_MS);
    };
    void attempt();
    return () => {
      stop = true;
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [trace]);
  return got && got.trace === trace ? got.reference : null;
}
