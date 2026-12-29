// @vitest-environment jsdom
// The ERP shell in English (E1-06b, sf4: the sidebar, the top bar and the trial line stayed Arabic).
// The menu shows each entry's label_en (declared beside its label, /settings/screens); the shell's
// own words come from shellStrings. Nothing the shell writes itself is Arabic in English mode, and
// Arabic mode is unchanged.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { arabicShown } from "@app/testing/arabicShown";

const SCREENS = {
  home: "/pos",
  custom: false,
  shell: null,
  dashboard: [],
  menu: [
    { id: "checkout", label: "الكاشير والمبيعات", label_en: "Cashier and sales", items: [
      { id: "pos.sales", path: "/sales", label: "فواتير المبيعات والمرتجعات", label_en: "Sales invoices and returns", icon: "Receipt" },
      { id: "pos.shifts", path: "/shifts", label: "الورديات وتسليم الدرج", label_en: "Shifts and drawer handover", icon: "Clock" },
    ] },
    { id: "website", label: "الموقع", label_en: "Website", items: [
      { id: "website.pages", path: "/website", label: "الموقع", label_en: "Website", icon: "Blocks" },
    ] },
  ],
  screens: [
    { id: "pos.pos", path: "/pos", label: "الكاشير (نقطة البيع)", label_en: "Cashier (POS)", icon: "ShoppingCart", module: "pos" },
    { id: "pos.sales", path: "/sales", label: "فواتير المبيعات والمرتجعات", label_en: "Sales invoices and returns", icon: "Receipt", module: "pos" },
    { id: "website.pages", path: "/website", label: "الموقع", label_en: "Website", icon: "Blocks", module: "website" },
  ],
};

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: {
    get: vi.fn(async (path: string) => {
      if (path === "/billing/access") return { trial: true, ends_at: new Date(Date.now() + 5 * 86_400_000).toISOString(), days_left: 5, ended: null, pays: true };
      if (path === "/settings/screens") return SCREENS;
      if (path === "/stock/warehouses") return [{ id: "w1", name: "Main shop" }];
      if (path === "/site/waiting") return { orders: 2, messages: 1, requests: 0 };
      if (path.startsWith("/notifications")) return { unread_count: 0, total_count: 0, items: [] };
      return null;
    }),
    post: vi.fn(async () => ({ generated_count: 0, message: "" })),
    del: vi.fn(async () => ({})),
  },
}));
const auth = vi.hoisted(() => ({
  user: { id: "u1", full_name: "Ammar Mohamed", username: "ammar", role: "owner", is_owner: true, permissions: ["*"],
    acting_role: null, roles: [] },
  tenant: { id: "t1", name: "Wirya", slug: "wirya", sector: "retail", plan: "trial", features: [], scale: "small", palette: {},
    trial_ends_at: new Date(Date.now() + 10 * 86_400_000).toISOString(), paid_until: null, logo_url: null, login_config: null },
  can: () => true,
  setUser: () => undefined,
}));
vi.mock("@/stores/auth", () => ({
  useAuth: Object.assign((sel?: (s: typeof auth) => unknown) => (sel ? sel(auth) : auth), { getState: () => auth }),
}));
vi.mock("@app/stores/modules", () => {
  const modules = { fetchModules: async () => undefined, presets: [], activePreset: "retail", hasModule: () => false, activeModules: [] };
  return { useModulesStore: (sel?: (s: typeof modules) => unknown) => (sel ? sel(modules) : modules) };
});
vi.mock("@app/lib/tenant", () => ({
  HOST_WORKSPACE: false,
  useTenantNav: () => ({ tenantTo: (p: string) => p, isPathActive: () => false }),
}));
vi.mock("@/lib/sound", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/sound")>()),
  sound: { click: vi.fn(), success: vi.fn(), error: vi.fn() },
}));
// Out of this slice (gap list): their own dialogs.
vi.mock("@app/components/AppearanceSettingsModal", () => ({ AppearanceSettingsModal: () => null }));
vi.mock("@app/components/OnPremLicenceBanner", () => ({ OnPremLicenceBanner: () => null }));

import Shell from "./AppShell";
import { useI18nStore } from "@/i18n";
import { useUiStore } from "@/stores/ui";

afterEach(() => {
  cleanup();
  useI18nStore.getState().setLocale("ar");
  localStorage.clear();
});

