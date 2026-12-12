import { afterEach, describe, expect, it, vi } from "vitest";
vi.mock("server-only", () => ({}));
const { env } = await import("../../src/server/env");

describe("research flag", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("is on only when enabled and an ethics approval reference is set (same rule as the api)", () => {
    vi.stubEnv("RESEARCH_ENABLED", "true");
    vi.stubEnv("ETHICS_APPROVAL_REF", "");
    expect(env.researchEnabled()).toBe(false);
    vi.stubEnv("ETHICS_APPROVAL_REF", "  ");
    expect(env.researchEnabled()).toBe(false);
    vi.stubEnv("ETHICS_APPROVAL_REF", "23987618");
    expect(env.researchEnabled()).toBe(true);
    vi.stubEnv("RESEARCH_ENABLED", "false");
    expect(env.researchEnabled()).toBe(false);
  });
});

describe("lean confirmation flag (ONVIZIT_LEAN_CONFIRM)", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("is on by default (signed) and off only for an explicit off/false/0", () => {
    vi.stubEnv("ONVIZIT_LEAN_CONFIRM", "");
    expect(env.leanConfirm()).toBe(true);
    for (const off of ["off", "false", "0", " OFF "]) {
      vi.stubEnv("ONVIZIT_LEAN_CONFIRM", off);
      expect(env.leanConfirm(), off).toBe(false);
    }
    for (const on of ["on", "true", "1", " ON "]) {
      vi.stubEnv("ONVIZIT_LEAN_CONFIRM", on);
      expect(env.leanConfirm(), on).toBe(true);
    }
  });
});
