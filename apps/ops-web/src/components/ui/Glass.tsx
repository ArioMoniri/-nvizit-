import { createElement, forwardRef, type HTMLAttributes } from "react";

export type GlassVariant = "bar" | "float";

type Props = HTMLAttributes<HTMLElement> & {
  /** `bar`: the top bar (white at 72 %). `float`: drawers, menus, popovers, tooltips (white at 80 % and a shadow). */
  variant?: GlassVariant;
  as?: "div" | "header" | "section" | "aside" | "nav";
};

/**
 * The panel's one glass surface (owner decision 150): liquid glass on floating layers only, never on data.
 * Data inside sits on solid plates (`.ops-plate`). Without backdrop-filter, with reduced transparency or more
 * contrast it is a solid surface with a strong hairline (redesign.css).
 */
export const Glass = forwardRef<HTMLElement, Props>(function Glass({ variant = "float", as: Tag = "div", className, ...rest }, ref) {
  const cls = ["ops-glass", `ops-glass--${variant}`, className].filter(Boolean).join(" ");
  return createElement(Tag, { ...rest, ref, className: cls });
});