async function renderShell(locale: "ar" | "en") {
  useI18nStore.getState().setLocale(locale);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route element={<Shell />}>
            <Route index element={<p>Today</p>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findAllByText(locale === "en" ? "Sales invoices and returns" : "فواتير المبيعات والمرتجعات");
  await waitFor(() => expect(document.querySelectorAll('[aria-busy="true"]').length).toBe(0));
}

describe("the shell in English", () => {
  it("names the menu in English and writes nothing of its own in Arabic", async () => {
    await renderShell("en");
    const nav = screen.getByRole("navigation", { name: "Main menu" });
    for (const text of ["Cashier and sales", "Sales invoices and returns", "Shifts and drawer handover", "Website", "Cashier (POS)"]) {
      expect(within(nav).getAllByText(text).length).toBeGreaterThan(0);
    }
    // A group of one screen is that screen: its name isn't written twice.
    expect(within(nav).getAllByText("Website")).toHaveLength(1);
    // Two orders and a message wait on the shop: counted on the Website entry, and only there.
    expect(await within(nav).findByText("3 waiting for you")).toBeTruthy();
    expect(within(nav).getByRole("link", { name: /Website/ }).textContent).toContain("3");
    expect(screen.getByText(/^Your free trial ends within 5 days/)).toBeTruthy();
    expect(screen.getAllByText("Retail").length).toBeGreaterThan(0);
    expect(arabicShown()).toEqual([]);
  });

  it("stays English with the user menu and the command palette open", async () => {
    await renderShell("en");
    fireEvent.click(screen.getByRole("button", { name: "User menu" }));
    await screen.findByText("Sign out");
    expect(arabicShown()).toEqual([]);
    fireEvent.keyDown(document, { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "Search everything (Ctrl+K)" }));
    const palette = await screen.findByRole("textbox", { name: "Command palette" });
    expect(screen.getAllByText("Sales invoices and returns").length).toBeGreaterThan(1);
    fireEvent.change(palette, { target: { value: "zzz" } });
    await screen.findByText("Nothing matches “zzz”");
    expect(arabicShown()).toEqual([]);
  });

  it("names the acting role and the roles to switch to in English (sf7: «مدير عام» stayed)", async () => {
    const roles = [
      { id: "r1", code: "admin", name: "مدير عام", name_en: "General manager" },
      // A role the owner made has only the name they wrote: it shows as written.
      { id: "r2", code: "ws-driver-1a2b3c", name: "Driver", name_en: null },
    ];
    auth.user = { ...auth.user, acting_role: roles[0], roles } as unknown as typeof auth.user;
    try {
      await renderShell("en");
      const menu = screen.getByRole("button", { name: "User menu" });
      expect(menu.textContent).toContain("General manager · Wirya");
      fireEvent.click(menu);
      await screen.findByText("Sign out");
      expect(screen.getAllByText((_, el) => el?.tagName === "P" && el.textContent === "ammar · General manager").length).toBe(1);
      expect(screen.getByRole("menuitemradio", { name: "General manager" })).toBeTruthy();
      expect(screen.getByRole("menuitemradio", { name: "Driver" })).toBeTruthy();
      expect(arabicShown()).toEqual([]);
    } finally {
      auth.user = { ...auth.user, acting_role: null, roles: [] };
    }
  });
});

describe("the shell in Arabic", () => {
  it("keeps its Arabic menu and words", async () => {
    await renderShell("ar");
    const nav = screen.getByRole("navigation", { name: "القائمة الرئيسية" });
    expect(within(nav).getByText("الكاشير والمبيعات")).toBeTruthy();
    expect(within(nav).getByText("فواتير المبيعات والمرتجعات")).toBeTruthy();
    expect(screen.getByText(/^تنتهي التجربة المجانية/)).toBeTruthy();
  });

  it("names the acting role in Arabic", async () => {
    const admin = { id: "r1", code: "admin", name: "مدير عام", name_en: "General manager" };
    auth.user = { ...auth.user, acting_role: admin, roles: [admin] } as unknown as typeof auth.user;
    try {
      await renderShell("ar");
      expect(screen.getByRole("button", { name: "قائمة المستخدم" }).textContent).toContain("مدير عام · Wirya");
    } finally {
      auth.user = { ...auth.user, acting_role: null, roles: [] };
    }
  });
});

// The server leaves the role's home out of the menu for the shell to show, in every layout.
describe.each(["sidebar", "rail", "topnav"] as const)("the %s layout", (layout) => {
  it("links to the role's home that no menu group places", async () => {
    localStorage.setItem("mizan.layout", layout);
    const before = useUiStore.getState().layoutMode;
    useUiStore.setState({ layoutMode: layout });
    try {
      useI18nStore.getState().setLocale("en");
      render(
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <MemoryRouter initialEntries={["/"]}>
            <Routes><Route element={<Shell />}><Route index element={<p>Today</p>} /></Route></Routes>
          </MemoryRouter>
        </QueryClientProvider>,
      );
      const home = await screen.findByRole("link", { name: "Cashier (POS)" });
      expect(home.getAttribute("href")).toMatch(/\/pos$/);
    } finally {
      useUiStore.setState({ layoutMode: before });
    }
  });
});
