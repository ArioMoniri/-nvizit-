"use client";
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { useI18n } from "@/i18n/context";
import type { CollectedItem } from "@/lib/schemas";
import type { FixFor } from "@/chat/CollectedPanel";
import { Glass } from "./Glass";
import { Ico, Tick } from "./icons";
import type { NotepadWords } from "./notepadWords";
import { itemValue, type HistoryTurn, type PadKind, type PadSection, type PadSheet, type PadState, type Station } from "./view";

const INK = "#1D1D1F";

/**
 * The journey capsule: done stations are the Önvizit mark, the current one a ring that fills with the share
 * of its items told, followed by its name; small dots for what is to come. Tapping opens the summary.
 */
export function Journey({
  stations,
  fresh,
  bump,
  pulse,
  headStart,
  fallback,
  lens,
  expanded,
  onOpen,
}: {
  stations: readonly Station[];
  /** Stations that completed just now: they stamp. */
  fresh: ReadonlySet<string>;
  /** Bumped when a settled item is answered by the capsule (one small bump, one glint on the ring). */
  bump: number;
  /** Bumped at "past half way" and "almost there": the coming stations pulse once, in order. */
  pulse: number;
  /** Steps the patient really finished before the first question (identity, appointment): small ink ticks. */
  headStart: number;
  /** The name shown before the sections are known. */
  fallback: string;
  lens: boolean;
  expanded: boolean;
  onOpen: () => void;
}) {
  const { t } = useI18n();
  const cur = stations.findIndex((s) => s.state === "cur");
  const at = cur >= 0 ? cur : stations.length - 1;
  const name = stations[at]?.title ?? fallback;
  const [moving, setMoving] = useState<{ bump: number; pulse: number; kind: "is-bump" | "is-pulse" | "" }>({ bump, pulse, kind: "" });
  if (moving.bump !== bump || moving.pulse !== pulse) setMoving({ bump, pulse, kind: moving.pulse !== pulse ? "is-pulse" : "is-bump" });
  let coming = 0;
  // After "past half way" / "almost there" the last station to come keeps a thin accent ring (P7).
  const lastNext = stations.findLast((s) => s.state === "next")?.id;
  return (
    <Glass as="nav" fit lens={lens} className={["sg-bar", moving.kind].filter(Boolean).join(" ")} aria-label={t.chat.progress} key={`${bump}:${pulse}`}>
      <button type="button" aria-expanded={expanded} aria-label={t.stage.summaryOpen(name, Math.max(1, at + 1), Math.max(1, stations.length))} onClick={onOpen}>
        {headStart > 0 ? (
          <span className="sg-head" role="img" aria-label={t.stage.headStart}>
            {Array.from({ length: headStart }, (_, i) => (
              <svg key={i} viewBox="0 0 24 24" style={{ "--i": i } as CSSProperties} aria-hidden="true">
                <path d="m5 12.5 4.5 4.5L19 7.5" pathLength={1} />
              </svg>
            ))}
          </span>
        ) : null}
        {stations.length === 0 ? (
          <>
            <i className="sg-s is-c" style={{ "--f": 0 } as CSSProperties} />
            <span className="nm">{name}</span>
          </>
        ) : (
          stations.map((s) =>
            s.state === "done" ? (
              <i key={s.id} className={fresh.has(s.id) ? "sg-s is-d is-fresh" : "sg-s is-d"} data-station="done">
                <Tick className="" color={INK} />
              </i>
            ) : s.state === "cur" ? (
              <span key={s.id} style={{ display: "contents" }} data-station="current">
                {/* Near the end of a section (2 items or fewer, decision 79 P8): the open part of the ring is a
                    track with one gap per item left; it goes back to plain when follow-ups raise the count. */}
                <i className="sg-s is-c" style={{ "--f": s.fill, "--left": s.left } as CSSProperties} data-fill={s.fill} data-near={s.left > 0 && s.left <= 2 ? s.left : undefined} />
                <span className="nm" key={s.id}>
                  {s.title}
                </span>
              </span>
            ) : (
              <i key={s.id} className="sg-s is-n" data-station="next" data-last={pulse > 0 && s.id === lastNext ? "" : undefined} style={{ "--i": coming++ } as CSSProperties} />
            ),
          )
        )}
      </button>
    </Glass>
  );
}

