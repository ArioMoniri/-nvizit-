"use client";
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { useI18n } from "@/i18n/context";
import type { CollectedItem } from "@/lib/schemas";
import type { FixFor } from "@/chat/CollectedPanel";
import { Glass } from "./Glass";
import { Ico, Tick } from "./icons";
import { itemValue, type HistoryTurn, type Station, type SummarySection } from "./view";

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

function SheetHead({ title, sub, onClose }: { title: string; sub?: string | null; onClose: () => void }) {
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
 * The summary: what was told, what was changed, what is still missing. Only the current section and a
 * section with a change are open (a finished one opens on a tap). A told row is label small, the answer
 * large, a pencil when it can be reopened; a corrected row shows the old value struck, then the new one.
 */
export function SummaryBody({ sections, sub, fixFor, onFix, onClose, tools }: { sections: readonly SummarySection[]; sub: string | null; fixFor: FixFor; onFix: (run: () => void) => void; onClose: () => void; tools?: ReactNode }) {
  const { t, lang } = useI18n();
  const s = t.stage.summary;
  const live = t.collectedLive;
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  const row = (it: CollectedItem, n: number) => {
    const fix = fixFor(it);
    const value = itemValue(it, t, lang) || t.collected.status[it.status === "to_check" ? "to_check" : "done"];
    return (
      <li key={it.item_id}>
        <button type="button" className="sg-it" style={{ "--i": n } as CSSProperties} disabled={!fix} onClick={fix ? () => onFix(fix) : undefined}>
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
              <span className="v">{value}</span>
            )}
            {it.added && !it.previous_value_tr ? <em>{live.addedBecause}</em> : null}
            {fix ? <span className="sg-sr">{t.collected.fix}</span> : null}
          </span>
          {fix ? <Ico name="pen" className="sg-ico pn" /> : null}
        </button>
      </li>
    );
  };
  return (
    <>
      <SheetHead title={s.title} sub={sub} onClose={onClose} />
      {sections.length === 0 ? <p className="sg-miss">{t.collected.empty}</p> : null}
      <ol className="sg-path">
        {sections.map((sec) => {
          const has = sec.told.length + sec.dropped.length + sec.missing.length > 0;
          const isOpen = has && (sec.state === "cur" || sec.changed || open.has(sec.id));
          return (
            <li key={sec.id} className={`is-${sec.state}${isOpen ? " is-open" : ""}`} data-section={sec.id}>
              <button
                type="button"
                className="sg-st"
                aria-current={sec.state === "cur" ? "step" : undefined}
                aria-expanded={has ? isOpen : undefined}
                disabled={sec.state === "next" || !has}
                onClick={() => setOpen((o) => new Set(o.has(sec.id) ? [...o].filter((x) => x !== sec.id) : [...o, sec.id]))}
              >
                <span className="g">{sec.state === "done" ? <Tick className="" color={INK} /> : null}</span>
                <span>{sec.title}</span>
              </button>
              <div className="sg-items">
                <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>{sec.told.map(row)}</ul>
                {sec.dropped.map((it) => (
                  <p key={it.item_id} className="sg-gone-row">
                    <s>{it.label_tr}</s> · {live.notNeeded}
                    {it.reason === "covered_by" && it.by_label ? ` · ${live.coveredBy(it.by_label)}` : ""}
                  </p>
                ))}
                {sec.missing.length && sec.state !== "done" ? <p className="sg-miss">{s.upNext(sec.missing.join(", "))}</p> : null}
              </div>
            </li>
          );
        })}
      </ol>
      {tools ? <div className="sg-tools">{tools}</div> : null}
    </>
  );
}

/**
 * The history: every answer in order, grouped by section; the question small (with the colleague's name
 * when he asked), the answer in the patient's words with a pencil. A tap reopens the question.
 */
export function HistoryBody({ turns, colleague, busy, onEdit, onClose }: { turns: readonly HistoryTurn[]; colleague: string; busy: boolean; onEdit: (id: number) => void; onClose: () => void }) {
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
              <p className="sg-hq">{turn.byColleague && colleague ? h.asked(colleague, turn.question) : turn.question}</p>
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
  /** `fly`: via her notepad to the journey; `stay`: shown in place, then gone; `skip`: the quiet "left empty" chip. */
  mode: "fly" | "stay" | "skip";
  /** How long it is on screen, ms. */
  ms: number;
}

/**
 * The note she just took: a card that rises from the patient's words, goes into her notepad (the clip's
 * own anchor; the edge she peeks over when she is behind a sheet) and on, as a dot, to the current
 * station. Where nothing may travel it shows in place and fades; a non-answer gets a smaller quiet chip
 * with a dash, never a tick or a cross. Decorative (the same words are announced through the live region).
 */
export function NoteChip({ note, from, pad, to }: { note: Note | null; from: () => DOMRect | null; pad: () => { x: number; y: number } | null; to: () => DOMRect | null }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const c = el.current;
    if (!c || !note) return;
    const a = from();
    const b = to();
    if (!a || !b) return;
    const w = c.offsetWidth;
    const h = c.offsetHeight;
    const x0 = Math.max(8, Math.min(window.innerWidth - w - 8, a.left + 12));
    const y0 = Math.max(8, a.top - h - 6);
    c.classList.remove("is-stay");
    if (note.mode !== "fly" || typeof c.animate !== "function") {
      c.style.transform = `translate(${x0}px, ${y0}px)`;
      c.style.setProperty("--stay", `${note.ms}ms`);
      void c.offsetWidth;
      c.classList.add("is-stay");
      return;
    }
    const p = pad() ?? { x: x0, y: y0 + h };
    const x1 = b.left + b.width / 2;
    const y1 = b.top + b.height / 2 - h / 2;
    const at = (x: number, y: number, scale: number) => `translate(${x}px, ${y}px) scale(${scale})`;
    // Rise 210 ms, hold, shrink into the notepad, then a dot to the station: 1500 ms in all.
    const anim = c.animate(
      [
        { opacity: 0, transform: at(x0, y0 + 18, 0.85), offset: 0 },
        { opacity: 1, transform: at(x0, y0, 1), offset: 0.14 },
        { opacity: 1, transform: at(x0, y0, 1), offset: 0.4 },
        { opacity: 1, transform: at(p.x - w * 0.21, p.y - h * 0.21, 0.42), offset: 0.62, easing: "cubic-bezier(.22,1,.36,1)" },
        { opacity: 0.9, transform: at(p.x, p.y, 0.12), offset: 0.7 },
        { opacity: 0.9, transform: at(x1, y1, 0.12), offset: 0.97 },
        { opacity: 0, transform: at(x1, y1, 0.08), offset: 1 },
      ],
      { duration: note.ms, easing: "cubic-bezier(.4,0,.2,1)", fill: "both" },
    );
    return () => anim.cancel();
  }, [note, from, pad, to]);
  return (
    <div className={note?.mode === "skip" ? "sg-chip sg-chip--skip" : "sg-chip"} ref={el} aria-hidden="true" dir="ltr" style={{ transformOrigin: "0 0" }} data-note={note?.mode}>
      {note?.mode === "skip" ? (
        <span className="dash" />
      ) : (
        <span className="tk">
          <Tick className="" color={INK} />
        </span>
      )}
      <span>
        <b>{note?.title}</b>
        {note?.label ? <small>{note.label}</small> : null}
      </span>
    </div>
  );
}
