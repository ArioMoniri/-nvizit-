"use client";
import { useEffect, useId, useRef, useState, useSyncExternalStore } from "react";
import { Drawer, Icon, usePrefersReducedMotion } from "@onvizit/ui";
import type { Dict, Lang } from "@/i18n";
import { useI18n } from "@/i18n/context";
import { fmtNumber } from "@/i18n/format";
import type { Collected, CollectedEntry, CollectedItem, CollectedSection } from "@/lib/schemas";
import { displayName, freqLabel } from "./entries";

/**
 * "Topladığımız bilgiler": what the booth has written down so far, beside the conversation. Display only:
 * every word is a signed pack label, a value as the summary renders it, or fixed app text; it never shows
 * triage, red-flag logic or staff data (the api sends none), and it never takes focus or speaks on its own.
 *
 * Wide kiosk screens get a persistent glass side panel; narrow ones a summary pill ("5/12 tamamlandı")
 * that opens the same list in a bottom sheet. A row that turns `done` draws its check once and settles
 * (no motion under reduced motion); new completions are announced politely, debounced, and held while
 * the booth is speaking so the voice turn is never interrupted.
 *
 * The list follows the interview: every new session state brings a new panel (story turn, answer, check).
 * For one state the api marks what the patient's latest turn changed: a row another answer covers or that
 * left the plan is `not_needed` (struck through, held, then collapsed), a row the patient's words opened is
 * `added` (a short tint and slide-in), a corrected answer shows its old value struck through. Other rows the
 * plan gains fade in; a row the question budget drops just fades out (never explained). Each open section
 * shows the next UPCOMING_SHOWN rows in the asking order, the rest behind "+N daha". No motion under reduced
 * motion; nothing takes focus; the same polite announcement names what was added or is no longer needed.
 */

/** Kiosk width from which the panel sits beside the chat (below it: pill + bottom sheet). */
export const WIDE_QUERY = "(min-width: 1100px)";
/** Completions within this window are announced together, once. */
export const ANNOUNCE_DEBOUNCE_MS = 1200;
/** How long a fresh row keeps its "just completed" class (the draw-in + settle). */
export const FRESH_MS = 1400;
/** How long a row that joined or left the list keeps its fade (a left row is then gone). */
export const CHANGE_MS = 600;
/** Upcoming rows shown per open section (in the asking order); the rest behind "+N daha". */
export const UPCOMING_SHOWN = 3;

/** Returns the reopen action for a row ("Düzelt"), or null when the item can only be read here. */
export type FixFor = (item: CollectedItem) => (() => void) | null;

function subscribeWide(onChange: () => void) {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return () => undefined;
  const mq = window.matchMedia(WIDE_QUERY);
  mq.addEventListener?.("change", onChange);
  return () => mq.removeEventListener?.("change", onChange);
}
const wideNow = () => typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia(WIDE_QUERY).matches;

/** True on wide kiosk screens (side panel); false on narrow ones and on the server. */
export function useWide(): boolean {
  return useSyncExternalStore(subscribeWide, wideNow, () => false);
}

/** "Aspirin 100 mg · günde 1" (a structured medicine from the medicine-capture api), in the session language. */
export function entryText(e: CollectedEntry, t: Dict, lang: Lang): string {
  const dose =
    typeof e.dose === "number" ? `${fmtNumber(e.dose, lang)}${e.unit ? ` ${t.meds.units[e.unit]}` : ""}` : (e.dose ?? "");
  const freq = typeof e.frequency === "string" ? e.frequency : freqLabel(e.frequency, t, lang);
  return [[displayName(e.name, lang), dose].filter((s) => s && s.trim()).join(" "), freq]
    .filter((s): s is string => !!s && !!s.trim())
    .join(" · ");
}

const items = (c: Collected) => c.sections.flatMap((s) => s.items);

/** Item ids that became `done` between two panels (first render: none). */
export function newlyDone(before: Collected | null, after: Collected): CollectedItem[] {
  if (!before) return [];
  const was = new Map(items(before).map((i) => [i.item_id, i.status]));
  return items(after).filter((i) => i.status === "done" && was.get(i.item_id) !== "done");
}

