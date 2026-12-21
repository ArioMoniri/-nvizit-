"use client";
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { useI18n } from "@/i18n/context";
import type { CollectedItem } from "@/lib/schemas";
import type { FixFor } from "@/chat/CollectedPanel";
import { Glass } from "./Glass";
import { Ico, Tick } from "./icons";
import type { NotepadWords } from "./notepadWords";
import { itemValue, type HistoryTurn, type PadKind, type PadSection, type PadSheet, type Station } from "./view";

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

export function SheetHead({ title, sub, onClose }: { title: string; sub?: string | null; onClose: () => void }) {
  const { t } = useI18n();
  return (
    <header>
      <div>
        <h2 id="sg-sheet-title">{title}</h2>
        {sub ? <p>{sub}</p> : null}
      </div>
      <button type="button" className="sg-x" aria-label={t.stage.close} onClick={onClose}>
        <Ico name="x" />
      </button>
    </header>
  );
}

/**
 * The summary as Viva's notepad (RB-62): how far the visit is (one bar, a segment per section, and the
 * signed "5/12 tamamlandı"), then every section in order with its state (done, asked now, to come). Under a
 * section that has been reached: what the patient told, in their own words (label small, answer large, a
 * pencil when it can be reopened; a corrected answer shows the old value struck), what is being asked now,
 * what was skipped or is still to check, what is no longer needed, and the next rows to come. A section
 * still to come lists what it will ask. With `words` (the unsigned RB-62 words, off by default) the
 * missing rows are also gathered at the top and the coming sections get a heading.
 */
export function SummaryBody({
  sheet,
  sub,
  fixFor,
  onFix,
  onClose,
  tools,
  words = null,
}: {
  sheet: PadSheet;
  sub: string | null;
  fixFor: FixFor;
  onFix: (run: () => void) => void;
  onClose: () => void;
  tools?: ReactNode;
  words?: NotepadWords | null;
}) {
  const { t, lang } = useI18n();
  const s = t.stage.summary;
  const live = t.collectedLive;
  const st = t.collected.status;
  // Every section that has something written is open; a tap folds it.
  const [folded, setFolded] = useState<ReadonlySet<string>>(new Set());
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
            {kind === "check" ? <em className="sg-tag is-check">{st.to_check}</em> : null}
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
        </span>
      </div>
    </li>
  );
  const firstNext = sheet.sections.findIndex((x) => x.state === "next");
  const upNext = (sec: PadSection) =>
    sec.upcoming.length ? (
      <p className="sg-miss">
        {s.upNext(sec.upcoming.join(", "))}
        {sec.more > 0 ? ` ${live.more(sec.more)}` : ""}
      </p>
    ) : null;
  return (
    <>
      <SheetHead title={s.title} sub={sub} onClose={onClose} />
      {sheet.sections.length ? (
        <div className="sg-prog">
          <div className="sg-prog__bar" aria-hidden="true">
            {sheet.sections.map((sec) => (
              <i key={sec.id} className={`is-${sec.state}`} style={{ "--n": Math.max(1, sec.total), "--f": sec.total ? sec.done / sec.total : 0 } as CSSProperties} />
            ))}
          </div>
          <p>{t.collected.progress(sheet.done, sheet.total)}</p>
        </div>
      ) : (
        <p className="sg-miss">{t.collected.empty}</p>
      )}
      {words && sheet.gaps.length ? (
        <section className="sg-gaps" aria-labelledby="sg-gaps-h">
          <h3 id="sg-gaps-h">{words.gaps(sheet.gaps.length)}</h3>
          <ul>
            {sheet.gaps.map((it) => (
              <li key={it.item_id} data-row={it.status}>
                {it.label_tr} · {it.status === "skipped" ? st.skipped : st.to_check}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <ol className="sg-path">
        {sheet.sections.map((sec, n) => {
          const has = sec.rows.length > 0;
          const isOpen = has && !folded.has(sec.id);
          const tag = sec.state === "done" ? st.done : sec.state === "cur" ? st.asking : st.upcoming;
          return (
            <li key={sec.id} className={`is-${sec.state}${isOpen ? " is-open" : ""}`} data-section={sec.id}>
              {words && n === firstNext ? <h3 className="sg-tocome">{words.toCome}</h3> : null}
              <button
                type="button"
                className="sg-st"
                aria-current={sec.state === "cur" ? "step" : undefined}
                aria-expanded={has ? isOpen : undefined}
                disabled={!has}
                onClick={() => setFolded((o) => new Set(o.has(sec.id) ? [...o].filter((x) => x !== sec.id) : [...o, sec.id]))}
              >
                <span className="g" style={{ "--f": sec.total ? sec.done / sec.total : 0 } as CSSProperties}>
                  {sec.state === "done" ? <Tick className="" color={INK} /> : null}
                </span>
                <span className="nm">
                  {sec.title}
                  <em className="sg-tag">{tag}</em>
                </span>
                <span className="ct">{`${sec.done}/${sec.total}`}</span>
              </button>
              {isOpen ? (
                <div className="sg-items">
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
              ) : !has ? (
                <div className="sg-items is-next">{upNext(sec)}</div>
              ) : null}
            </li>
          );
        })}
      </ol>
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
