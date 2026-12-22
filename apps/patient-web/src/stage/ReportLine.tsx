"use client";
import { useEffect, useId, useState } from "react";
import { Button } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import type { ReportCategory } from "@/lib/api";
import { reportLine } from "@/lib/lineTiming";
import { Dialog } from "@/components/Dialog";

const CATEGORIES: ReportCategory[] = ["pronunciation", "question", "media", "other"];
const THANKS_MS = 3200;

/**
 * RB-57: the patient (or staff at the booth) reports a problem with the line just spoken. The interview
 * goes on underneath: nothing is paused or answered; the dialog sends the line's ids and an optional short
 * note (the api de-identifies it), then says a quiet thank-you. `open` is the stage's own control.
 */
export function ReportLine({ open, onClose, speaker }: { open: boolean; onClose: () => void; speaker: "viva" | "vida" | "vela" | null }) {
  const { t } = useI18n();
  const r = t.stage.report;
  const ids = useId();
  const [category, setCategory] = useState<ReportCategory | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<"thanks" | "failed" | null>(null);
  const close = () => {
    setCategory(null);
    setNote("");
    onClose();
  };
  useEffect(() => {
    if (!done) return;
    const id = setTimeout(() => setDone(null), THANKS_MS);
    return () => clearTimeout(id);
  }, [done]);
  const send = async () => {
    if (!category) return;
    setBusy(true);
    const ok = await reportLine(category, note, speaker);
    setBusy(false);
    close();
    setDone(ok ? "thanks" : "failed");
  };
  return (
    <>
      <Dialog open={open} title={r.title} onClose={close} variant="sheet">
        <p className="pw-lead">{r.body}</p>
        <div className="sg-report" role="radiogroup" aria-label={r.title}>
          {CATEGORIES.map((c) => (
            <button key={c} type="button" role="radio" aria-checked={category === c} className={category === c ? "sg-report__opt is-on" : "sg-report__opt"} onClick={() => setCategory(c)}>
              {r[c]}
            </button>
          ))}
        </div>
        <label className="sg-report__note" htmlFor={`${ids}-note`}>
          {r.noteLabel}
        </label>
        <textarea id={`${ids}-note`} className="sg-report__field" maxLength={280} rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
        <div className="ov-btnpair">
          <Button variant="quiet" size="lg" onClick={close}>
            {r.cancel}
          </Button>
          <Button variant="primary" size="lg" disabled={!category} loading={busy} onClick={() => void send()}>
            {r.send}
          </Button>
        </div>
      </Dialog>
      <p className="sg-report__thanks" role="status" data-shown={done ? "" : undefined}>
        {done === "thanks" ? r.thanks : done === "failed" ? r.failed : ""}
      </p>
    </>
  );
}
