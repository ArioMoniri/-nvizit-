"use client";
import type { ReactNode } from "react";
import { AnimatePresence, m } from "motion/react";
import { MotionScope } from "../internal/MotionScope";
import { questionVariants, usePrefersReducedMotion } from "../motion";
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

/**
 * Shared-element style question transition: the card frame stays put while its content slides
 * and fades (spring, ~380 ms). The app moves focus to the new question heading after the swap.
 */
export function QuestionStage({ stepKey, direction = 1, immediate = false, children, className }: QuestionStageProps) {
  const reduced = usePrefersReducedMotion();
  if (immediate) {
    return (
      <div className={cx("ov-stage", className)}>
        <div key={stepKey} className="ov-stage__slide">
          {children}
        </div>
      </div>
    );
  }
  return (
    <div className={cx("ov-stage", className)}>
      <MotionScope>
        <AnimatePresence mode="popLayout" initial={false} custom={direction}>
          <m.div key={stepKey} className="ov-stage__slide" custom={direction} variants={questionVariants(reduced)} initial="enter" animate="center" exit="exit">
            {children}
          </m.div>
        </AnimatePresence>
      </MotionScope>
    </div>
  );
}
