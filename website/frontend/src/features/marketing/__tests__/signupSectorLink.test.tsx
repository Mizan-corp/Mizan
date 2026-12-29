// @vitest-environment jsdom
// A `?sector=` link to sign-up carries its activity on to the setup step (PLAN E1-08); it was dropped
// between the two pages, so the step always opened on retail.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, configure, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";

vi.mock("@/lib/sound", () => ({ sound: { click: vi.fn(), error: vi.fn(), success: vi.fn() } }));
vi.mock("@app/analytics", () => ({ track: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get: async () => ({ free: true }) } }));

import { LangScope } from "@app/seo/LocaleLink";
import SignupPage from "../SignupPage";

configure({ asyncUtilTimeout: 15_000 }); // a busy machine draws slowly

afterEach(() => {
  cleanup();
  sessionStorage.clear();
});

function Setup() {
  const { pathname, search } = useLocation();
  return <p>{`setup ${pathname}${search}`}</p>;
}

describe("sign-up's link to the setup step", () => {
  it.each([
    ["/signup?sector=paint", "setup /onboarding?sector=paint"],
    ["/signup?sector=a%26b%3Dc", "setup /onboarding?sector=a%26b%3Dc"],
    ["/signup?utm_source=x", "setup /onboarding"],
    ["/signup", "setup /onboarding"],
    ["/en/signup?sector=paint", "setup /en/onboarding?sector=paint"],
    ["/en/signup", "setup /en/onboarding"],
  ])("%s goes on to %s", async (from, to) => {
    const { container } = render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={[from]}>
          <LangScope lang={from.startsWith("/en") ? "en" : "ar"}>
            <Routes>{["", "/en"].flatMap((en) => [
              <Route key={`${en}s`} path={`${en}/signup`} element={<SignupPage />} />, <Route key={`${en}o`} path={`${en}/onboarding`} element={<Setup />} />])}</Routes>
          </LangScope>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const fill = (id: string, value: string) => fireEvent.change(container.querySelector(`#${id}`)!, { target: { value } });
    fill("reg-fullname", "Mona"); fill("reg-username", "mona_ali"); fill("reg-email", "mona@example.com");
    fill("reg-phone", "01001234567"); fill("reg-password", "Pass12345!");
    fireEvent.submit(container.querySelector("form")!);
    expect(await screen.findByText(to)).toBeTruthy();
  });
});