/** A row that left the list: its section and place, kept for the fade-out. */
export type LeftRow = { section_id: string; index: number; item: CollectedItem };

/**
 * Rows that joined the list (not already done: those are completions) and rows that left it between two
 * panels (first render: none). The plan grows when the story or an answer opens questions and shrinks when
 * another answer covers them.
 */
export function listChanges(
  before: Collected | null,
  after: Collected,
): { added: CollectedItem[]; removed: LeftRow[]; struck: CollectedItem[] } {
  if (!before) return { added: [], removed: [], struck: [] };
  const was = new Map(items(before).map((i) => [i.item_id, i.status]));
  const now = new Set(items(after).map((i) => i.item_id));
  const added = items(after).filter((i) => !was.has(i.item_id) && i.status !== "done" && i.status !== "not_needed");
  // A struck row already said goodbye (struck, held, collapsed): it leaves without a second fade.
  const removed = before.sections.flatMap((s) =>
    s.items.flatMap((item, index) =>
      now.has(item.item_id) || item.status === "not_needed" ? [] : [{ section_id: s.section_id, index, item }],
    ),
  );
  const struck = items(after).filter((i) => i.status === "not_needed" && was.get(i.item_id) !== "not_needed");
  return { added, removed, struck };
}

export function CollectedPanel({ collected, fixFor, quiet = false }: { collected: Collected; fixFor?: FixFor; quiet?: boolean }) {
  const wide = useWide();
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const reduced = usePrefersReducedMotion();
  const fresh = useFresh(collected, reduced);
  const motion = useListMotion(collected, reduced);
  const announcement = useAnnouncement(collected, quiet, {
    done: t.collected.announce,
    added: t.collectedLive.announceAdded,
    removed: t.collectedLive.announceNotNeeded,
  });
  const { done, total } = collected.progress;
  const live = (
    <div className="pw-sr-only" role="status" aria-live="polite" aria-atomic="true">
      {announcement}
    </div>
  );
  if (wide) {
    return (
      <aside className="cp-panel glass-chrome" aria-labelledby="cp-title" data-layout="side">
        <PanelHead done={done} total={total} />
        <CollectedList collected={collected} fresh={fresh} motion={motion} fixFor={fixFor} />
        {live}
      </aside>
    );
  }
  return (
    <>
      <button type="button" className="cp-pill glass-pill glass-interactive" aria-haspopup="dialog" aria-expanded={open} aria-label={`${t.collected.open}, ${t.collected.progress(done, total)}`} onClick={() => setOpen(true)}>
        <ProgressRing done={done} total={total} />
        <span className="cp-pill__text">{t.collected.progress(done, total)}</span>
        <Icon name="chevron-down" size={20} />
      </button>
      {live}
      <Drawer open={open} onClose={() => setOpen(false)} side="bottom" title={t.collected.title} description={t.collected.progress(done, total)} closeLabel={t.collected.close} className="cp-sheet">
        <CollectedList
          collected={collected}
          fresh={fresh}
          motion={motion}
          fixFor={
            fixFor &&
            ((item) => {
              const fix = fixFor(item);
              return fix
                ? () => {
                    setOpen(false);
                    fix();
                  }
                : null;
            })
          }
        />
      </Drawer>
    </>
  );
}

function PanelHead({ done, total }: { done: number; total: number }) {
  const { t } = useI18n();
  return (
    <header className="cp-head">
      <ProgressRing done={done} total={total} />
      <div className="cp-head__text">
        <h2 id="cp-title" className="cp-head__title">
          {t.collected.title}
        </h2>
        <p className="cp-head__count">{t.collected.progress(done, total)}</p>
      </div>
    </header>
  );
}

/** A small Health-style ring: the share of relevant items done. Decorative (the text says it). */
function ProgressRing({ done, total }: { done: number; total: number }) {
  const share = total > 0 ? Math.min(1, done / total) : 0;
  return (
    <svg className="cp-ring" width={34} height={34} viewBox="0 0 36 36" aria-hidden="true" focusable="false">
      <circle className="cp-ring__track" cx="18" cy="18" r="15" fill="none" strokeWidth="4" />
      <circle className="cp-ring__fill" cx="18" cy="18" r="15" fill="none" strokeWidth="4" pathLength={1} strokeDasharray="1" strokeDashoffset={1 - share} strokeLinecap="round" />
    </svg>
  );
}

