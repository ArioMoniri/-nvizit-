import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { I18nProvider } from "@/i18n/context";
import { EntryChips } from "@/chat/EntryChips";
import { applyToText, clarifyNote, optionLabel, toConfirmed, type EntryDraft } from "@/chat/entries";
import { ClarifyStep, ListEntry, type ClarifyTap } from "@/lib/schemas";
import { DICTS, LANGS, type Lang } from "@/i18n";
import { tr } from "@/i18n/tr";

/**
 * Medicine clarification chips (ONVIZIT_MED_CLARIFY): a name the lexicon did not hit exactly opens lexicon names
 * to pick and "Ne için kullanıyorsunuz?"; "Bilmiyorum" ends it; what the patient told rides with the answer's
 * text; the taps go to the api, which recomputes them. Every word is catalogue copy or a lexicon name.
 */

const entry = (e: Partial<ListEntry> & { said: string }): ListEntry =>
  ListEntry.parse({ name: null, match: "unknown", score: 0, status: "unknown", ...e });

const glif = entry({ said: "glif", heard: "glif", reason: "no_name", clarify: "dig" });
const beloc = entry({ said: "Beloc", heard: "Beloc", name: "Beloc", ingredient: "metoprolol", match: "exact", score: 1, status: "ok", clarify: "verify" });

const options = ClarifyStep.parse({ kind: "options", options: [{ name: "Glifor", ingredient: "metformin" }], max_turns: 5 });
const indication = ClarifyStep.parse({
  kind: "question",
  question: "indication",
  choices: { answer: ["blood_pressure", "diabetes", "other"] },
  max_turns: 5,
});
const done = (name: string | null, outcome = "picked") =>
  ClarifyStep.parse({ kind: "done", outcome, max_turns: 5, result: { outcome, name, ingredient: name ? "metformin" : null } });

function chips(entries: ListEntry[], fetchStep: (e: ListEntry, m: "dig" | "verify", h: readonly ClarifyTap[]) => Promise<ClarifyStep>, lang: Lang = "tr") {
  const onDone = vi.fn<(d: EntryDraft[]) => void>();
  render(
    <I18nProvider lang={lang}>
      <EntryChips entries={entries} kind="medicines" voice={false} onDone={onDone} clarify={vi.fn(fetchStep)} />
    </I18nProvider>,
  );
  return onDone;
}

describe("medicine clarification chips", () => {
  it("offers the lexicon name for a partial name, asks what it is for, and keeps the pick", async () => {
    const seen: ClarifyTap[][] = [];
    const onDone = chips([glif], async (_e, _m, h) => {
      seen.push([...h]);
      return h.length === 0 ? options : h.length === 1 ? indication : done("Glifor");
    });
    expect(await screen.findByText(tr.medClarify.confirmOne)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Glifor (metformin)" }));
    expect(await screen.findByText(tr.medClarify.questions.indication)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: tr.medClarify.indication.diabetes }));
    const go = await screen.findByRole("button", { name: tr.meds.done });
    await waitFor(() => expect(go).toBeEnabled());
    await userEvent.click(go);
    const [drafts] = onDone.mock.calls[0]!;
    expect(drafts[0]!.decision).toBe("picked");
    expect(drafts[0]!.name).toBe("Glifor");
    expect(seen[2]).toEqual([
      { step: "options", offered: ["metformin"], answer: "metformin" },
      { step: "question", id: "indication", answer: "diabetes" },
    ]);
    const [sent] = toConfirmed(drafts);
    expect(sent!.decision).toBe("picked");
    expect(sent!.clarify?.history).toHaveLength(2);
    expect(applyToText("glif", drafts, tr)).toBe("Glifor (glif; Ne için: Şeker)");
  });

  it("'Bilmiyorum' ends it gracefully: the patient's words, never a confirmed medicine", async () => {
    const onDone = chips([glif], async (_e, _m, h) => (h.length === 0 ? options : done(null, "dont_know")));
    await screen.findByText(tr.medClarify.confirmOne);
    await userEvent.click(screen.getByRole("button", { name: tr.medClarify.dontKnow }));
    const go = await screen.findByRole("button", { name: tr.meds.done });
    await waitFor(() => expect(go).toBeEnabled());
    await userEvent.click(go);
    const [drafts] = onDone.mock.calls[0]!;
    expect(drafts[0]!.decision).toBe("dont_know");
    expect(toConfirmed(drafts)[0]!.name).toBeNull();
  });

  it("an exact hit asks 'what is it for?' after 'Evet'", async () => {
    const onDone = chips([beloc], async (_e, mode, h) => {
      expect(mode).toBe("verify");
      return h.length === 0 ? indication : done("Beloc");
    });
    await userEvent.click(await screen.findByRole("button", { name: tr.meds.yes }));
    await userEvent.click(await screen.findByRole("button", { name: tr.medClarify.indication.blood_pressure }));
    const go = await screen.findByRole("button", { name: tr.meds.done });
    await waitFor(() => expect(go).toBeEnabled());
    await userEvent.click(go);
    expect(onDone.mock.calls[0]![0][0]!.decision).toBe("confirmed");
  });

  it("'Adını yazayım' and an api failure go back to typing the name", async () => {
    chips([glif], async () => {
      throw new Error("down");
    });
    expect(await screen.findByText(tr.meds.typeName)).toBeInTheDocument();
  });

  it("the unidentified medicine's text carries what the patient told, in the session language", () => {
    const history: ClarifyTap[] = [
      { step: "question", id: "indication", answer: "blood_pressure" },
      { step: "question", id: "times", answer: "1" },
      { step: "question", id: "timing", answer: { when: ["morning"], food: "fasting" } },
      { step: "question", id: "prescriber", answer: "cardiology" },
    ];
    expect(clarifyNote(history, tr)).toBe("Ne için: Tansiyon; Günde 1; sabah, aç karnına; Yazan: Kardiyoloji");
    const d: EntryDraft = {
      entry: entry({ said: "beyaz küçük hap", heard: "beyaz küçük hap" }),
      decision: "dont_know",
      name: null,
      clarify: { mode: "dig", history, outcome: "cap", name: null, ingredient: null },
    };
    expect(applyToText("beyaz küçük hap", [d], tr)).toBe("beyaz küçük hap (Ne için: Tansiyon; Günde 1; sabah, aç karnına; Yazan: Kardiyoloji)");
    expect(optionLabel({ name: "metformin", ingredient: "metformin" })).toBe("metformin");
  });

  it("every question and option has text in tr, en, ar and ru", () => {
    const keys = (o: object, p = ""): string[] => Object.entries(o).flatMap(([k, v]) => (typeof v === "object" ? keys(v, `${p}${k}.`) : [`${p}${k}`]));
    const want = keys(tr.medClarify).sort();
    for (const lang of LANGS) {
      const dict = DICTS[lang].medClarify;
      expect(keys(dict).sort(), lang).toEqual(want);
      for (const k of want) {
        const v = k.split(".").reduce<unknown>((n, part) => (n as Record<string, unknown>)[part], dict);
        expect(typeof v === "string" && v.trim().length > 0, `${lang} ${k}`).toBe(true);
      }
    }
  });
});
