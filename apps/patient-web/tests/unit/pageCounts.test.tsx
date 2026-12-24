import { describe, expect, it, vi } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { PageCounts } from "@/chat/widgets";
import { I18nProvider } from "@/i18n/context";
import { tr } from "@/i18n/tr";
import { Question } from "@/lib/schemas";
import { pageAnswers } from "@/stage/pageCounts";

// Pack revision 41 (owner decision 214): the children questions on one screen.
const page = {
  id: "p_children",
  text_tr: "Kaç kız, kaç erkek?",
  help_tr: "Yoksa sıfır diyebilirsiniz.",
  items: [
    { item_id: "children_daughters", label_tr: "Kız", min: 0, max: 15 },
    { item_id: "children_sons", label_tr: "Erkek", min: 0, max: 15 },
  ],
};

describe("PageCounts (pack revision 41)", () => {
  it("shows the signed lines and gives every count with one Tamam", async () => {
    const onDone = vi.fn();
    render(
      <I18nProvider lang="tr">
        <PageCounts page={page} onDone={onDone} />
      </I18nProvider>,
    );
    expect(screen.getByText("Kaç kız, kaç erkek?")).toBeTruthy();
    expect(screen.getByText("Yoksa sıfır diyebilirsiniz.")).toBeTruthy();
    const [girls, boys, ...rest] = screen.getAllByRole("button", { name: tr.chat.stepperMore });
    expect(rest).toHaveLength(0);
    if (!girls || !boys) throw new Error("two counters");
    await userEvent.click(girls);
    await userEvent.click(girls);
    await userEvent.click(boys);
    await userEvent.click(screen.getByRole("button", { name: new RegExp(tr.chat.done) }));
    expect(onDone).toHaveBeenCalledWith({ children_daughters: 2, children_sons: 1 });
  });

  it("starts at zero and never goes below the item's minimum", async () => {
    const onDone = vi.fn();
    render(
      <I18nProvider lang="tr">
        <PageCounts page={page} onDone={onDone} />
      </I18nProvider>,
    );
    for (const less of screen.getAllByRole("button", { name: tr.chat.stepperLess })) expect((less as HTMLButtonElement).disabled).toBe(true);
    await userEvent.click(screen.getByRole("button", { name: new RegExp(tr.chat.done) }));
    expect(onDone).toHaveBeenCalledWith({ children_daughters: 0, children_sons: 0 });
  });

  it("reads a question with or without a page (older api)", () => {
    const base = { item_id: "x", kind: "yes_no", text_tr: "", help_tr: null, options: [], unit: null, allow_skip: false, allow_unknown: true, tier: "T1" };
    expect(Question.parse(base).page).toBeUndefined();
    expect(Question.parse({ ...base, page }).page?.items.map((i) => i.label_tr)).toEqual(["Kız", "Erkek"]);
  });

  it("records 0 and 0 after Evet as not answered, any other counts as given", () => {
    expect(pageAnswers({ children_daughters: 0, children_sons: 0 })).toEqual({ children_daughters: "unknown", children_sons: "unknown" });
    expect(pageAnswers({ children_daughters: 0, children_sons: 2 })).toEqual({ children_daughters: 0, children_sons: 2 });
    expect(pageAnswers({ children_daughters: 1, children_sons: 0 })).toEqual({ children_daughters: 1, children_sons: 0 });
  });
});

describe("PageCounts on the stage (pack revision 41)", () => {
  const css = readFileSync(resolve(__dirname, "../../src/app/stage.css"), "utf-8");
  const block = (sel: string) => css.slice(css.indexOf(`${sel} {`), css.indexOf("}", css.indexOf(`${sel} {`)));
  it("styles only its own container: the reset and every other chip are as before", () => {
    expect(css).toContain(".stg :where(button:not(.ov-btn)) {");
    expect(css).not.toMatch(/^\.stg \.pw-chip\b/m);
    expect(css).not.toMatch(/^\.stg \.pw-stepper__btn\b/m);
  });
  it("gives 64 x 64 keys with 8px gaps, one label column and a primary Tamam", () => {
    expect(block(".stg .pw-pagecounts .pw-stepper__btn")).toMatch(/width: 64px;[\s\S]*height: 64px;/);
    const row = block(".stg .pw-pagecounts .pw-stepper");
    expect(row).toContain("grid-template-columns: 7.5rem 64px calc(var(--t-xl) * 1.5) 64px;");
    expect(row).toContain("gap: 8px;");
    expect(block(".stg .pw-pagecounts > .pw-chip--primary")).toContain("background: var(--sg-accent);");
  });
  it("puts the label above its row on a narrow screen", () => {
    const narrow = css.slice(css.indexOf("@media (max-width: 480px) {\n  .stg .pw-pagecounts"));
    expect(narrow).toContain("grid-template-columns: 64px calc(var(--t-xl) * 1.5) 64px;");
    // the row's three columns (boothPolish: no "1 / -1" in the stage stylesheet)
    expect(narrow).toContain("grid-column: 1 / 4;");
    expect(css).toContain('.sg-dock[data-d="card"] .sg-card:has(> .pw-pagecounts),');
  });
  it("shows the help line in Arabic too", () => {
    render(
      <I18nProvider lang="ar">
        <PageCounts page={{ ...page, text_tr: "كم ابنةً وكم ابنًا؟", help_tr: "إن لم يوجد، يمكنكم قول صفر." }} onDone={() => undefined} />
      </I18nProvider>,
    );
    expect(screen.getByText("إن لم يوجد، يمكنكم قول صفر.")).toBeTruthy();
  });
});