/** Rows fading in (joined the list) and out (left it); both empty under reduced motion. */
export type ListMotion = { entered: ReadonlySet<string>; left: readonly LeftRow[] };
const STILL: ListMotion = { entered: new Set(), left: [] };

export function CollectedList({ collected, fresh, motion = STILL, fixFor }: { collected: Collected; fresh: ReadonlySet<string>; motion?: ListMotion; fixFor?: FixFor }) {
  const { t } = useI18n();
  if (collected.sections.length === 0) return <p className="cp-empty">{t.collected.empty}</p>;
  return (
    <div className="cp-sections">
      {collected.sections.map((s) => (
        <Section key={s.section_id} section={s} fresh={fresh} motion={motion} fixFor={fixFor} />
      ))}
    </div>
  );
}

/** The section's rows with the rows that just left it back at their old places (fading out, aria-hidden). */
function withLeft(section: CollectedSection, left: readonly LeftRow[]): { item: CollectedItem; gone: boolean }[] {
  const rows = section.items.map((item) => ({ item, gone: false }));
  for (const l of left) {
    if (l.section_id !== section.section_id) continue;
    rows.splice(Math.min(l.index, rows.length), 0, { item: l.item, gone: true });
  }
  return rows;
}

/**
 * The section's rows as shown: every row but the upcoming ones in pack order, then the upcoming rows in the
 * asking order (`rank`), the first UPCOMING_SHOWN of them unless `all`; `more` is how many are folded.
 */
export function visibleRows(section: CollectedSection, all: boolean): { rows: CollectedItem[]; more: number } {
  const fixed = section.items.filter((i) => i.status !== "upcoming");
  const next = section.items
    .map((item, n) => ({ item, n }))
    .filter(({ item }) => item.status === "upcoming")
    .sort((a, b) => (a.item.rank ?? Number.MAX_SAFE_INTEGER) - (b.item.rank ?? Number.MAX_SAFE_INTEGER) || a.n - b.n)
    .map(({ item }) => item);
  const shown = all ? next : next.slice(0, UPCOMING_SHOWN);
  return { rows: [...fixed, ...shown], more: next.length - shown.length };
}

function Section({ section, fresh, motion, fixFor }: { section: CollectedSection; fresh: ReadonlySet<string>; motion: ListMotion; fixFor?: FixFor }) {
  const { t } = useI18n();
  const id = useId();
  const [all, setAll] = useState(false);
  const { rows, more } = visibleRows(section, all);
  // Open while something in it is collected or asked; a section that is all "sırada" starts folded.
  const busy = section.items.some((i) => i.status !== "upcoming");
  const [override, setOverride] = useState<boolean | null>(null);
  const open = override ?? busy;
  const { done, total } = section.progress;
  const complete = total > 0 && done === total;
  return (
    <section className="cp-section" data-complete={complete || undefined}>
      <h3 className="cp-section__head">
        <button type="button" className="cp-section__toggle" aria-expanded={open} aria-controls={id} onClick={() => setOverride(!open)}>
          <span className="cp-section__title">{section.title_tr}</span>
          <span className="cp-section__count">{`${done}/${total}`}</span>
          <Icon name="chevron-down" size={20} className="cp-section__chev" />
        </button>
      </h3>
      <ul id={id} className="cp-items" hidden={!open}>
        {withLeft({ ...section, items: rows }, motion.left).map(({ item, gone }) =>
          gone ? (
            <LeftRowView key={`left:${item.item_id}`} item={item} />
          ) : (
            <Row key={item.item_id} item={item} fresh={fresh.has(item.item_id)} entered={motion.entered.has(item.item_id)} fixFor={fixFor} />
          ),
        )}
        {more > 0 || all ? (
          <li className="cp-more">
            <button type="button" className="cp-more__toggle pw-chip pw-chip--quiet" aria-expanded={all} onClick={() => setAll(!all)}>
              {all ? t.collectedLive.fewer : t.collectedLive.more(more)}
            </button>
          </li>
        ) : null}
      </ul>
    </section>
  );
}

