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

/** The class of a section's state (`open` is not `is-open`, which the plain sheet's journey uses). */
const stateClass = (state: PadState) => (state === "open" ? "is-gap" : `is-${state}`);

/** One status chip per state, one colour each, wherever it shows (the rows, the missing box, the answers). */
type Chip = "done" | "check" | "asking" | "skipped" | "next";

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

/**
 * The summary as Viva's notepad (RB-62, round 3). The head (title, time left, who answers, close) and how
 * far the visit is (one bar, a segment per section, the one asked now in blue; the signed "6/12
 * tamamlandı"; and, when something is missing, a chip that goes to it) stay in place. What scrolls: one
 * row per section with its state and its count of rows answered (rows told and still to check count as
 * answered and are named beside it: "2/3", "Kontrol edilecek (2)"), then the box of what is still missing
 * (each row with its reason: Atlandı, Kontrol edilecek) in every mode, then the patient's answers by
 * section (each section's name pinned while its answers scroll, so no answer is seen without its
 * question), what is asked now and what is still to come. Under what scrolls, in a row of its own, a
 * button goes to the answers ("Yanıtlarınız ↓") and then on, a field at a time. The tools (reading speed,
 * "Yoruldum, burada bitirelim") come after, or, on her notepad, under it on the stage (stage/Notepad.tsx).
 * With `words` (the unsigned RB-62 words, off by default): the box's own heading, what follows a skip,
 * the told rows' own note, the answers button's own words, and who answers when it is not the patient.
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
  /** Where the scroll is: something above (the top fades), more below, and the answers still below the fold. */
  const [at, setAt] = useState({ top: false, more: false, answersBelow: false, page: 1, pages: 1 });
  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const check = () => {
      const h = el.querySelector<HTMLElement>(".sg-answers");
      const more = el.scrollHeight - el.scrollTop - el.clientHeight > 6;
      // Round 4: where the patient is, as pages of the scroller's height ("2/4"), always in words he can see.
      const pages = Math.max(1, Math.ceil((el.scrollHeight - 6) / Math.max(1, el.clientHeight)));
      const next = {
        top: el.scrollTop > 2,
        more,
        answersBelow: !!h && topIn(el, h) - el.scrollTop > el.clientHeight - 8,
        pages,
        page: more ? Math.min(pages, 1 + Math.round(el.scrollTop / Math.max(1, el.clientHeight))) : pages,
      };
      setAt((p) => (p.top === next.top && p.more === next.more && p.answersBelow === next.answersBelow && p.page === next.page && p.pages === next.pages ? p : next));
    };
    /**
     * Where the scroll comes to rest, nothing is cut at the top: a row, the missing box or an answer that
     * straddles the top edge (or the section name pinned over its answers) is brought down whole, so no
     * answer is ever seen without its question (round 3: an orphaned "Evet" under the pinned name).
     */
    let idle = 0;
    const settle = () => {
      window.clearTimeout(idle);
      const top = el.scrollTop;
      if (top <= 0) return;
      for (const f of el.querySelectorAll<HTMLElement>(".sg-index > li, .sg-gaps li, .sg-answers, .sg-part li, .sg-part .sg-miss")) {
        const head = f.closest(".sg-part")?.querySelector<HTMLElement>(".sg-part__h");
        const pin = head ? head.offsetHeight : 0;
        const y = topIn(el, f);
        if (y < top + pin - 1 && y + f.offsetHeight > top + pin + 1) {
          el.scrollTo?.({ top: Math.max(0, y - pin), behavior: "smooth" });
          return;
        }
      }
    };
    const onScroll = () => {
      check();
      window.clearTimeout(idle);
      idle = window.setTimeout(settle, 160);
    };
    check();
    el.addEventListener("scroll", onScroll, { passive: true });
    el.addEventListener("scrollend", settle);
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(check);
    ro?.observe(el);
    return () => {
      window.clearTimeout(idle);
      el.removeEventListener("scroll", onScroll);
      el.removeEventListener("scrollend", settle);
      ro?.disconnect();
    };
  }, [sheet]);
  const scrollTo = (to: HTMLElement | null | undefined, pin = 0) => {
    const el = scroller.current;
    if (!el || !to) return;
    el.scrollTo?.({ top: Math.max(0, topIn(el, to) - pin), behavior: "smooth" });
  };
  const jump = (id: string) => scrollTo(scroller.current?.querySelector<HTMLElement>(`[data-detail="${id}"]`));
  /** On, a field at a time: the first field not wholly in view, under the section name pinned over it. */
  const onward = () => {
    const el = scroller.current;
    if (!el) return;
    if (at.answersBelow) {
      scrollTo(el.querySelector<HTMLElement>(".sg-answers"));
      return;
    }
    const bottom = el.scrollTop + el.clientHeight;
    const fields = [...el.querySelectorAll<HTMLElement>(".sg-part li, .sg-part .sg-miss, .sg-part")];
    const next = fields.find((f) => topIn(el, f) + f.offsetHeight > bottom - 2 && topIn(el, f) > el.scrollTop + 4);
    if (!next) {
      el.scrollTo?.({ top: el.scrollHeight, behavior: "smooth" });
      return;
    }
    const head = next.closest(".sg-part")?.querySelector<HTMLElement>(".sg-part__h");
    scrollTo(next, next.classList.contains("sg-part") || !head ? 0 : head.offsetHeight);
  };
  /** Back, a page at a time (round 4: a control as large as the way on). */
  const backward = () => {
    const el = scroller.current;
    if (!el) return;
    el.scrollTo?.({ top: Math.max(0, el.scrollTop - el.clientHeight + 24), behavior: "smooth" });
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
            {kind === "check" ? <em className="sg-tag is-check">{words ? words.toldCheck : st.to_check}</em> : null}
            {it.added && !it.previous_value_tr ? <em>{live.addedBecause}</em> : null}
            {fix ? <span className="sg-sr">{t.collected.fix}</span> : null}
          </span>
          {fix ? <Ico name="pen" className="sg-ico pn" /> : null}
        </button>
      </li>
    );
  };
  const open = (it: CollectedItem, kind: "asking" | "skipped", n: number) => (
    <li key={it.item_id} data-row={kind}>
      <div className={`sg-it is-${kind}`} style={{ "--i": n } as CSSProperties} aria-current={kind === "asking" ? "step" : undefined}>
        <i className="sg-dot" aria-hidden="true" />
        <span className="c">
          <span className="lb">{it.label_tr}</span>
          <em className={`sg-tag is-${kind}`}>{kind === "asking" ? st.asking : st.skipped}</em>
          {kind === "skipped" && words ? <small className="sg-then">{words.skippedNext}</small> : null}
        </span>
      </div>
    </li>
  );
  const upNext = (sec: PadSection) =>
    sec.upcoming.length ? (
      <p className="sg-miss">
        {s.upNext(sec.upcoming.join(lang === "ar" ? "، " : ", "))}
        {sec.more > 0 ? ` ${live.more(sec.more)}` : ""}
      </p>
    ) : null;
  /** A section's chips, always on the line under its name: its state, and what is missing in it with a count. */
  const chipsOf = (sec: PadSection): [Chip, string][] => [
    ...(sec.state === "done" ? [["done", st.done] as [Chip, string]] : []),
    ...(sec.state === "cur" ? [["asking", st.asking] as [Chip, string]] : []),
    ...(sec.check > 0 ? [["check", `${words ? words.again : st.to_check} (${sec.check})`] as [Chip, string]] : []),
    ...(sec.skipped > 0 ? [["skipped", `${st.skipped} (${sec.skipped})`] as [Chip, string]] : []),
    ...(sec.state === "next" ? [["next", st.upcoming] as [Chip, string]] : []),
  ];
  const checkWord = words ? words.again : st.to_check;
  const gapKinds = [...new Set(sheet.gaps.map((g) => (g.status === "skipped" ? st.skipped : checkWord)))];
  const gapsTitle = words ? words.gaps(sheet.gaps.length) : `${gapKinds.join(" · ")} (${sheet.gaps.length})`;
  const firstNext = sheet.sections.findIndex((x) => x.state === "next");
  const answers = words ? words.answers : t.finish.answersTitle;
  return (
    <>
      <SheetHead title={s.title} sub={sub} note={words && proxy ? words.proxy[proxy] : null} onClose={onClose} />
      {/* How far the visit is stays in place while the rest scrolls. */}
      {sheet.sections.length ? (
        <div className="sg-prog">
          <div className="sg-prog__bar" aria-hidden="true">
            {sheet.sections.map((sec) => (
              <i key={sec.id} className={stateClass(sec.state)} style={{ "--n": Math.max(1, sec.total), "--f": sec.total ? sec.done / sec.total : 0 } as CSSProperties} />
            ))}
          </div>
          <div className="sg-prog__n">
            <p>{t.collected.progress(sheet.done, sheet.total)}</p>
            {sheet.gaps.length ? (
              <button type="button" className="sg-gapchip" onClick={() => scrollTo(scroller.current?.querySelector<HTMLElement>(".sg-gaps"))}>
                <i aria-hidden="true">!</i>
                {/* Round 4: in words in every mode (a bare "! 3" said nothing): the box's own heading. */}
                <span>{gapsTitle}</span>
                <Ico name="up" className="sg-ico dn" />
              </button>
            ) : null}
          </div>
        </div>
      ) : (
        <p className="sg-miss">{t.collected.empty}</p>
      )}
      <div className="sg-scroll" ref={scroller} data-top={at.top ? "" : undefined} data-more={at.more ? "" : undefined}>
        {/* Every section at once, one row each: where the visit is, at a glance. */}
        <ol className="sg-path sg-index">
          {sheet.sections.map((sec) => (
            <li key={sec.id} className={stateClass(sec.state)} data-section={sec.id} data-state={sec.state}>
              <button type="button" className="sg-st" aria-current={sec.state === "cur" ? "step" : undefined} onClick={() => jump(sec.id)}>
                <span className="g" style={{ "--f": sec.total ? sec.told / sec.total : 0 } as CSSProperties}>
                  {sec.state === "done" ? <Tick className="" color={INK} /> : null}
                </span>
                <span className="nm">
                  <span className="t">{sec.title}</span>
                  <span className="sg-chips">
                    {chipsOf(sec).map(([kind, text]) => (
                      <em key={kind} className={`sg-tag is-${kind}`}>
                        {text}
                      </em>
                    ))}
                  </span>
                </span>
                <span className="ct">{`${sec.told}/${sec.total}`}</span>
              </button>
            </li>
          ))}
        </ol>
        {/* What is still missing, in every mode, under the section rows: each row with its reason. */}
        {sheet.gaps.length ? (
          <section className="sg-gaps" aria-labelledby="sg-gaps-h">
            <h3 id="sg-gaps-h">{gapsTitle}</h3>
            <ul>
              {sheet.gaps.map((it) => (
                <li key={it.item_id} data-row={it.status}>
                  <span className="lb">{it.label_tr}</span>
                  <em className={`sg-tag ${it.status === "skipped" ? "is-skipped" : "is-check"}`}>{it.status === "skipped" ? st.skipped : checkWord}</em>
                </li>
              ))}
            </ul>
          </section>
        ) : null}
        <h3 className="sg-answers">{answers}</h3>
        {/* Each section's part: what was told, asked now, skipped, still to check, and what is to come. */}
        {sheet.sections.map((sec, n) =>
          sec.rows.length || sec.upcoming.length ? (
            <section key={sec.id} className={`sg-part ${stateClass(sec.state)}`} data-detail={sec.id} aria-labelledby={`sg-part-${sec.id}`}>
              {words && n === firstNext ? <h3 className="sg-tocome">{words.toCome}</h3> : null}
              <h3 className="sg-part__h" id={`sg-part-${sec.id}`}>
                {sec.title}
              </h3>
              {sec.rows.length ? (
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
              ) : null}
              {sec.state !== "done" ? upNext(sec) : null}
            </section>
          ) : null,
        )}
      </div>
      {/* A row of its own under what scrolls (it never covers a row): to the answers, then on; gone at the end. */}
      {/* Round 4: back and on as large as each other, and where the patient is in pages ("2/4"), so the elderly
          patient sees there is more below; the way on says what it does (the answers, then "Devam"). */}
      <div className="sg-onward" data-pages={at.pages > 1 ? "" : undefined}>
        <button type="button" className="sg-more sg-back" data-on={at.top ? "" : undefined} tabIndex={at.top ? 0 : -1} aria-hidden={at.top ? undefined : true} aria-label={t.intro.back} onPointerDown={(e) => e.stopPropagation()} onClick={backward}>
          <Ico name="up" />
        </button>
        {at.pages > 1 ? (
          <span className="sg-pageno" aria-hidden="true">
            {`${at.page}/${at.pages}`}
          </span>
        ) : null}
        <button type="button" className="sg-more" data-on={at.more ? "" : undefined} tabIndex={at.more ? 0 : -1} aria-hidden={at.more ? undefined : true} onPointerDown={(e) => e.stopPropagation()} onClick={onward}>
          <span>{at.answersBelow ? answers : t.common.continue}</span>
          <Ico name="up" />
        </button>
      </div>
      {tools ? <div className="sg-tools">{tools}</div> : null}
    </>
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
