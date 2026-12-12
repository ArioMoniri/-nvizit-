"use client";
import { dirOf } from "@/i18n";
import { useI18n } from "@/i18n/context";
import type { ListEntry } from "@/lib/schemas";
import { confirmedReply, entryLabel, initialDrafts, type EntryDraft } from "./entries";

/**
 * A yes/no reply that named list entries ("metoklioprit" to "Düzenli kullandığınız bir ilaç var mı?"): the
 * entries as the same glass chips as the list step, an unsure one marked ("Bunu doğru mu duydum?"), the
 * patient's own words marked as such ("Yazdığınız gibi"), then "Evet, bu" / "Hayır, düzelteyim". Nothing is
 * kept until "Evet, bu" (P2); every word shown is catalogue copy, a lexicon name or the patient's own words.
 */
export function ListReplyCard({
  entries,
  onYes,
  onFix,
}: {
  entries: readonly ListEntry[];
  onYes: (drafts: EntryDraft[]) => void;
  onFix: () => void;
}) {
  const { t, lang } = useI18n();
  const m = t.meds;
  const r = t.listReply;
  const drafts = initialDrafts(entries);
  return (
    <div className="chatx-answers chatx-entries chatx-entries--reply" role="group" aria-label={m.list} dir={dirOf(lang)}>
      <ul className="chatx-entries__list">
        {drafts.map((d, i) => {
          const own = !d.entry.name;
          const unsure = !own && d.entry.status !== "ok";
          return (
            <li key={i} className={`chatx-entry chatx-entry--${own ? "unknown" : d.entry.status}`} data-status={own ? "own" : d.entry.status}>
              <p className="chatx-entry__label">
                <bdi dir="auto">{entryLabel(d, t, lang)}</bdi>
              </p>
              {own ? <p className="chatx-entry__ask">{r.ownWords}</p> : unsure ? <p className="chatx-entry__ask">{m.heard}</p> : null}
            </li>
          );
        })}
      </ul>
      <div className="chatx-answers__opts">
        <button type="button" className="pw-chip pw-chip--primary" onClick={() => onYes(confirmedReply(entries))}>
          {entries.length > 1 ? r.yesMany : r.yes}
        </button>
        <button type="button" className="pw-chip pw-chip--quiet" onClick={onFix}>
          {r.fix}
        </button>
      </div>
    </div>
  );
}
