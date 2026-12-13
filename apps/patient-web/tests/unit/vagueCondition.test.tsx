import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { I18nProvider } from "@/i18n/context";
import { EntryChips } from "@/chat/EntryChips";
import { toConfirmed, type EntryDraft } from "@/chat/entries";
import { ListEntry } from "@/lib/schemas";
import type { Lang } from "@/i18n";
import { tr } from "@/i18n/tr";
import { en } from "@/i18n/en";
import { ar } from "@/i18n/ar";
import { ru } from "@/i18n/ru";

/** Revision 14: a vague condition ("kalp", "tiroit") asks "Hangisi?" with the signed specific names and "Bilmiyorum". */

const kalp = ListEntry.parse({
  said: "kalp",
  heard: "kalp",
  name: "Kalp hastalığı",
  code: "heart",
  match: "exact",
  score: 1,
  status: "check",
  reason: "vague",
  suggestions: ["Koroner arter hastalığı", "Kalp yetmezliği", "Ritim bozukluğu", "Kalp kapak hastalığı"],
});

function chips(lang: Lang = "tr") {
  const onDone = vi.fn<(d: EntryDraft[]) => void>();
  render(
    <I18nProvider lang={lang}>
      <EntryChips entries={[kalp]} kind="conditions" voice={false} onDone={onDone} />
    </I18nProvider>,
  );
  return onDone;
}

describe("revision 14: vague condition follow-up", () => {
  it("the copy exists in every language", () => {
    for (const d of [tr, en, ar, ru]) expect(d.meds.whichCondition.length).toBeGreaterThan(3);
    expect(tr.meds.whichCondition.startsWith("Hangisi?")).toBe(true);
  });

  it("asks which one, never 'Bunu doğru mu duydum?', and a tapped name replaces the vague one", async () => {
    const onDone = chips();
    expect(screen.getByText(tr.meds.whichCondition)).toBeTruthy();
    expect(screen.queryByText(tr.meds.heard)).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Kalp yetmezliği" }));
    await userEvent.click(screen.getByRole("button", { name: tr.meds.done }));
    const [sent] = toConfirmed(onDone.mock.calls[0]![0]);
    expect(sent!.name).toBe("Kalp yetmezliği");
    expect(sent!.decision).toBe("corrected");
    expect(sent!.code).toBeNull();
  });

  it("'Bilmiyorum' keeps the vague condition as told", async () => {
    const onDone = chips();
    await userEvent.click(screen.getByRole("button", { name: tr.meds.dontKnow }));
    await userEvent.click(screen.getByRole("button", { name: tr.meds.done }));
    const [sent] = toConfirmed(onDone.mock.calls[0]![0]);
    expect([sent!.name, sent!.code, sent!.decision]).toEqual(["Kalp hastalığı", "heart", "confirmed"]);
  });

  it("works in Arabic", () => {
    chips("ar");
    expect(screen.getByText(ar.meds.whichCondition)).toBeTruthy();
  });
});

describe("revision 14: a vague condition in a yes/no reply", () => {
  it("is asked at once", async () => {
    const { hasVague } = await import("@/chat/entries");
    expect(hasVague([kalp], "conditions")).toBe(true);
    expect(hasVague([kalp], "medicines")).toBe(false);
    expect(hasVague([{ ...kalp, reason: null }], "conditions")).toBe(false);
  });
});
