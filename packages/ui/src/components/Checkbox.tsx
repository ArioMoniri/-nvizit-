"use client";
import { forwardRef, useId, type InputHTMLAttributes, type ReactNode } from "react";
import { Icon } from "../internal/icons";
import { cx } from "../internal/cx";

export type CheckboxProps = Omit<InputHTMLAttributes<HTMLInputElement>, "type" | "size"> & {
  label: ReactNode;
  description?: ReactNode;
  size?: "md" | "lg";
};

/** Native checkbox with a 44 px (booth: 64 px) hit row and visible focus ring. */
export const Checkbox = forwardRef<HTMLInputElement, CheckboxProps>(function Checkbox({ label, description, size = "md", className, id, ...rest }, ref) {
  const autoId = useId();
  const inputId = id ?? autoId;
  const descId = `${inputId}-desc`;
  return (
    <label className={cx("ov-check", `ov-check--${size}`, className)} htmlFor={inputId}>
      <input ref={ref} id={inputId} type="checkbox" className="ov-check__input" aria-describedby={description ? descId : undefined} {...rest} />
      <span className="ov-check__box" aria-hidden="true">
        <Icon name="check" size={size === "lg" ? 20 : 16} />
      </span>
      <span className="ov-check__text">
        <span className="ov-check__label">{label}</span>
        {description ? (
          <span id={descId} className="ov-check__desc">
            {description}
          </span>
        ) : null}
      </span>
    </label>
  );
});