export function SheetHead({ title, sub, note, onClose }: { title: string; sub?: string | null; note?: string | null; onClose: () => void }) {
  const { t } = useI18n();
  return (
    <header>
      <div>
        <h2 id="sg-sheet-title">{title}</h2>
        {sub ? <p>{sub}</p> : null}
        {note ? <p className="sg-proxy">{note}</p> : null}
      </div>
      <button type="button" className="sg-x" aria-label={t.stage.close} onClick={onClose}>
        <Ico name="x" />
      </button>
    </header>
  );
}

/** The class of a section's state (`open` is not `is-open`, which says the section's notes are shown). */
const stateClass = (state: PadState) => (state === "open" ? "is-gap" : `is-${state}`);

/**
 * Where an element sits in the scroller's content (layout offsets: right while the notepad is still scaled
 * on its way up, where screen boxes are not).
 */
const topIn = (el: HTMLElement, to: HTMLElement) => {
  let y = 0;
  let n: HTMLElement | null = to;
  while (n && n !== el) {
    y += n.offsetTop;
    n = n.offsetParent as HTMLElement | null;
  }
  return n === el ? y : to.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop;
};

/** What the scroll stops on and the way on moves to: a section's name, a note under it, what comes next. */
const FIELDS = ".sg-path > li > .sg-st, .sg-items li, .sg-items .sg-miss";

/**
 * The summary, on Viva's notepad and on the plain sheet alike (RB-62 round 5: the earlier sheet's design,
 * owner feedback "similar to the one available before"). The head (title, time left, close) stays in
 * place; under it, the journey: one line per section with the station's own mark (the Önvizit tick when
 * done, a blue ring with a dot for the section asked now, an amber ring filled as far as it was answered
 * for one passed over with something missing, an empty ring for what is to come), and under each section
 * reached the notes she took: the label small, the patient's own words large (a pencil when it can be
 * reopened; a corrected one struck, then the new one), what is asked now, what was skipped and what is
 * still to check named in the signed status words, and "Sırada: …" for what comes next in it (and under
 * the first section still to come, what that one will ask). A tap on a
 * section's name folds its notes away and back. What does not fit scrolls, fading at the edge that has
 * more, with a round "on" button under it; the tools (reading speed, "Yoruldum, burada bitirelim") come
 * after, or, on her notepad, under it on the stage (stage/Notepad.tsx). With `words` (the unsigned RB-62
 * words, off by default): what follows a skip, the told rows' own note, and who answers when it is not
 * the patient.
 */
