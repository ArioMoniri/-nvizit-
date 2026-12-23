"use client";
import { GlassDialog, type GlassDialogProps } from "@/stage/GlassUi";

/**
 * Minimal modal dialog on the native <dialog> element (focus trap handled by the browser), drawn on the
 * booth's glass + squircle system (stage/GlassUi.tsx).
 * `dismissible={false}`: Escape and backdrop taps do nothing; only the dialog's own buttons close it.
 */
export function Dialog(props: GlassDialogProps) {
  return <GlassDialog {...props} />;
}
