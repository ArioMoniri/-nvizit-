"use client";
/**
 * Keyboard-first entry (on-site spec 7983156093 D): while no field has the focus and no Ctrl/⌘/Alt is held, a
 * printable key goes to the next empty field of the form, in order (kullanıcı adı → şifre → doğrulama kodu),
 * and that first character is kept, never lost. While a field has the focus nothing is taken, so typing,
 * pasting and a password manager's autofill work as always. A digits-only field (inputmode=numeric) takes
 * digits only. A key taken here is marked handled, so the panel's own shortcuts leave it alone.
 */
import { useEffect, type RefObject } from "react";

const FIELDS = "input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=file]):not([disabled]):not([readonly]), textarea:not([disabled]):not([readonly])";

/** Whether the focus is in something that takes keys itself (a field, an editable area, a select). */
export function inField(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el || !el.tagName) return false;
  return el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName);
}

/** Writes `text` at the end of a React-controlled field, as if it had been typed there. */
export function typeInto(el: HTMLInputElement | HTMLTextAreaElement, text: string): void {
  const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  const set = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  set?.call(el, el.value + text);
  el.dispatchEvent(new Event("input", { bubbles: true }));
  const n = el.value.length;
  try {
    el.setSelectionRange(n, n);
  } catch {
    // a field type without a selection (none of ours)
  }
}

/** The next empty field of `box` a key `key` can go to (in document order), or null. */
export function nextEmptyField(box: ParentNode, key: string): HTMLInputElement | HTMLTextAreaElement | null {
  for (const el of box.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>(FIELDS)) {
    if (el.value !== "") continue;
    if (el.closest("[hidden], [inert], [aria-hidden='true']")) continue;
    if (el.inputMode === "numeric" && !/^\d$/.test(key)) return null; // the next field takes digits only
    return el;
  }
  return null;
}

/** Sends keys typed outside any field to the next empty field inside `box`. */
export function useTypeAnywhere(box: RefObject<HTMLElement | null>, enabled = true): void {
  useEffect(() => {
    if (!enabled) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
      if (e.key.length !== 1 || inField(e.target) || inField(document.activeElement)) return;
      if ((e.target as HTMLElement | null)?.closest?.("[role=dialog], [role=menu], [role=listbox]")) return;
      const root = box.current;
      if (!root) return;
      const field = nextEmptyField(root, e.key);
      if (!field) return;
      e.preventDefault();
      field.focus();
      typeInto(field, e.key);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [box, enabled]);
}

/** Submits the code field's form once it holds six digits and every other field of the form is filled. */
export function submitWhenComplete(input: HTMLInputElement, digits: string): void {
  if (digits.length !== 6) return;
  const form = input.form;
  if (!form) return;
  const others = [...form.querySelectorAll<HTMLInputElement>("input:not([type=hidden]):not([type=checkbox]):not([disabled])")].filter((el) => el !== input);
  if (others.some((el) => el.required && el.value === "")) return;
  // After React has drawn the sixth digit, so the submit handler reads the whole code.
  window.setTimeout(() => form.requestSubmit(), 0);
}
