"use client";
import { useState, type KeyboardEvent } from "react";
import { Icon } from "@onvizit/ui";
import { dirOf } from "@/i18n";
import { useI18n } from "@/i18n/context";
import type { ListEntry } from "@/lib/schemas";
import { entryLabel, initialDrafts, pending, recognised, type EntryDraft, type ListKind } from "./entries";
import { MedicineClarify, type ClarifyFetch, type ClarifyOutcome } from "./MedicineClarify";

/**
 * The medicines (allergies, conditions) the booth read from a list answer, as glass squircle chips:
 * "Metformin 1000 mg · günde 2". A matched one shows "Evet" (pre-selected) / "Düzelt" and is kept only on
 * the patient's tap; an unsure one asks "Bunu doğru mu duydum?" with "Evet" / "Düzelt";
 * "Düzelt" opens a field prefilled with what was heard and the lexicon's spellings to tap. A nameless one
 * asks for the name ("Kutunun üstünde yazar") and can be skipped with "Bilmiyorum". With `voice` the first
 * unsure name opens for typing at once (the fixed prompt is said by the conversation, never by a model).
 * "Tamam, devam" sends the list once every chip is settled. A vague condition (revision 14: "kalp", "tiroit")
 * asks "Hangisi?" with the signed specific names to tap; "Bilmiyorum" keeps it as said.
 *
 * Medicine clarification (`clarify`, newer api): a medicine the lexicon did not hit exactly (`entry.clarify`
 * "dig") opens `MedicineClarify` instead (lexicon names to pick, "Ne için kullanıyorsunuz?", a few short
 * questions; "Adını yazayım" goes back to typing); an exact hit ("verify") asks "Ne için kullanıyorsunuz?"
 * after "Evet". A pick that fits is kept as the lexicon name; anything else as the patient's words with
 * what they told ("Bilmiyorum"), never a confirmed medicine.
 *
 * `lean` (ONVIZIT_LEAN_CONFIRM): a recognised entry (`recognised`: an exact, sure hit) is shown already accepted
 * with a quiet "Düzelt", and kept with the one "Tamam, devam"; an exact medicine the clarification verifies goes
 * straight to "Ne için kullanıyorsunuz?" (answering it is the patient's check), with "Düzelt" beside it.
 */
