"use client";
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { useI18n } from "@/i18n/context";
import type { CollectedItem } from "@/lib/schemas";
import type { FixFor } from "@/chat/CollectedPanel";
import { Glass, type GlassSize } from "./Glass";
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
  fallback,
  lens,
  expanded,
  onOpen,
  onSize,
}: {
  stations: readonly Station[];
  /** Stations that completed just now: they stamp. */
  fresh: ReadonlySet<string>;
  /** Bumped when a note lands on the current station. */
  bump: number;
  /** The name shown before the sections are known. */
  fallback: string;
  lens: boolean;
  expanded: boolean;
  onOpen: () => void;
  onSize: (s: GlassSize) => void;
}) {
  const { t } = useI18n();
  const cur = stations.findIndex((s) => s.state === "cur");
  const at = cur >= 0 ? cur : stations.length - 1;
  const name = stations[at]?.title ?? fallback;
  const [bumping, setBumping] = useState(false);
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    setBumping(true);
    const id = window.setTimeout(() => setBumping(false), 540);
    return () => window.clearTimeout(id);
  }, [bump]);
  return (
    <Glass as="nav" fit lens={lens} className={bumping ? "sg-bar is-bump" : "sg-bar"} onSize={onSize} aria-label={t.chat.progress}>
      <button type="button" aria-expanded={expanded} aria-label={t.stage.summaryOpen(name, Math.max(1, at + 1), Math.max(1, stations.length))} onClick={onOpen}>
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
                <i className="sg-s is-c" style={{ "--f": s.fill } as CSSProperties} />
                <span className="nm" key={s.id}>
                  {s.title}
                </span>
              </span>
            ) : (
              <i key={s.id} className="sg-s is-n" data-station="next" />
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

/**
 * The note she just took: a stamped card that rises from the patient's words, holds, then flies to the
 * current station. Decorative (the same words are announced once through the live region).
 */
export function NoteChip({ note, from, to }: { note: { id: number; title: string; label: string } | null; from: () => DOMRect | null; to: () => DOMRect | null }) {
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
    const y0 = a.top - h - 6;
    c.style.setProperty("--x0", `${x0}px`);
    c.style.setProperty("--y0", `${y0}px`);
    c.style.setProperty("--x1", `${b.left + b.width / 2}px`);
    c.style.setProperty("--y1", `${b.top + b.height / 2 - h / 2}px`);
    c.classList.remove("is-fly");
    void c.offsetWidth;
    c.classList.add("is-fly");
  }, [note, from, to]);
  return (
    <div className="sg-chip" ref={el} aria-hidden="true" dir="ltr" style={{ transformOrigin: "0 50%" }}>
      <span className="tk">
        <Tick className="" color={INK} />
      </span>
      <span>
        <b>{note?.title}</b>
        {note?.label ? <small>{note.label}</small> : null}
      </span>
    </div>
  );
}
