"use client";
import { Card as BaseCard, type CardProps } from "@onvizit/ui";

/** A content card of the console: the shared card on the panel's surface (radius lg, elevation 1). */
export function Card({ className, ...rest }: CardProps) {
  return <BaseCard className={["ops-card", className].filter(Boolean).join(" ")} {...rest} />;
}
