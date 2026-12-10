"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { usePrefersReducedMotion } from "../motion";
import { cx } from "../internal/cx";

export type QuestionStageProps = {
  /** Changes when the question changes (question id). */
  stepKey: string | number;
  /** 1 = forward (next question), -1 = back (edit a previous answer). */
  direction?: 1 | -1;
  /** RED takeover: swap instantly with no motion. */
  immediate?: boolean;
  children: ReactNode;
  className?: string;
};

type Leaving = { key: string | number; node: ReactNode; dir: 1 | -1 };

/**
 * Shared-element style question transition, CSS only: the card frame stays put while the old
 * content slides out and fades (220 ms) and the new content springs in (420 ms). Both layers
 * share one grid cell, so nothing jumps. The app moves focus to the new question heading.
 */
export function QuestionStage({ stepKey, direction = 1, immediate = false, children, className }: QuestionStageProps) {
  const reduced = usePrefersReducedMotion();
  const [shown, setShown] = useState(stepKey);
  const [leaving, setLeaving] = useState<Leaving | null>(null);
  const committed = useRef<ReactNode>(children);

  if (shown !== stepKey) {
    setShown(stepKey);
    setLeaving(immediate || reduced ? null : { key: shown, node: committed.current, dir: direction });
  }

  useEffect(() => {
    committed.current = children;
  });

  useEffect(() => {
    if (!leaving) return;
    const t = window.setTimeout(() => setLeaving(null), 420);
    return () => window.clearTimeout(t);
  }, [leaving]);

  return (
    <div className={cx("ov-stage", className)} data-dir={leaving?.dir ?? direction}>
      {leaving ? (
        <div key={`leaving-${leaving.key}`} className="ov-stage__slide is-leaving" aria-hidden="true" inert>
          {leaving.node}
        </div>
      ) : null}
      <div key={stepKey} className={cx("ov-stage__slide", leaving && "is-entering")}>
        {children}
      </div>
    </div>
  );
}
