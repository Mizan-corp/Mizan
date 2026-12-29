// @vitest-environment jsdom
// In Settings their list takes the menu's place, whichever layout one chose, and its arrow goes back to
// the screen of the work one came from.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { Link, MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/stores/auth", () => {
  const session = { token: "t", user: { id: "u1", full_name: "Ahmed", roles: [] }, tenant: { id: "t1", slug: "shop", name: "محل النور" }, can: () => false, setUser: vi.fn() };
  return { useAuth: Object.assign((sel?: (s: typeof session) => unknown) => (sel ? sel(session) : session), { getState: () => session }) };
});
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: {
    get: vi.fn(async (path: string) => {
      if (path === "/settings/screens") return { home: "/", custom: false, shell: null, dashboard: [], screens: [], menu: [{ id: "m", label: "الشغل", items: [{ id: "a", path: "/sales", label: "الفواتير", icon: null }, { id: "b", path: "/inventory", label: "المخزون", icon: null }, { id: "c", path: "/inventory/transfers", label: "التحويلات", icon: null }] }] };
      if (path === "/settings/pages") return { groups: [{ id: "g", order: 1, title: "محلي", title_en: "My shop" }], pages: [{ id: "one", group: "g", order: 1, icon: "Store", title: "أول صفحة", title_en: "Page one", intro: "", intro_en: "" }], sections: [], values: {}, now: {}, checks: [] };
      if (path === "/modules") return { active_modules: [], catalog: [], presets: [], families: [] };
      return [];
    }),
    post: vi.fn(async () => ({})),
  },
}));
vi.mock("@app/lib/tenant", () => ({
  HOST_WORKSPACE: false,
  useTenantNav: () => {
    const at = useLocation().pathname;
    return { tenantTo: (p: string) => p, isPathActive: (p: string) => at === p || at.startsWith(`${p}/`) };
  },
}));
vi.mock("@app/components/AppearanceSettingsModal", () => ({ AppearanceSettingsModal: () => null }));
vi.mock("@app/components/OnPremLicenceBanner", () => ({ OnPremLicenceBanner: () => null }));

import { useUiStore } from "@/stores/ui";
import Shell from "./AppShell";

afterEach(() => { cleanup(); localStorage.clear(); });

describe.each(["sidebar", "rail", "topnav"] as const)("Settings in the %s layout", (layout) => {
  it("shows the settings' list instead of the menu, and leads back", async () => {
    localStorage.setItem("mizan.layout", layout);
    useUiStore.setState({ layoutMode: layout });
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/sales?day=today"]}>
          <Routes><Route element={<Shell />}><Route path="*" element={<Link to="/settings/one">open settings</Link>} /></Route></Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    fireEvent.click(await screen.findByText("open settings"));
    const list = await screen.findByRole("navigation", { name: "الإعدادات" });
    expect(await within(list).findByRole("link", { name: "أول صفحة", current: "page" })).toBeTruthy();
    expect(screen.queryByText("الفواتير")).toBeNull();
    expect(screen.getByRole("link", { name: "ارجع للشغل" }).getAttribute("href")).toBe("/sales?day=today");
    // One search on the screen: the settings' own. The palette still opens with Ctrl+K.
    expect(screen.getAllByRole("textbox", { name: "دوّر في الإعدادات" })).toHaveLength(1);
    expect(screen.queryByRole("button", { name: /بحث شامل/ })).toBeNull();
    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const palette = await screen.findByRole("dialog");
    fireEvent.change(within(palette).getByRole("textbox"), { target: { value: "أول" } });
    expect(await within(palette).findByRole("button", { name: /أول صفحة/ })).toBeTruthy();
    fireEvent.keyDown(window, { key: "Escape" });
  });
});

it("marks one item of the menu: the nearest to the page that is open", async () => {
  localStorage.setItem("mizan.layout", "sidebar");
  useUiStore.setState({ layoutMode: "sidebar" });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/inventory/transfers/new"]}><Routes><Route element={<Shell />}><Route path="*" element={<p>page</p>} /></Route></Routes></MemoryRouter>
    </QueryClientProvider>,
  );
  expect((await screen.findAllByRole("link", { name: "التحويلات" }))[0].getAttribute("aria-current")).toBe("page");
  expect(screen.getAllByRole("link", { name: "المخزون" })[0].getAttribute("aria-current")).toBeNull();
});