/** A row that just left the list, fading out; hidden from assistive tech (the announcement says it). */
function LeftRowView({ item }: { item: CollectedItem }) {
  return (
    <li className="cp-row cp-row--leave" data-status={item.status} aria-hidden="true">
      <div className="cp-row__main">
        <Glyph status={item.status} />
        <span className="cp-row__text">
          <span className="cp-row__label">{item.label_tr}</span>
        </span>
      </div>
    </li>
  );
}

function Row({ item, fresh, entered = false, fixFor }: { item: CollectedItem; fresh: boolean; entered?: boolean; fixFor?: FixFor }) {
  const { t, lang } = useI18n();
  const detailId = useId();
  const [expanded, setExpanded] = useState(false);
  const tappable = item.status === "done" || item.status === "to_check";
  const chips = item.entries?.length ? item.entries.map((e) => entryText(e, t, lang)) : item.chips;
  const fix = expanded && tappable && fixFor ? fixFor(item) : null;
  const live = t.collectedLive;
  const struck = item.status === "not_needed";
  const statusText = item.status === "not_needed" ? live.notNeeded : t.collected.status[item.status];
  const cls = [
    "cp-row",
    fresh ? "cp-row--fresh" : "",
    entered && !item.added ? "cp-row--enter" : "",
    item.added ? "cp-row--added" : "",
    struck ? "cp-row--struck" : "",
  ]
    .filter(Boolean)
    .join(" ");
  // The line under a struck or added row: fixed app text and signed labels only.
  const note = struck
    ? item.reason === "covered_by" && item.by_label
      ? `${live.notNeeded} · ${live.coveredBy(item.by_label)}`
      : live.notNeeded
    : item.added
      ? live.addedBecause
      : null;
  const body = (
    <>
      <Glyph status={item.status} />
      <span className="cp-row__text">
        <span className="cp-row__label">{item.label_tr}</span>
        {item.previous_value_tr && item.status === "done" ? (
          <span className="cp-row__old">
            <span className="pw-sr-only">{`${live.previous}: `}</span>
            <s>{item.previous_value_tr}</s>
          </span>
        ) : null}
        {chips.length ? (
          <span className="cp-chips">
            {chips.map((c, i) => (
              <span key={i} className="cp-chip">
                {c}
              </span>
            ))}
          </span>
        ) : item.value_tr ? (
          <span className="cp-row__value" data-clamp={expanded ? undefined : ""}>
            {item.value_tr}
          </span>
        ) : null}
        {note ? (
          <span className="cp-row__status cp-row__note-line">{note}</span>
        ) : item.status === "done" ? (
          <span className="pw-sr-only">{statusText}</span>
        ) : (
          <span className="cp-row__status">{statusText}</span>
        )}
      </span>
    </>
  );
  return (
    <li className={cls} data-status={item.status}>
      {tappable ? (
        <button type="button" className="cp-row__main" aria-expanded={expanded} aria-controls={detailId} onClick={() => setExpanded(!expanded)}>
          {body}
        </button>
      ) : (
        <div className="cp-row__main" aria-current={item.status === "asking" ? "step" : undefined}>
          {body}
        </div>
      )}
      {tappable ? (
        <div id={detailId} className="cp-row__detail" hidden={!expanded}>
          {fix ? (
            <button type="button" className="cp-fix pw-chip pw-chip--quiet" aria-label={t.collected.fixLabel(item.label_tr)} onClick={fix}>
              {t.collected.fix}
            </button>
          ) : item.status === "done" ? (
            <span className="cp-row__note">{t.collected.readOnly}</span>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

/** Filled check (done; draws in when fresh), hollow ring (to check), pulsing dot (asking), faint dot. */
function Glyph({ status }: { status: CollectedItem["status"] }) {
  if (status === "done") {
    return (
      <svg className="cp-glyph cp-glyph--done" width={24} height={24} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
        <circle className="cp-glyph__disc" cx="12" cy="12" r="11" />
        <path className="cp-glyph__tick" d="M7 12.4l3.3 3.3L17.2 8.6" fill="none" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" pathLength={1} />
      </svg>
    );
  }
  return <span className={`cp-glyph cp-glyph--${status}`} aria-hidden="true" />;
}

/** Items that just became done, for the draw-in; empty under reduced motion. Cleared after FRESH_MS. */
function useFresh(collected: Collected, reduced: boolean): ReadonlySet<string> {
  const [fresh, setFresh] = useState<ReadonlySet<string>>(() => new Set());
  const [prev, setPrev] = useState<Collected | null>(null);
  if (prev !== collected) {
    setPrev(collected);
    const ids = newlyDone(prev, collected).map((i) => i.item_id);
    if (!reduced && ids.length) setFresh(new Set(ids));
  }
  useEffect(() => {
    if (fresh.size === 0) return;
    const id = window.setTimeout(() => setFresh(new Set()), FRESH_MS);
    return () => window.clearTimeout(id);
  }, [fresh]);
  return fresh;
}

/** Rows that joined or left the list, for the fade in / out; none under reduced motion. Cleared after CHANGE_MS. */
function useListMotion(collected: Collected, reduced: boolean): ListMotion {
  const [motion, setMotion] = useState<ListMotion>(STILL);
  const [prev, setPrev] = useState<Collected | null>(null);
  if (prev !== collected) {
    setPrev(collected);
    const { added, removed } = listChanges(prev, collected);
    if (!reduced && (added.length || removed.length)) setMotion({ entered: new Set(added.map((i) => i.item_id)), left: removed });
    else if (motion !== STILL) setMotion(STILL);
  }
  useEffect(() => {
    if (motion === STILL) return;
    const id = window.setTimeout(() => setMotion(STILL), CHANGE_MS);
    return () => window.clearTimeout(id);
  }, [motion]);
  return motion;
}

type Said = { done: string[]; added: string[]; removed: string[] };
const nothingSaid = (): Said => ({ done: [], added: [], removed: [] });
const gather = (into: string[], labels: string[]) => [...into, ...labels.filter((l, i) => !into.includes(l) && labels.indexOf(l) === i)];

/**
 * The polite announcement of what changed: completions, then rows added to and taken off the list, each
 * gathered for ANNOUNCE_DEBOUNCE_MS, then said once; held while `quiet` (the booth is speaking) so it never
 * talks over the voice turn.
 */
function useAnnouncement(
  collected: Collected,
  quiet: boolean,
  words: { done: (labels: string) => string; added: (labels: string) => string; removed: (labels: string) => string },
): string {
  const [text, setText] = useState("");
  const pending = useRef<Said>(nothingSaid());
  const last = useRef<Collected | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const fresh = newlyDone(last.current, collected);
    const { added, struck } = listChanges(last.current, collected);
    last.current = collected;
    if (fresh.length || added.length || struck.length) {
      const p = pending.current;
      const joined = added.map((i) => i.label_tr);
      const gone = struck.map((i) => i.label_tr);
      pending.current = {
        done: gather(p.done, fresh.map((i) => i.label_tr)),
        // A row added then taken off (or the reverse) before it was said is not said at all.
        added: gather(
          p.added.filter((l) => !gone.includes(l)),
          joined.filter((l) => !p.removed.includes(l)),
        ),
        removed: gather(
          p.removed.filter((l) => !joined.includes(l)),
          gone.filter((l) => !p.added.includes(l)),
        ),
      };
      setTick((n) => n + 1);
    }
  }, [collected]);
  const wordsRef = useRef(words);
  useEffect(() => {
    wordsRef.current = words;
  });
  useEffect(() => {
    const p = pending.current;
    if (quiet || !(p.done.length || p.added.length || p.removed.length)) return;
    const id = window.setTimeout(() => {
      const w = wordsRef.current;
      const parts = [
        p.done.length ? w.done(p.done.join(", ")) : "",
        p.added.length ? w.added(p.added.join(", ")) : "",
        p.removed.length ? w.removed(p.removed.join(", ")) : "",
      ].filter(Boolean);
      setText(parts.join(". "));
      pending.current = nothingSaid();
    }, ANNOUNCE_DEBOUNCE_MS);
    return () => window.clearTimeout(id);
  }, [tick, quiet]);
  return text;
}
