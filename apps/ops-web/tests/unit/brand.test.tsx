import { render, screen } from "@testing-library/react";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { resetFrameGuard } from "@onvizit/ui/brand";
import { LoginCard } from "@/components/LoginCard";
import { I18nProvider } from "@/onprem/i18n";
import { SignIn } from "@/onprem/SignIn";

vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(), usePathname: () => "/" }));

/**
 * Owner decision 156 in the admin panel: the Ö-orb logo on the sign-in cards and in the side bar, the
 * halo around the sign-in card, the orb icons; no earlier Önvizit mark (the gear tile, the plain Keycloak
 * orb) is left. Vivax's mark and name are the company's and are outside this check.
 */
const APP = resolve(__dirname, "../..");
const ROOT = resolve(APP, "../..");
const INFO = { scheme: "https" as const, warnings: [], server_time: new Date().toISOString() };

afterEach(() => {
  delete window.__ONVIZIT_ORB__;
  resetFrameGuard();
});

describe("the sign-in cards", () => {
  it("the pod's sign-in: the Ö-orb wordmark and the halo around its card", () => {
    window.__ONVIZIT_ORB__ = "full";
    const { container } = render(
      <I18nProvider initial="tr">
        <SignIn info={INFO} navigate={vi.fn()} />
      </I18nProvider>,
    );
    expect(screen.getByRole("img", { name: "Önvizit" })).toBeTruthy();
    // The orb of the logo turns (BrandOrb), and the card has the living halo (a morphing edge, a shifting tint).
    expect(container.querySelectorAll(".onp-signin__brand .ob-o .ob-orb")).toHaveLength(3);
    const halo = container.querySelector(".ops-login__card > .ops-login__halo")!;
    expect(halo.hasAttribute("data-hollow")).toBe(true);
    expect(halo.getAttribute("aria-hidden")).toBe("true");
    expect(halo.querySelectorAll('animate[attributeName="d"]')).toHaveLength(3);
    expect(halo.querySelectorAll('animate[attributeName="stop-color"]')).toHaveLength(3);
    expect(container.querySelector(".onp-signin__mark")).toBeNull();
  });

  it("the console's sign-in: the same logo and halo; still under reduced motion", () => {
    window.__ONVIZIT_ORB__ = "full";
    document.documentElement.dataset.motion = "reduce";
    const { container } = render(<LoginCard reason={undefined} back="/" />);
    expect(screen.getByRole("img", { name: "Önvizit" })).toBeTruthy();
    const halo = container.querySelector(".ops-login__card > .ops-login__halo")!;
    expect(halo.hasAttribute("data-still")).toBe(true);
    expect(halo.querySelectorAll("animate, animateTransform")).toHaveLength(0);
    for (const o of container.querySelectorAll(".ob-orb")) expect(o.hasAttribute("data-still")).toBe(true);
    delete document.documentElement.dataset.motion;
  });
});

describe("English labels are English", () => {
  it("the page's language is set before the first paint, so uppercase never makes 'DİRECTİON'", () => {
    document.documentElement.lang = "tr";
    render(
      <I18nProvider initial="en">
        <p>Administration</p>
      </I18nProvider>,
    );
    // A layout effect: already set when render returns (an effect would leave one frame under lang="tr").
    expect(document.documentElement.lang).toBe("en");
    // The side menu's group labels are sentence case (on-site spec B): no uppercase transform anywhere.
    const css = readFileSync(resolve(APP, "src/app/redesign2.css"), "utf8");
    expect(css).toMatch(/\.onp-nav__heading \{[^}]*text-transform: none/);
    expect(readFileSync(resolve(APP, "src/onprem/PanelNav.tsx"), "utf8")).toMatch(/className="onp-nav__heading"/);
  });
});

function files(dir: string): string[] {
  if (!existsSync(dir)) return [];
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    return statSync(p).isDirectory() ? files(p) : [p];
  });
}

describe("brand assets", () => {
  const SCAN = ["apps/ops-web/src", "apps/ops-web/public", "infra/keycloak/themes/onvizit"];
  /** Vivax's own assets, never changed by the Önvizit logo work (none are in these folders today). */
  const VIVAX = /vivax/i;
  const all = SCAN.flatMap((d) => files(resolve(ROOT, d))).filter((p) => !VIVAX.test(relative(ROOT, p)));

  it("no file or reference of an earlier Önvizit mark remains", () => {
    const OLD = [/onp-signin__mark/, /onv-brand__orb/, /--orb:/, /ops-brand__mark" aria-hidden="true">\s*<NavIcon/, /M20 1\.5c10\.6 0 18\.5 2\.9 18\.5 18\.5/];
    const hits = all
      .filter((p) => /\.(tsx?|css|ftl|svg|properties)$/.test(p))
      .flatMap((p) => {
        const text = readFileSync(p, "utf8");
        return OLD.filter((re) => re.test(text)).map((re) => `${relative(ROOT, p)}: ${re}`);
      });
    expect(hits).toEqual([]);
    const logos = all.filter((p) => /(logo|brandmark|squircle)[^/]*\.(png|svg|jpe?g|webp|ico)$/i.test(p));
    expect(logos.map((p) => relative(ROOT, p))).toEqual([]);
  });

  it("the panel's and the cloud sign-in's icons are the orb", () => {
    for (const f of ["favicon.svg", "favicon.ico", "apple-touch-icon.png", "brand/orb-icon.svg"]) expect(existsSync(resolve(APP, "public", f)), f).toBe(true);
    const layout = readFileSync(resolve(APP, "src/app/layout.tsx"), "utf8");
    expect(layout).toContain('"/favicon.svg"');
    const kc = resolve(ROOT, "infra/keycloak/themes/onvizit/login");
    expect(readFileSync(resolve(kc, "template.ftl"), "utf8")).toContain('aria-label="Önvizit"');
    expect(readFileSync(resolve(kc, "resources/img/favicon.svg"), "utf8")).toContain("#A8EBDD");
  });

  it("the Vivax mark and name are left as they are", () => {
    expect(existsSync(resolve(ROOT, "packages/protocols/src/onvizit_protocols/card_assets/vivax-mark.png"))).toBe(true);
  });
});
