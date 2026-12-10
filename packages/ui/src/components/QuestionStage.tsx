"use client";
import type { ReactNode } from "react";
import { AnimatePresence, motion } from "motion/react";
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
 * Shared-element style question transition: the card keeps its frame while content slides
 * and fades (spring, ~380 ms). Moves focus target via `data-autofocus` children is left to the app.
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
    <motion.div className={cx("ov-stage", className)} layout={!reduced} transition={{ layout: { type: "spring", stiffness: 380, damping: 34 } }}>
      <AnimatePresence mode="popLayout" initial={false} custom={direction}>
        <motion.div
          key={stepKey}
          className="ov-stage__slide"
          custom={direction}
          variants={questionVariants(reduced)}
          initial="enter"
          animate="center"
          exit="exit"
        >
          {children}
        </motion.div>
      </AnimatePresence>
    </motion.div>
  );
}