export function SummaryBody({
  sheet,
  sub,
  fixFor,
  onFix,
  onClose,
  tools,
  words = null,
  proxy = null,
}: {
  sheet: PadSheet;
  sub: string | null;
  fixFor: FixFor;
  onFix: (run: () => void) => void;
  onClose: () => void;
  tools?: ReactNode;
  words?: NotepadWords | null;
  /** Someone answers for the patient: a parent for a child, or another person (shown with `words` only). */
  proxy?: "child" | "other" | null;
}) {
  const { t, lang } = useI18n();
  const s = t.stage.summary;
  const live = t.collectedLive;
  const st = t.collected.status;
  const scroller = useRef<HTMLDivElement>(null);
  /** Sections whose notes the patient folded away (every section reached starts open). */
  const [folded, setFolded] = useState<ReadonlySet<string>>(new Set());
  /** Where the scroll is: something above (the top fades), more below (the bottom fades, the way on shows). */
  const [at, setAt] = useState({ top: false, more: false });
  /** Measures again when what is written changes (a new state of the visit, a section folded). */
  const recheck = useRef<() => void>(() => undefined);
  // Attached once for the page's life: re-attached on every render of the stage (the sheet is a new object
  // each time), the pending "come to rest" was cleared before it ran, and the scroll could rest on a cut
  // line (the combined e2e run).
  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const check = () => {
      const next = { top: el.scrollTop > 2, more: el.scrollHeight - el.scrollTop - el.clientHeight > 6 };
      setAt((p) => (p.top === next.top && p.more === next.more ? p : next));
    };
    /** Where the scroll comes to rest, nothing is cut at the top: a line that straddles the edge comes down whole. */
    let idle = 0;
    const settle = (tries = 0) => {
      window.clearTimeout(idle);
      const top = el.scrollTop;
      if (top <= 0 || el.scrollHeight - top - el.clientHeight <= 2) return;
      // Measured on the screen, to the fraction of a pixel (layout offsets round: a line 0.6 px under the
      // edge read as whole, and stayed cut), in the scroller's own pixels while the page is scaled.
      const box = el.getBoundingClientRect();
      const k = el.offsetHeight > 0 ? box.height / el.offsetHeight : 1;
      for (const f of el.querySelectorAll<HTMLElement>(FIELDS)) {
        const r = f.getBoundingClientRect();
        const y = (r.top - box.top) / k + top;
        if (y < top - 0.5 && y + r.height / k > top + 0.5) {
          el.scrollTo?.({ top: Math.max(0, Math.floor(y)), behavior: "smooth" });
          // Looked at again once that scroll should be over: a smooth scroll that another one (the way on,
          // the patient's finger) cut short can end with no event after it (the combined e2e run).
          if (tries < 3) idle = window.setTimeout(() => settle(tries + 1), 700);
          return;
        }
      }
    };
    const onScroll = () => {
      check();
      window.clearTimeout(idle);
      idle = window.setTimeout(() => settle(), 160);
    };
    check();
    let live = true;
    void document.fonts?.ready.then(() => live && onScroll());
    el.addEventListener("scroll", onScroll, { passive: true });
    const rest = () => settle();
    el.addEventListener("scrollend", rest);
    // A reflow under a resting scroll (the type's font arriving late, a section folded) moves lines under
    // the top edge without a scroll: it comes to rest again too.
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(onScroll);
    ro?.observe(el);
    for (const c of el.children) ro?.observe(c);
    recheck.current = check;
    return () => {
      live = false;
      window.clearTimeout(idle);
      el.removeEventListener("scroll", onScroll);
      el.removeEventListener("scrollend", rest);
      ro?.disconnect();
      recheck.current = () => undefined;
    };
  }, []);
  useEffect(() => recheck.current(), [sheet, folded]);
  /** On: the first line not wholly in view comes to the top. */
  const onward = () => {
    const el = scroller.current;
    if (!el) return;
    const bottom = el.scrollTop + el.clientHeight;
    const next = [...el.querySelectorAll<HTMLElement>(FIELDS)].find((f) => topIn(el, f) + f.offsetHeight > bottom - 2 && topIn(el, f) > el.scrollTop + 4);
    el.scrollTo?.({ top: next ? topIn(el, next) : el.scrollHeight, behavior: "smooth" });
  };
  const valueOf = (it: CollectedItem) => itemValue(it, t, lang) || st[it.status === "to_check" ? "to_check" : "done"];
  const told = (it: CollectedItem, kind: PadKind, n: number) => {
    const fix = fixFor(it);
    const value = valueOf(it);
    return (
      <li key={it.item_id} data-row={kind}>
        <button type="button" className={`sg-it is-${kind}`} style={{ "--i": n } as CSSProperties} disabled={!fix} onClick={fix ? () => onFix(fix) : undefined}>
          <span className="c">
            <small>{it.label_tr}</small>
            {it.previous_value_tr ? (
              <>
                <span className="v">
                  <s>
                    <span className="sg-sr">{live.previous}: </span>
                    {it.previous_value_tr}
                  </s>{" "}
                  → {value}
                </span>
                <em>{s.changed}</em>
              </>
            ) : (
              <span className="v" dir="auto">
                {value}
              </span>
            )}
            {kind === "check" ? <em className="sg-mark is-check">{words ? words.toldCheck : st.to_check}</em> : null}
            {it.added && !it.previous_value_tr ? <em>{live.addedBecause}</em> : null}
            {fix ? <span className="sg-sr">{t.collected.fix}</span> : null}
          </span>
          {fix ? <Ico name="pen" className="sg-ico pn" /> : null}
        </button>
      </li>
    );
  };
  /** Asked now, or skipped: the label, then the signed status word in its colour (no value yet). */
  const open = (it: CollectedItem, kind: "asking" | "skipped", n: number) => (
    <li key={it.item_id} data-row={kind}>
      <div className={`sg-it is-${kind}`} style={{ "--i": n } as CSSProperties} aria-current={kind === "asking" ? "step" : undefined}>
        <span className="c">
          <small>{it.label_tr}</small>
          <em className={`sg-mark is-${kind}`}>{kind === "asking" ? st.asking : st.skipped}</em>
          {kind === "skipped" && words ? <em className="sg-then">{words.skippedNext}</em> : null}
        </span>
      </div>
    </li>
  );
  const firstNext = sheet.sections.findIndex((x) => x.state === "next");
  const upNext = (sec: PadSection) =>
    sec.upcoming.length ? (
      <p className="sg-miss">
        {s.upNext(sec.upcoming.join(lang === "ar" ? "، " : ", "))}
        {sec.more > 0 ? ` ${live.more(sec.more)}` : ""}
      </p>
    ) : null;
  return (
    <>
      <SheetHead title={s.title} sub={sub} note={words && proxy ? words.proxy[proxy] : null} onClose={onClose} />
      {sheet.sections.length === 0 ? <p className="sg-miss">{t.collected.empty}</p> : null}
      <div className="sg-scroll" ref={scroller} data-top={at.top ? "" : undefined} data-more={at.more ? "" : undefined}>
        <ol className="sg-path">
          {sheet.sections.map((sec, n) => {
            // What comes next: under the first section still to come, what it will ask (grey, never a button).
            const coming = n === firstNext && sec.upcoming.length > 0;
            const notes = sec.state !== "next" && (sec.rows.length > 0 || (sec.state !== "done" && sec.upcoming.length > 0));
            const isOpen = coming || (notes && !folded.has(sec.id));
            return (
              <li key={sec.id} className={`${stateClass(sec.state)}${isOpen ? " is-open" : ""}`} data-section={sec.id} data-state={sec.state}>
                <button
                  type="button"
                  className="sg-st"
                  aria-current={sec.state === "cur" ? "step" : undefined}
                  aria-expanded={notes ? isOpen : undefined}
                  disabled={!notes}
                  onClick={() => setFolded((o) => new Set(o.has(sec.id) ? [...o].filter((x) => x !== sec.id) : [...o, sec.id]))}
                >
                  <span className="g" style={{ "--f": sec.total ? sec.told / sec.total : 0 } as CSSProperties}>
                    {sec.state === "done" ? <Tick className="" color={INK} /> : null}
                  </span>
                  <span>{sec.title}</span>
                </button>
                {isOpen ? (
                  <div className="sg-items" data-detail={sec.id}>
                    <ul>
                      {sec.rows.map((r, i) =>
                        r.kind === "told" || r.kind === "check" ? (
                          told(r.item, r.kind, i)
                        ) : r.kind === "asking" || r.kind === "skipped" ? (
                          open(r.item, r.kind, i)
                        ) : (
                          <li key={r.item.item_id} data-row="gone">
                            <p className="sg-gone-row">
                              <s>{r.item.label_tr}</s> · {live.notNeeded}
                              {r.item.reason === "covered_by" && r.item.by_label ? ` · ${live.coveredBy(r.item.by_label)}` : ""}
                            </p>
                          </li>
                        ),
                      )}
                    </ul>
                    {sec.state !== "done" ? upNext(sec) : null}
                  </div>
                ) : null}
              </li>
            );
          })}
        </ol>
      </div>
      {/* Under what scrolls, a row of its own (it never covers a line): on, while there is more below. */}
      <div className="sg-onward">
        <button type="button" className="sg-more" data-on={at.more ? "" : undefined} tabIndex={at.more ? 0 : -1} aria-hidden={at.more ? undefined : true} aria-label={t.common.continue} onPointerDown={(e) => e.stopPropagation()} onClick={onward}>
          <Ico name="up" />
        </button>
      </div>
      {tools ? <div className="sg-tools">{tools}</div> : null}
    </>
  );
}

