// @vitest-environment jsdom
// Sign-up on a phone (28 Dec 2026): the form was under a full screen of brand panel, the analytics
// question floated over its fields, and in Arabic the email ran under its own icon.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

vi.mock("@/lib/sound", () => ({ sound: { click: vi.fn(), error: vi.fn(), success: vi.fn() } }));
vi.mock("@app/analytics", () => ({ track: vi.fn(), trackPageView: vi.fn(), trackContactClicks: vi.fn() }));
vi.mock("@app/analytics/consent", () => ({ useConsentBanner: () => ({ open: true, consent: null }), setConsent: vi.fn(), startAnalyticsConsent: vi.fn() }));

import { SiteEffects } from "@app/seo/SiteEffects";
import SignupPage from "../SignupPage";

beforeEach(() => vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} })));
afterEach(cleanup);

function open(path: string, page: React.ReactNode) {
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={[path]}>{page}<SiteEffects /></MemoryRouter></QueryClientProvider>);
}
const consents = () => screen.queryAllByRole("region", { name: /Google Analytics/ });

describe("sign-up on a phone", () => {
  it("keeps the consent question in the page, never floating over the form", () => {
    open("/signup", <SignupPage />);
    expect(consents().length).toBeGreaterThan(0);
    for (const box of consents()) expect(box.className).not.toContain("fixed");
  });

  it.each(["/en/signup", "/onboarding", "/en/onboarding"])("nothing floats on %s", (path) => {
    open(path, null);
    expect(consents()).toHaveLength(0);
  });

  it("still floats everywhere else", () => {
    open("/pricing", null);
    expect(consents()).toHaveLength(1);
    expect(consents()[0].className).toContain("fixed");
  });

  it("puts each Latin field and its icon in one left-to-right box", () => {
    open("/signup", <SignupPage />);
    for (const id of ["reg-username", "reg-email", "reg-phone", "reg-password"]) {
      const input = document.getElementById(id)!;
      expect(input.closest("[dir]")!.getAttribute("dir"), id).toBe("ltr");
      expect(input.parentElement!.querySelector("svg")!.closest("[dir]"), id).toBe(input.closest("[dir]"));
    }
  });
});
