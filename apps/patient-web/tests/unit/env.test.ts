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
