// @vitest-environment jsdom
// The sidebar's trial card: «النسخة التجريبية حتى {date} — بياناتك محفوظة» showed with no date
// ("حتى  —") when the workspace came from /tenants/resolve, which doesn't send trial_ends_at. The
// date comes from /billing/access; without a real one the card keeps its call to action alone.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { dayMonth } from "@/lib/format";

const access = vi.hoisted(() => ({ now: {} as Record<string, unknown> }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: {
    get: vi.fn(async (path: string) => {
      if (path === "/billing/access") return { trial: true, ended: null, pays: true, ...access.now };
      if (path === "/settings/screens") return { home: "/pos", custom: false, shell: null, dashboard: [], menu: [], screens: [] };
      if (path === "/stock/warehouses") return [{ id: "w1", name: "المحل" }];
      if (path.startsWith("/notifications")) return { unread_count: 0, total_count: 0, items: [] };
      return null;
    }),
    post: vi.fn(async () => ({ generated_count: 0, message: "" })),
    del: vi.fn(async () => ({})),
  },
}));
const auth = vi.hoisted(() => ({
  user: { id: "u1", full_name: "صاحب المحل", username: "owner", role: "owner", is_owner: true, permissions: ["*"],
    acting_role: null, roles: [] },
  tenant: null as Record<string, unknown> | null,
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
vi.mock("@app/components/AppearanceSettingsModal", () => ({ AppearanceSettingsModal: () => null }));
vi.mock("@app/components/OnPremLicenceBanner", () => ({ OnPremLicenceBanner: () => null }));

import Shell from "./AppShell";

// A trial workspace as /tenants/resolve returns it: its plan, no trial_ends_at.
const RESOLVED = { id: "t1", name: "محل التجربة", slug: "shop", sector: "retail", plan: "trial", features: [],
  scale: "small", palette: {}, logo_url: null, login_config: null };

afterEach(cleanup);

async function renderShell(now: Record<string, unknown>, shown = "فعّل خطتك") {
  auth.tenant = RESOLVED;
  access.now = now;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route element={<Shell />}>
            <Route index element={<p>اليوم</p>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findAllByText(shown);
  await waitFor(() => expect(document.querySelectorAll('[aria-busy="true"]').length).toBe(0));
}

describe("the sidebar's trial card", () => {
  it("says until when the trial runs when the workspace has an end date", async () => {
    const end = new Date(Date.now() + 12 * 86_400_000).toISOString();
    await renderShell({ ends_at: end });
    // The date carries its own direction marks (lib/format).
    expect(screen.getAllByText(`النسخة التجريبية حتى ${dayMonth(end)} — بياناتك محفوظة`).length).toBeGreaterThan(0);
    expect(screen.queryByText(/^تنتهي التجربة المجانية/)).toBeNull();
  });

  it("gives way to the banner in the last week: the date is said once", async () => {
    await renderShell({ ends_at: new Date(Date.now() + 3 * 86_400_000).toISOString(), days_left: 3 }, "تنتهي التجربة المجانية خلال 3 أيام");
    expect(screen.queryAllByText("فعّل خطتك")).toEqual([]);
  });

  it("leaves the line out when there is no end date, instead of «حتى  —»", async () => {
    await renderShell({ ends_at: null });
    expect(screen.queryAllByText(/النسخة التجريبية حتى/)).toEqual([]);
    expect(screen.getAllByText("فعّل خطتك").length).toBeGreaterThan(0);
  });

  it("leaves the line out for a date it cannot read, and the shell still opens", async () => {
    await renderShell({ ends_at: "not a date" });
    expect(screen.queryAllByText(/النسخة التجريبية حتى/)).toEqual([]);
    expect(screen.getAllByText("اليوم").length).toBeGreaterThan(0);
  });
});
