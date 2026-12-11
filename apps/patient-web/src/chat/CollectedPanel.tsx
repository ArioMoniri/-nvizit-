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
 */

/** Kiosk width from which the panel sits beside the chat (below it: pill + bottom sheet). */
export const WIDE_QUERY = "(min-width: 1100px)";
/** Completions within this window are announced together, once. */
export const ANNOUNCE_DEBOUNCE_MS = 1200;
/** How long a fresh row keeps its "just completed" class (the draw-in + settle). */
export const FRESH_MS = 1400;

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

export function CollectedPanel({ collected, fixFor, quiet = false }: { collected: Collected; fixFor?: FixFor; quiet?: boolean }) {
  const wide = useWide();
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const reduced = usePrefersReducedMotion();
  const fresh = useFresh(collected, reduced);
  const announcement = useAnnouncement(collected, quiet, (labels) => t.collected.announce(labels));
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
        <CollectedList collected={collected} fresh={fresh} fixFor={fixFor} />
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

export function CollectedList({ collected, fresh, fixFor }: { collected: Collected; fresh: ReadonlySet<string>; fixFor?: FixFor }) {
  const { t } = useI18n();
  if (collected.sections.length === 0) return <p className="cp-empty">{t.collected.empty}</p>;
  return (
    <div className="cp-sections">
      {collected.sections.map((s) => (
        <Section key={s.section_id} section={s} fresh={fresh} fixFor={fixFor} />
      ))}
    </div>
  );
}

function Section({ section, fresh, fixFor }: { section: CollectedSection; fresh: ReadonlySet<string>; fixFor?: FixFor }) {
  const id = useId();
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
        {section.items.map((item) => (
          <Row key={item.item_id} item={item} fresh={fresh.has(item.item_id)} fixFor={fixFor} />
        ))}
      </ul>
    </section>
  );
}

function Row({ item, fresh, fixFor }: { item: CollectedItem; fresh: boolean; fixFor?: FixFor }) {
  const { t, lang } = useI18n();
  const detailId = useId();
  const [expanded, setExpanded] = useState(false);
  const tappable = item.status === "done" || item.status === "to_check";
  const chips = item.entries?.length ? item.entries.map((e) => entryText(e, t, lang)) : item.chips;
  const fix = expanded && tappable && fixFor ? fixFor(item) : null;
  const statusText = t.collected.status[item.status];
  const cls = ["cp-row", fresh ? "cp-row--fresh" : ""].filter(Boolean).join(" ");
  const body = (
    <>
      <Glyph status={item.status} />
      <span className="cp-row__text">
        <span className="cp-row__label">{item.label_tr}</span>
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
        {item.status === "done" ? <span className="pw-sr-only">{statusText}</span> : <span className="cp-row__status">{statusText}</span>}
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

/**
 * The polite announcement of new completions: labels gathered for ANNOUNCE_DEBOUNCE_MS, then said once;
 * held while `quiet` (the booth is speaking) so it never talks over the voice turn.
 */
function useAnnouncement(collected: Collected, quiet: boolean, word: (labels: string) => string): string {
  const [text, setText] = useState("");
  const pending = useRef<string[]>([]);
  const last = useRef<Collected | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const fresh = newlyDone(last.current, collected);
    last.current = collected;
    if (fresh.length) {
      pending.current = [...pending.current, ...fresh.map((i) => i.label_tr).filter((l) => !pending.current.includes(l))];
      setTick((n) => n + 1);
    }
  }, [collected]);
  const wordRef = useRef(word);
  useEffect(() => {
    wordRef.current = word;
  });
  useEffect(() => {
    if (quiet || pending.current.length === 0) return;
    const id = window.setTimeout(() => {
      setText(wordRef.current(pending.current.join(", ")));
      pending.current = [];
    }, ANNOUNCE_DEBOUNCE_MS);
    return () => window.clearTimeout(id);
  }, [tick, quiet]);
  return text;
}
