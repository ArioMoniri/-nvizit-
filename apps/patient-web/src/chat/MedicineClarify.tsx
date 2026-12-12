"use client";
import { useEffect, useRef, useState } from "react";
import { useI18n } from "@/i18n/context";
import type { ClarifyStep, ClarifyTap, ListEntry } from "@/lib/schemas";
import { optionLabel } from "./entries";

/** How a clarification ended, as the chip keeps it (the api recomputes it from `history` with the answer). */
export interface ClarifyOutcome {
  mode: "dig" | "verify";
  history: ClarifyTap[];
  outcome: NonNullable<ClarifyStep["outcome"]>;
  name: string | null;
  ingredient: string | null;
}

export type ClarifyFetch = (entry: ListEntry, mode: "dig" | "verify", history: readonly ClarifyTap[]) => Promise<ClarifyStep>;

const MULTI_ROWS: Record<string, readonly string[]> = { timing: ["when", "food"], appearance: ["shape", "colour"] };

/**
 * Medicine clarification inside a list chip (ONVIZIT_MED_CLARIFY): the api's next step, worded from the signed
 * catalogue only. An options card ("Bunu mu kastettiniz?" / "Bunlardan biri mi?") shows the lexicon's names with
 * "Hiçbiri" and "Bilmiyorum"; a question shows its option codes as chips ("Ne için kullanıyorsunuz?"); the end
 * hands the taps back (`onDone`). Nothing is kept here: the answer carries the taps and the api recomputes them.
 */
export function MedicineClarify({
  entry,
  mode,
  fetchStep,
  onDone,
  onType,
}: {
  entry: ListEntry;
  mode: "dig" | "verify";
  fetchStep: ClarifyFetch;
  onDone: (o: ClarifyOutcome) => void;
  /** "Adını yazayım": back to typing the name (also when the api cannot answer). */
  onType: () => void;
}) {
  const { t } = useI18n();
  const c = t.medClarify;
  const m = t.meds;
  const [history, setHistory] = useState<ClarifyTap[]>([]);
  const [step, setStep] = useState<ClarifyStep | null>(null);
  const [rows, setRows] = useState<Record<string, string[]>>({});
  const [dose, setDose] = useState("");
  const done = useRef(false);

  useEffect(() => {
    let live = true;
    fetchStep(entry, mode, history).then(
      (s) => {
        if (!live) return;
        if (s.kind === "done") {
          if (done.current) return;
          done.current = true;
          const r = s.result;
          onDone({ mode, history, outcome: r?.outcome ?? s.outcome ?? "dont_know", name: r?.name ?? null, ingredient: r?.ingredient ?? null });
          return;
        }
        setStep(s);
        setRows({});
        setDose("");
      },
      () => live && onType(),
    );
    return () => {
      live = false;
    };
    // The step depends only on the taps so far (the entry and mode are fixed for this chip).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [history]);

  if (!step) return <p className="chatx-entry__ask" aria-busy="true">{t.common.loading}</p>;
  const tap = (t: ClarifyTap) => setHistory((h) => [...h, t]);

  if (step.kind === "options") {
    const offered = step.options.map((o) => o.ingredient);
    return (
      <div className="chatx-entry__clarify" data-clarify="options">
        <p className="chatx-entry__ask">{step.options.length === 1 ? c.confirmOne : c.pickOne}</p>
        <div className="chatx-entry__suggest" role="group" aria-label={step.options.length === 1 ? c.confirmOne : c.pickOne}>
          {step.options.map((o) => (
            <button key={o.ingredient} type="button" className="pw-chip" onClick={() => tap({ step: "options", offered, answer: o.ingredient })}>
              <bdi dir="auto">{optionLabel(o)}</bdi>
            </button>
          ))}
        </div>
        <div className="chatx-entry__acts">
          <button type="button" className="pw-chip pw-chip--quiet" onClick={() => tap({ step: "options", offered, answer: "none" })}>
            {c.noneOfThese}
          </button>
          <button type="button" className="pw-chip pw-chip--quiet" onClick={() => tap({ step: "options", offered, answer: "unknown" })}>
            {c.dontKnow}
          </button>
          {mode === "dig" ? (
            <button type="button" className="pw-chip pw-chip--quiet" onClick={onType}>
              {c.typeInstead}
            </button>
          ) : null}
        </div>
      </div>
    );
  }

  const q = step.question!;
  const unknown = () => tap({ step: "question", id: q, answer: "unknown" });
  const label = (row: string, code: string): string => {
    if (row === "when") return m.when[code as keyof typeof m.when] ?? code;
    if (row === "food") return m.food[code as keyof typeof m.food] ?? code;
    const table = (row === "answer" ? c[q as "indication" | "prescriber" | "times" | "duration"] : c[row as "shape" | "colour"]) as Record<string, string>;
    return table[code] ?? code;
  };
  const multi = MULTI_ROWS[q];
  return (
    <div className="chatx-entry__clarify" data-clarify={q}>
      <p className="chatx-entry__ask">{c.questions[q]}</p>
      {q === "dose" ? (
        <input
          className="chatx-entry__input"
          aria-label={c.questions.dose}
          dir="auto"
          value={dose}
          placeholder={c.dosePlaceholder}
          maxLength={40}
          autoComplete="off"
          spellCheck={false}
          onChange={(e) => setDose(e.target.value)}
        />
      ) : multi ? (
        multi.map((row) => (
          <div key={row} className="chatx-entry__suggest" role="group" aria-label={c.rows[row as keyof typeof c.rows]}>
            {(step.choices[row] ?? []).map((code) => {
              const on = (rows[row] ?? []).includes(code);
              const many = row === "when";
              return (
                <button
                  key={code}
                  type="button"
                  className="pw-chip"
                  aria-pressed={on}
                  onClick={() => setRows((r) => ({ ...r, [row]: on ? (r[row] ?? []).filter((x) => x !== code) : many ? [...(r[row] ?? []), code] : [code] }))}
                >
                  {label(row, code)}
                </button>
              );
            })}
          </div>
        ))
      ) : (
        <div className="chatx-entry__suggest" role="group" aria-label={c.questions[q]}>
          {(step.choices.answer ?? []).map((code) => (
            <button key={code} type="button" className="pw-chip" onClick={() => tap({ step: "question", id: q, answer: code })}>
              {label("answer", code)}
            </button>
          ))}
        </div>
      )}
      <div className="chatx-entry__acts">
        {q === "dose" || multi ? (
          <button
            type="button"
            className="pw-chip pw-chip--primary"
            disabled={q === "dose" ? !dose.trim() : !Object.values(rows).some((v) => v.length)}
            onClick={() =>
              tap({
                step: "question",
                id: q,
                answer:
                  q === "dose"
                    ? { text: dose.trim() }
                    : q === "timing"
                      ? { when: rows.when ?? [], food: rows.food?.[0] ?? null }
                      : { shape: rows.shape?.[0] ?? null, colour: rows.colour?.[0] ?? null },
              })
            }
          >
            {c.next}
          </button>
        ) : null}
        <button type="button" className="pw-chip pw-chip--quiet" onClick={unknown}>
          {c.dontKnow}
        </button>
      </div>
    </div>
  );
}