export function EntryChips({
  entries,
  kind,
  voice,
  onDone,
  settled = [],
  clarify,
  lean = false,
}: {
  entries: readonly ListEntry[];
  kind: ListKind;
  voice: boolean;
  onDone: (drafts: EntryDraft[]) => void;
  /** Entries already confirmed on the yes/no question's card: shown settled, not asked again. */
  settled?: readonly EntryDraft[];
  /** The api's clarification steps (medicines only); without it the chips work as before. */
  clarify?: ClarifyFetch;
  /** Fewer confirmation taps (ONVIZIT_LEAN_CONFIRM). */
  lean?: boolean;
}) {
  const { t, lang } = useI18n();
  const m = t.meds;
  const canClarify = Boolean(clarify) && kind === "medicines";
  // Lean: recognised entries start accepted; the indexes are kept so they keep a "Düzelt" until changed.
  const [auto, setAuto] = useState<ReadonlySet<number>>(() => {
    const first = settled.length;
    return new Set(lean ? entries.flatMap((e, k) => (recognised(e, kind) ? [first + k] : [])) : []);
  });
  const [drafts, setDrafts] = useState(() => initialDrafts(entries, settled).map((d, i) => (auto.has(i) ? { ...d, decision: "confirmed" as const } : d)));
  // Chips clarifying now (index → mode); "Adını yazayım" (typing) closes a dig for good. Lean: an exact medicine
  // the api verifies is asked "Ne için kullanıyorsunuz?" at once, without an "Evet" first.
  const [clarifying, setClarifying] = useState<Record<number, "dig" | "verify">>(() =>
    canClarify
      ? Object.fromEntries(
          drafts.flatMap((d, i): [number, "dig" | "verify"][] =>
            d.decision !== null ? [] : d.entry.clarify === "dig" ? [[i, "dig"]] : lean && d.entry.clarify === "verify" ? [[i, "verify"]] : [],
          ),
        )
      : {},
  );
  const firstOpen = drafts.findIndex(
    (d, i) => d.decision === null && d.entry.status === "check" && d.entry.reason !== "vague" && !(i in clarifying),
  );
  const [editing, setEditing] = useState<number | null>(voice && firstOpen >= 0 ? firstOpen : null);
  const [text, setText] = useState(() => (voice && firstOpen >= 0 ? heardOf(drafts[firstOpen]!) : ""));
  const nameLabel = kind === "conditions" ? m.conditionName : m.medicineName;

  const settle = (i: number, decision: EntryDraft["decision"], name: string | null, outcome?: ClarifyOutcome) => {
    setAuto((a) => (a.has(i) ? new Set([...a].filter((k) => k !== i)) : a));
    setDrafts((all) => all.map((d, k) => (k === i ? { ...d, decision, name, ...(outcome ? { clarify: outcome } : {}) } : d)));
    setEditing(null);
    setText("");
  };
  const stopClarify = (i: number) => setClarifying((c) => Object.fromEntries(Object.entries(c).filter(([k]) => Number(k) !== i)));
  const clarified = (i: number, o: ClarifyOutcome) => {
    stopClarify(i);
    const fits = o.outcome === "picked" && o.name;
    settle(i, fits ? (o.mode === "verify" ? "confirmed" : "picked") : "dont_know", fits ? o.name : null, o);
  };
  /** "Evet" on a chip: an exact hit is kept at once, or first checked with "Ne için kullanıyorsunuz?". */
  const yes = (i: number, d: EntryDraft) => {
    if (canClarify && d.entry.clarify === "verify") setClarifying((c) => ({ ...c, [i]: "verify" }));
    else settle(i, "confirmed", d.entry.name);
  };
  const edit = (i: number) => {
    setEditing(i);
    setText(heardOf(drafts[i]!));
  };
  /** "Düzelt" on an entry the booth accepted (lean) or is verifying: open again for the patient's own words. */
  const reopen = (i: number) => {
    stopClarify(i);
    setAuto((a) => new Set([...a].filter((k) => k !== i)));
    setDrafts((all) => all.map((d, k) => (k === i ? { ...d, decision: null, name: d.entry.name } : d)));
    edit(i);
  };
  const save = (i: number, wasUnknown: boolean) => {
    const name = text.trim();
    if (!name) return;
    settle(i, wasUnknown ? "typed" : "corrected", name.slice(0, 120));
  };
  const onKey = (i: number, wasUnknown: boolean) => (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && !e.nativeEvent.isComposing) {
      e.preventDefault();
      save(i, wasUnknown);
    }
  };

  return (
    <div className="chatx-answers chatx-entries" role="group" aria-label={m.list} dir={dirOf(lang)}>
      <ul className="chatx-entries__list">
        {drafts.map((d, i) => {
          const asking = d.decision === null ? clarifying[i] : undefined;
          const unknown = d.entry.status === "unknown" && d.decision === null && !asking;
          // Revision 14: a vague condition ("kalp", "tiroit") asks "Hangisi?" with the signed specific names.
          const vague = kind === "conditions" && d.entry.reason === "vague" && d.entry.status === "check" && d.decision === null && !asking;
          const check = d.entry.status === "check" && d.decision === null && !asking && !vague;
          // A matched name is shown too and kept only on the patient's tap. Kit 3f.2 (tester A, F10): its «Evet»
          // is a plain chip like the unsure one's, never the filled look of a chosen key, since «Tamam, devam»
          // waits for that tap.
          const matched = d.entry.status === "ok" && d.decision === null && !asking;
          const open = editing === i || unknown;
          const state = d.decision === null ? d.entry.status : d.decision === "dont_know" ? "skipped" : "settled";
          return (
            <li key={i} className={`chatx-entry chatx-entry--${state}`} data-status={state}>
              <p className="chatx-entry__label">
                {d.decision !== null && d.decision !== "dont_know" ? <Icon name="check" size={20} /> : null}
                <bdi dir="auto">{d.decision === "dont_know" ? `${entryLabel(d, t, lang)} · ${m.nameUnknown}` : entryLabel(d, t, lang)}</bdi>
              </p>
              {(auto.has(i) && d.decision === "confirmed") || (lean && asking === "verify") ? (
                <div className="chatx-entry__acts">
                  <button type="button" className="pw-chip pw-chip--quiet" onClick={() => reopen(i)}>
                    {m.fix}
                  </button>
                </div>
              ) : null}
              {(check || matched) && !open ? (
                <>
                  {check ? <p className="chatx-entry__ask">{m.heard}</p> : null}
                  <div className="chatx-entry__acts">
                    <button type="button" className="pw-chip" aria-pressed={false} onClick={() => yes(i, d)}>
                      {m.yes}
                    </button>
                    <button type="button" className="pw-chip pw-chip--quiet" onClick={() => edit(i)}>
                      {m.fix}
                    </button>
                  </div>
                </>
              ) : null}
              {vague && !open ? (
                <>
                  <p className="chatx-entry__ask">{m.whichCondition}</p>
                  <div className="chatx-entry__suggest" role="group" aria-label={m.whichCondition}>
                    {d.entry.suggestions.map((s) => (
                      <button key={s} type="button" className="pw-chip" onClick={() => settle(i, "corrected", s)}>
                        <bdi dir="auto">{s}</bdi>
                      </button>
                    ))}
                  </div>
                  <div className="chatx-entry__acts">
                    <button type="button" className="pw-chip pw-chip--quiet" onClick={() => settle(i, "confirmed", d.entry.name)}>
                      {m.dontKnow}
                    </button>
                    <button type="button" className="pw-chip pw-chip--quiet" onClick={() => edit(i)}>
                      {m.fix}
                    </button>
                  </div>
                </>
              ) : null}
              {asking && clarify ? (
                <MedicineClarify
                  entry={d.entry}
                  mode={asking}
                  fetchStep={clarify}
                  onDone={(o) => clarified(i, o)}
                  onType={() => {
                    stopClarify(i);
                    if (asking === "verify") settle(i, "confirmed", d.entry.name);
                    else edit(i);
                  }}
                />
              ) : null}
              {open && !asking ? (
                <div className="chatx-entry__edit">
                  {unknown ? <p className="chatx-entry__ask">{kind === "conditions" ? m.typeCondition : m.typeName}</p> : null}
                  <input
                    className="chatx-entry__input"
                    aria-label={nameLabel}
                    dir="auto"
                    autoFocus={editing === i}
                    value={editing === i ? text : ""}
                    onFocus={() => {
                      if (editing !== i) {
                        setEditing(i);
                        setText(unknown ? "" : heardOf(d));
                      }
                    }}
                    onChange={(e) => {
                      setEditing(i);
                      setText(e.target.value);
                    }}
                    onKeyDown={onKey(i, unknown)}
                    maxLength={120}
                    autoComplete="off"
                    spellCheck={false}
                  />
                  {d.entry.suggestions.length > 0 && !unknown ? (
                    <div className="chatx-entry__suggest" role="group" aria-label={m.suggestions}>
                      {d.entry.suggestions.map((s) => (
                        <button key={s} type="button" className="pw-chip" onClick={() => settle(i, "corrected", s)}>
                          <bdi dir="auto">{s}</bdi>
                        </button>
                      ))}
                    </div>
                  ) : null}
                  <div className="chatx-entry__acts">
                    <button type="button" className="pw-chip pw-chip--primary" disabled={editing !== i || !text.trim()} onClick={() => save(i, unknown)}>
                      {m.save}
                    </button>
                    <button type="button" className="pw-chip pw-chip--quiet" onClick={() => settle(i, "dont_know", null)}>
                      {m.dontKnow}
                    </button>
                  </div>
                </div>
              ) : null}
            </li>
          );
        })}
      </ul>
      <div className="chatx-answers__opts">
        <button type="button" className="pw-chip pw-chip--primary" disabled={pending(drafts)} onClick={() => onDone(drafts)}>
          {m.done}
        </button>
      </div>
    </div>
  );
}

/** What was heard for a name (the field starts with it). */
function heardOf(d: EntryDraft): string {
  return d.entry.heard || d.entry.said;
}
