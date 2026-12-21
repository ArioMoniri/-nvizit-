"use client";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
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
/** Where her notepad is on the screen (stage coordinates, CSS px): the summary comes out of it (RB-62). */
export interface PadRect {
  left: number;
  top: number;
  width: number;
  height: number;
}

/** The notepad turning to the screen, then the sheet growing out of it; back into it on close. */
const PAD_OPEN_MS = 560;
const PAD_CLOSE_MS = 420;

/**
 * The history / summary sheet. With `pad` (the summary, RB-62) it does not slide in: Viva turns her notepad
 * toward the screen and the sheet grows out of the notepad to its place, and shrinks back into it when
 * closed. Its resting place is the same either way. `still` (reduced motion, a weak device): the plain sheet.
 */
export function Sheet({ open, lens, onClose, children, pad = null, still = false }: { open: boolean; lens: boolean; onClose: () => void; children: ReactNode; pad?: PadRect | null; still?: boolean }) {
  const body = useRef<HTMLDivElement>(null);
  const padEl = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    body.current?.querySelector<HTMLElement>(".sg-x")?.focus({ preventScroll: true });
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  // The notepad it opened from, kept for the way back.
  const [from, setFrom] = useState<{ rect: PadRect; dir: "in" | "out" } | null>(null);
  const [wasOpen, setWasOpen] = useState(open);
  if (open !== wasOpen) {
    setWasOpen(open);
    if (open) setFrom(pad && !still ? { rect: pad, dir: "in" } : null);
    else if (from) setFrom({ ...from, dir: "out" });
  }

  useLayoutEffect(() => {
    const sheet = body.current?.closest<HTMLElement>(".sg-sheet") ?? null;
    const note = padEl.current;
    if (!from || !sheet || typeof sheet.animate !== "function") return;
    // The sheet's place once open is its layout box (it slides by a transform).
    const box = { left: sheet.offsetLeft, top: sheet.offsetTop, width: sheet.offsetWidth, height: sheet.offsetHeight };
    if (!box.width || !box.height) return;
    const r = from.rect;
    const dx = r.left + r.width / 2 - (box.left + box.width / 2);
    const dy = r.top + r.height / 2 - (box.top + box.height / 2);
    const at = `translate(${dx}px, ${dy}px) scale(${r.width / box.width}, ${r.height / box.height})`;
    const ease = "cubic-bezier(0.22, 1, 0.36, 1)";
    const anims: Animation[] = [];
    if (from.dir === "in") {
      anims.push(
        sheet.animate(
          [
            { transform: at, opacity: 0, borderRadius: "1.2rem" },
            { transform: at, opacity: 0, offset: 0.28 },
            { transform: at, opacity: 1, offset: 0.36 },
            { transform: "none", opacity: 1 },
          ],
          { duration: PAD_OPEN_MS, easing: ease },
        ),
      );
      if (body.current) anims.push(body.current.animate([{ opacity: 0 }, { opacity: 0, offset: 0.55 }, { opacity: 1 }], { duration: PAD_OPEN_MS }));
      if (note)
        anims.push(
          note.animate(
            [
              { opacity: 0, transform: "perspective(40rem) rotateX(58deg) scale(0.92)" },
              { opacity: 1, transform: "perspective(40rem) rotateX(0deg) scale(1.12)", offset: 0.3 },
              { opacity: 1, transform: "perspective(40rem) rotateX(0deg) scale(1.18)", offset: 0.38 },
              { opacity: 0, transform: "perspective(40rem) rotateX(0deg) scale(1.3)", offset: 0.5 },
              { opacity: 0, transform: "none" },
            ],
            { duration: PAD_OPEN_MS, easing: "ease-out" },
          ),
        );
    } else {
      anims.push(
        sheet.animate(
          [
            { transform: "none", opacity: 1 },
            { transform: at, opacity: 1, offset: 0.7 },
            { transform: at, opacity: 0 },
          ],
          { duration: PAD_CLOSE_MS, easing: "cubic-bezier(0.4, 0, 0.2, 1)", fill: "forwards" },
        ),
      );
      if (note)
        anims.push(
          note.animate(
            [
              { opacity: 0, transform: "perspective(40rem) scale(1.15)" },
              { opacity: 0, transform: "perspective(40rem) scale(1.15)", offset: 0.6 },
              { opacity: 1, transform: "perspective(40rem) rotateX(0deg) scale(1)", offset: 0.75 },
              { opacity: 0, transform: "perspective(40rem) rotateX(58deg) scale(0.92)" },
            ],
            { duration: PAD_CLOSE_MS, easing: "ease-in", fill: "forwards" },
          ),
        );
      void anims[0]!.finished.then(
        () => setFrom(null),
        () => undefined,
      );
    }
    return () => anims.forEach((a) => a.cancel());
  }, [from]);

  return (
    <>
      {from ? <div ref={padEl} className="sg-pad" aria-hidden="true" style={{ left: from.rect.left, top: from.rect.top, width: from.rect.width, height: from.rect.height }} /> : null}
      <Glass as="aside" variant="thick" lens={lens} className="sg-sheet" role="dialog" aria-labelledby="sg-sheet-title" aria-hidden={!open} inert={!open} data-pad={from?.dir}>
        <div className="sg-grab" aria-hidden="true" />
        <div className="sg-body" ref={body}>
          {open ? children : null}
        </div>
      </Glass>
    </>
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
