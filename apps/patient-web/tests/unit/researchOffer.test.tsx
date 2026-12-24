import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import ConsentScreen from "@/screens/ConsentScreen";
import { SessionState, type BoothContext } from "@/lib/schemas";
import { tr } from "@/i18n/tr";
import type { ScreenProps } from "@/booth/types";
import ctx from "../fixtures/context_session.json";
import consentState from "../fixtures/states/consent.json";

/**
 * Owner choice B (2026-12-24): the research tick shows only where the server offers research for the session.
 * A test patient's session is offered it only with research.allow_test_patients on; otherwise the tick is
 * hidden, so tapping it can never silently do nothing.
 */
const booth = { ...(ctx as BoothContext), features: { research_enabled: true } };

function show(offered: boolean | undefined) {
  const state = SessionState.parse({ ...structuredClone(consentState), ...(offered === undefined ? {} : { research_offered: offered }) });
  const props = { sessionId: "s", state, booth, act: vi.fn(), refresh: vi.fn(), busy: false, mode: "typed" } as unknown as ScreenProps;
  render(<ConsentScreen {...props} />);
}

describe("the research tick", () => {
  it("shows where the server offers research", () => {
    show(true);
    expect(screen.getByText(tr.consent.scopeResearch)).toBeInTheDocument();
  });
  it("is hidden on a session the server does not offer it (a test patient, setting off)", () => {
    show(false);
    expect(screen.queryByText(tr.consent.scopeResearch)).toBeNull();
  });
  it("an older api that does not say: the booth's research switch decides", () => {
    show(undefined);
    expect(screen.getByText(tr.consent.scopeResearch)).toBeInTheDocument();
  });
});
