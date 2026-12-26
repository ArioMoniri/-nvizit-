import "@testing-library/jest-dom/vitest";
import { afterEach, vi } from "vitest";
import { cleanup, configure } from "@testing-library/react";

// A loaded CI runner can take over 1 s (the library default) to render the first screen of a file; the waits
// still fail on a real miss, only later.
configure({ asyncUtilTimeout: 5000 });

const browser = typeof window !== "undefined";

afterEach(() => {
  if (browser) cleanup();
  vi.restoreAllMocks();
  if (browser) window.sessionStorage.clear();
});

// jsdom lacks these browser APIs used by the booth (BFF route tests run in the node environment).
if (browser && !window.matchMedia) {
  window.matchMedia = (query: string) =>
    ({ matches: false, media: query, onchange: null, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, dispatchEvent: () => false }) as MediaQueryList;
}
if (browser && !HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    this.removeAttribute("open");
  };
}

// The assistant "types" instantly in tests, and nothing is actually played.
if (browser) {
  const { chatTiming } = await import("@/chat/timing");
  chatTiming.typingMs = 0;
  chatTiming.reducedTypingMs = 0;
  HTMLMediaElement.prototype.play = function play(this: HTMLMediaElement) {
    setTimeout(() => this.dispatchEvent(new Event("ended")), 0);
    return Promise.resolve();
  };
  HTMLMediaElement.prototype.pause = function pause() {};
  Element.prototype.scrollIntoView ??= function scrollIntoView() {};
}

// v1.0.1: Glisse draws with ResizeObserver, canvas and SVG filters, none of which jsdom has. Unit tests see its
// Glass as a plain layer (the material itself is proven in the browsers by the e2e and its screenshots).
vi.mock("glisse", async () => {
  const React = await import("react");
  const Glass = React.forwardRef<HTMLDivElement, React.HTMLAttributes<HTMLDivElement>>(function Glass({ children, ...rest }, ref) {
    return React.createElement("div", { ...rest, ref, "data-glisse": "" }, children);
  });
  return { Glass };
});
