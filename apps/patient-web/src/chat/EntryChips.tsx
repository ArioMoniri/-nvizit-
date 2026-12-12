"use client";
import { useState, type KeyboardEvent } from "react";
import { Icon } from "@onvizit/ui";
import { dirOf } from "@/i18n";
import { useI18n } from "@/i18n/context";
import type { ListEntry } from "@/lib/schemas";
import { entryLabel, initialDrafts, pending, type EntryDraft, type ListKind } from "./entries";

/**
 * The medicines (allergies, conditions) the booth read from a list answer, as glass squircle chips:
 * "Metformin 1000 mg · günde 2". A matched one shows "Evet" (pre-selected) / "Düzelt" and is kept only on
 * the patient's tap; an unsure one asks "Bunu doğru mu duydum?" with "Evet" / "Düzelt";
 * "Düzelt" opens a field prefilled with what was heard and the lexicon's spellings to tap. A nameless one
 * asks for the name ("Kutunun üstünde yazar") and can be skipped with "Bilmiyorum". With `voice` the first
 * unsure name opens for typing at once (the fixed prompt is said by the conversation, never by a model).
 * "Tamam, devam" sends the list once every chip is settled.
 */
export function EntryChips({
  entries,
  kind,
  voice,
  onDone,
  settled = [],
}: {
  entries: readonly ListEntry[];
  kind: ListKind;
  voice: boolean;
  onDone: (drafts: EntryDraft[]) => void;
  /** Entries already confirmed on the yes/no question's card: shown settled, not asked again. */
  settled?: readonly EntryDraft[];
}) {
  const { t, lang } = useI18n();
  const m = t.meds;
  const [drafts, setDrafts] = useState(() => initialDrafts(entries, settled));
  const firstOpen = drafts.findIndex((d) => d.decision === null && d.entry.status === "check");
  const [editing, setEditing] = useState<number | null>(voice && firstOpen >= 0 ? firstOpen : null);
  const [text, setText] = useState(() => (voice && firstOpen >= 0 ? heardOf(drafts[firstOpen]!) : ""));
  const nameLabel = kind === "conditions" ? m.conditionName : m.medicineName;

  const settle = (i: number, decision: EntryDraft["decision"], name: string | null) => {
    setDrafts((all) => all.map((d, k) => (k === i ? { ...d, decision, name } : d)));
    setEditing(null);
    setText("");
  };
  const edit = (i: number) => {
    setEditing(i);
    setText(heardOf(drafts[i]!));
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
          const unknown = d.entry.status === "unknown" && d.decision === null;
          const check = d.entry.status === "check" && d.decision === null;
          // A matched name is shown too and kept only on the patient's tap ("Evet" pre-selected).
          const matched = d.entry.status === "ok" && d.decision === null;
          const open = editing === i || unknown;
          const state = d.decision === null ? d.entry.status : d.decision === "dont_know" ? "skipped" : "settled";
          return (
            <li key={i} className={`chatx-entry chatx-entry--${state}`} data-status={state}>
              <p className="chatx-entry__label">
                {d.decision !== null && d.decision !== "dont_know" ? <Icon name="check" size={20} /> : null}
                <bdi dir="auto">{d.decision === "dont_know" ? `${entryLabel(d, t, lang)} · ${m.nameUnknown}` : entryLabel(d, t, lang)}</bdi>
              </p>
              {(check || matched) && !open ? (
                <>
                  {check ? <p className="chatx-entry__ask">{m.heard}</p> : null}
                  <div className="chatx-entry__acts">
                    <button type="button" className={matched ? "pw-chip pw-chip--primary" : "pw-chip"} onClick={() => settle(i, "confirmed", d.entry.name)}>
                      {m.yes}
                    </button>
                    <button type="button" className="pw-chip pw-chip--quiet" onClick={() => edit(i)}>
                      {m.fix}
                    </button>
                  </div>
                </>
              ) : null}
              {open ? (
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
