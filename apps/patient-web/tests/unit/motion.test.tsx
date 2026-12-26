import { describe, expect, it } from "vitest";
import { readFileSync, readdirSync } from "node:fs";
import { resolve } from "node:path";
import { render, screen } from "@testing-library/react";
import { AnswerChecklist } from "@/components/AnswerChecklist";
import { readSchedule, READ_CHARS_PER_S } from "@/hooks/useReadProgress";
import { tr } from "@/i18n/tr";
import type { PatientSummary } from "@/lib/schemas";

/** Motion v2 (motion2.md, designer P8/P10): tokens, the booth's motion layer and the readback reading aid. */

const read = (p: string) => readFileSync(resolve(process.cwd(), p), "utf8");
const tokens = read("../../packages/ui/src/tokens.css");
const motionMd = read("../../packages/ui/MOTION.md");
const boothCss = readdirSync(resolve(process.cwd(), "src/app"))
  .filter((f) => f.endsWith(".css"))
  .map((f) => [f, read(`src/app/${f}`)] as const);
const motion = read("src/app/motion.css");

describe("motion tokens (packages/ui)", () => {
  it("adds the v2 tokens and keyframes; reduced motion collapses blur, rise and the sequence gap but keeps the 120 ms fade", () => {
    for (const tok of ["--ease-emph: cubic-bezier(.22, 1, .36, 1)", "--ease-exit:", "--blur-in: 6px", "--rise: 10px", "--stagger: 40ms", "--seq-gap: 160ms", "--dur-fade: 120ms"]) expect(tokens).toContain(tok);
    for (const k of ["@keyframes ov-enter", "@keyframes ov-swap-in", "@keyframes ov-swap-out", "@keyframes ov-fade-in"]) expect(tokens).toContain(k);
    const reduce = tokens.slice(tokens.indexOf("@media (prefers-reduced-motion: reduce)"), tokens.indexOf('[data-perf="lite"]'));
    expect(reduce).toContain("--blur-in: 0px");
    expect(reduce).toContain("--rise: 0px");
    expect(reduce).not.toContain("--dur-fade");
    expect(tokens).toMatch(/\[data-perf="lite"\] \{\s*--blur-in: 0px;/);
  });

  it("MOTION.md documents the section and the approved exception for progress-paced sequences", () => {
    expect(motionMd).toContain("### Entrance, sequence and swap (booth, v2)");
    expect(motionMd).toMatch(/Approved exception to rule 2/);
    expect(motionMd).toMatch(/never gates an action/);
    expect(motionMd).toMatch(/No confetti/);
  });
});

describe("booth motion layer (patient-web CSS)", () => {
  it("retires the overshoot: --ease-spring is only remapped to --ease-emph, never used", () => {
    expect(motion).toMatch(/\.pw-shell \{\s*--ease-spring: var\(--ease-emph\);/);
    for (const [f, css] of boothCss) expect(css.match(/var\(--ease-spring\)/g) ?? [], f).toEqual([]);
  });

  it("staggers 40 ms at most 6 items; no 60 ms cascades; no dashed borders; confetti only at the adult finish", () => {
    for (const [f, css] of boothCss) {
      expect(css, f).not.toMatch(/\* 60ms/);
      expect(css, f).not.toMatch(/\bdashed\b/);
      // Owner, 2026-12-26 (revising decisions 78/79): the one confetti burst is the stage's adult finish
      // (stage/celebrate.ts gates it); nowhere else, and only on its own layer.
      const lines = css.split("\n").filter((l) => /confetti/i.test(l));
      if (f !== "stage.css") expect(lines, f).toEqual([]);
      for (const l of lines) expect(l, f).toMatch(/\.sg-cele\[data-effect="confetti"\]|@keyframes sg-confetti|animation: sg-confetti |^\s*(\/\*|\*)/);
    }
    expect(boothCss.find(([f]) => f === "stage.css")![1]).toMatch(/@media \(prefers-reduced-motion: reduce\) \{\s*\.sg-cele\[data-effect="confetti"\] \{\s*display: none;/);
    const chips = read("src/app/chat-enhance.css");
    expect(chips).toContain("calc(var(--dur-1) + min(var(--i, 0), 5) * var(--stagger))");
  });

  it("feature-detected View Transitions and @starting-style with fallbacks; reduced motion keeps only ≤ 120 ms fades", () => {
    expect(motion).toContain("@supports (transition-behavior: allow-discrete)");
    expect(motion).toContain("@starting-style");
    expect(motion).toContain("@supports (view-transition-name: none)");
    expect(read("src/app/finish.css")).toContain("@keyframes fin-sheet-in");
    const reduced = [...motion.matchAll(/@media \(prefers-reduced-motion: reduce\) \{([\s\S]*?)\n\}/g)].map((m) => m[1]).join("\n");
    expect(reduced).toMatch(/ov-fade-in var\(--dur-fade\)/);
    expect(reduced).not.toMatch(/ov-enter|translate|scale\(/);
  });

  it("animates transform, opacity and filter only (no layout properties in the motion layer)", () => {
    const transitions = [...motion.matchAll(/transition(?:-property)?:\s*([^;]+);/g)].map((m) => m[1]!);
    for (const tr of transitions) expect(tr).not.toMatch(/\b(width|height|inline-size|block-size|top|left|margin|padding)\b/);
  });
});

const summary = {
  document_hash: "h",
  sections: [
    {
      section_id: "s",
      title_tr: "Şikayet",
      items: [
        { item_id: "a", label_tr: "Göğüs ağrısı", value_tr: "Var", status: "answered" },
        { item_id: "b", label_tr: "Ateş", value_tr: "", status: "skipped" },
        { item_id: "c", label_tr: "Bulantı", value_tr: "Yok", status: "answered" },
      ],
    },
  ],
} as unknown as PatientSummary;

describe("readback reading aid (P3)", () => {
  it("the schedule is cumulative at a slow reading pace", () => {
    expect(readSchedule(["abcdefghijk", "abcdefghijkabcdefghijk"])).toEqual([11 / READ_CHARS_PER_S, 33 / READ_CHARS_PER_S]);
  });

  it("rows are done, current or pending by the read index; without one the checklist is static as before", () => {
    const { rerender, container } = render(<AnswerChecklist summary={summary} t={tr} labelledBy="x" readIndex={1} />);
    const rows = [...container.querySelectorAll(".fin-checklist__row")];
    expect(rows.map((r) => r.getAttribute("data-read"))).toEqual(["done", "current", "pending"]);
    // The text carries the meaning; marks stay decorative.
    expect(screen.getByText("Atlandı")).toBeInTheDocument();
    for (const m of container.querySelectorAll(".fin-checklist__mark")) expect(m).toHaveAttribute("aria-hidden", "true");
    rerender(<AnswerChecklist summary={summary} t={tr} labelledBy="x" />);
    expect([...container.querySelectorAll(".fin-checklist__row")].map((r) => r.getAttribute("data-read"))).toEqual([null, null, null]);
    expect(container.querySelector(".fin-checklist")).not.toHaveAttribute("data-reading");
  });
});
