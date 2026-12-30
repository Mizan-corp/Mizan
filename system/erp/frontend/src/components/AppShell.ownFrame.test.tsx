// @vitest-environment jsdom
// A screen with its own frame (the new till) is drawn without the app's menu; shut, it says so beside the menu, the way out.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const shop = vi.hoisted(() => ({ modules: ["pos"], may: true }));
vi.mock("@/stores/auth", () => {
  const session = { token: "t", user: { id: "u1", full_name: "Ahmed", roles: [] }, tenant: { id: "t1", slug: "shop", name: "محل النور" }, can: () => shop.may, setUser: vi.fn() };
  return { useAuth: Object.assign((sel?: (s: typeof session) => unknown) => (sel ? sel(session) : session), { getState: () => session }) };
});
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: {
    get: vi.fn(async (path: string) => {
      if (path === "/settings/screens") return { home: "/", custom: false, shell: null, dashboard: [], screens: [], menu: [] };
      if (path === "/modules") return { active_modules: shop.modules, catalog: [], presets: [], families: [] };
      return [];
    }),
    post: vi.fn(async () => ({})),
  },
}));
vi.mock("@app/lib/tenant", () => ({
  HOST_WORKSPACE: false,
  useTenantNav: () => ({ tenantTo: (p: string) => p, isPathActive: (p: string) => p === "/pos/new" }),
}));
vi.mock("@app/components/OnPremLicenceBanner", () => ({ OnPremLicenceBanner: () => null }));
vi.mock("@app/lib/saleSync", async (importOriginal) => ({ ...(await importOriginal<typeof import("@app/lib/saleSync")>()), SaleSync: () => null }));

import { Guard } from "@app/App";
import { useModulesStore } from "@app/stores/modules";
import Shell from "./AppShell";

afterEach(() => { cleanup(); localStorage.clear(); });

it.each([
  ["open", ["pos"], true, "till", false],
  ["its module is off", ["sales"], true, "till off", true],
  ["not this person's", ["pos"], false, "لا تملك صلاحية الوصول", true],
])("%s", async (_, modules, may, says, menu) => {
  Object.assign(shop, { modules, may });
  useModulesStore.setState({ activeModules: [], isLoaded: false });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/pos/new"]}>
        <Routes><Route element={<Shell />}><Route path="pos/new" element={<Guard perm="pos" module="pos" off={() => <p>till off</p>}><p>till</p></Guard>} /></Route></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(await screen.findByText(says)).toBeTruthy();
  await waitFor(() => expect(!!document.querySelector("main")).toBe(menu));
});