/** The patient's sizes on their own (RB-68 round 10): the size control and the speech rate, nothing else. */
export function SizeBody({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="sg-sizebody">
      <SheetHead title={title} onClose={onClose} />
      <div className="sg-tools">{children}</div>
    </div>
  );
}

/**
 * The history: every answer in order, grouped by section; the question small (with the name of who asked it
 * from off screen, the colleague or Vela), the answer in the patient's words with a pencil. A tap reopens it.
 */
export function HistoryBody({ turns, busy, onEdit, onClose }: { turns: readonly HistoryTurn[]; busy: boolean; onEdit: (id: number) => void; onClose: () => void }) {
  const { t } = useI18n();
  const h = t.stage.history;
  return (
    <>
      <SheetHead title={h.title} sub={h.hint} onClose={onClose} />
      {turns.length === 0 ? <p className="sg-miss">{h.empty}</p> : null}
      {turns.map((turn, n) => {
        const head = turn.section && turn.section !== turns[n - 1]?.section ? <h3 className="sg-sec">{turn.section}</h3> : null;
        const can = turn.editable && !busy;
        return (
          <div key={turn.id}>
            {head}
            <div className="sg-turn" data-turn={turn.itemId ?? undefined}>
              <p className="sg-hq">{turn.askedBy ? h.asked(turn.askedBy, turn.question) : turn.question}</p>
              <button type="button" className={turn.corrected ? "sg-it is-new" : "sg-it"} style={{ "--i": n } as CSSProperties} disabled={!can} onClick={can ? () => onEdit(turn.id) : undefined}>
                <span className="c">
                  {turn.corrected && turn.previous ? (
                    <>
                      <span className="v">
                        <s>
                          <span className="sg-sr">{t.collectedLive.previous}: </span>
                          {turn.previous}
                        </s>{" "}
                        → {turn.answer}
                      </span>
                      <em>{t.stage.summary.changed}</em>
                    </>
                  ) : (
                    <span className="v">{turn.answer}</span>
                  )}
                  {/* The name starts with what is seen (the answer), then says what a tap does. */}
                  {can ? <span className="sg-sr">{t.collected.fixLabel(turn.question)}</span> : null}
                </span>
                {turn.editable ? <Ico name="pen" className="sg-ico pn" /> : null}
              </button>
            </div>
          </div>
        );
      })}
    </>
  );
}

/** One sheet at a time: an inspector on the inline end of the landscape kiosk, a pull-up sheet elsewhere. */
export function Sheet({ open, lens, onClose, children }: { open: boolean; lens: boolean; onClose: () => void; children: ReactNode }) {
  const body = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    body.current?.querySelector<HTMLElement>(".sg-x")?.focus({ preventScroll: true });
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  return (
    <Glass as="aside" variant="thick" lens={lens} className="sg-sheet" role="dialog" aria-labelledby="sg-sheet-title" aria-hidden={!open} inert={!open}>
      <div className="sg-grab" aria-hidden="true" />
      <div className="sg-body" ref={body}>
        {open ? children : null}
      </div>
    </Glass>
  );
}

export interface Note {
  id: number;
  title: string;
  label: string;
  /** `fly`: the notch opens and settles (stage/Notch.tsx); `stay`: shown in place, then gone; `skip`: the quiet "left empty" form. */
  mode: "fly" | "stay" | "skip";
  /** How long it is on screen, ms. */
  ms: number;
}
