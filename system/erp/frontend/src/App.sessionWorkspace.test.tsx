// @vitest-environment jsdom
// The shell's header names the workspace after a reload. An on-site install opens without the workspace
// in the address (/dashboard, /products), and the browser keeps only the session: the header said
// «مساحة العمل» until the next sign-in.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const answer = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { get: answer.get, post: vi.fn(async () => ({})), del: vi.fn(async () => ({})) },
}));
vi.mock("@app/platform/core/screens/DashboardPage", () => ({ default: () => <p>today</p> }));
vi.mock("@app/components/OnPremLicenceBanner", () => ({ OnPremLicenceBanner: () => null }));

import { useAuth } from "@/stores/auth";
import { useModulesStore } from "@app/stores/modules";
import App from "./App";

const TENANT = { id: "t1", name: "Al Amir", slug: "al-amir", sector: "retail", plan: "enterprise" };
const DASHBOARD = { id: "core.dashboard", path: "/dashboard", label: "لوحة التحكم", icon: "LayoutDashboard" };

function open(path: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}><App /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  answer.get.mockReset().mockImplementation(async (url: string) => {
    if (url === "/auth/me") return { id: "u1", tenant: TENANT };
    if (url === "/tenants/resolve/al-amir") return TENANT;
    if (url === "/settings/screens") {
      return { home: "/", custom: false, shell: null, dashboard: [], menu: [{ id: "day", label: "اليوم", items: [DASHBOARD] }], screens: [DASHBOARD] };
    }
    if (url === "/stock/warehouses") return [];
    if (url.startsWith("/notifications")) return { unread_count: 0, total_count: 0, items: [] };
    throw new Error("unexpected " + url);
  });
  // What a reload leaves: the token and the user, no workspace.
  useAuth.setState({ token: "t", user: { id: "u1", tenant_id: "t1", full_name: "Owner", permissions: ["*"], roles: [] }, tenant: null } as never);
  useModulesStore.setState({ activeModules: ["core"], isLoaded: true, fetchModules: async () => undefined } as never);
});
afterEach(() => {
  cleanup();
  useAuth.setState({ token: null, user: null, tenant: null });
});

describe("the workspace's name after a reload", () => {
  it.each(["/", "/dashboard"])("is in the header at %s", async (path) => {
    open(path);
    expect((await screen.findAllByText("Al Amir")).length).toBeGreaterThan(0);
    expect(screen.queryByText("مساحة العمل")).toBeNull();
    expect(screen.getAllByText("/al-amir").length).toBeGreaterThan(0);
  });

  it("keeps the open screen marked in the menu", async () => {
    open("/dashboard");
    await screen.findAllByText("Al Amir");
    await waitFor(() => {
      const link = screen.getAllByRole("link", { name: "لوحة التحكم" })[0];
      expect(link.getAttribute("href")).toBe("/c/al-amir/dashboard");
      expect(link.getAttribute("aria-current")).toBe("page");
    });
  });

  it("comes from the address where the address has it", async () => {
    open("/c/al-amir");
    await screen.findAllByText("Al Amir");
    expect(answer.get.mock.calls.map((c) => c[0])).not.toContain("/auth/me");
  });

  it("leaves the screens working when the server doesn't answer", async () => {
    const usual = answer.get.getMockImplementation()!;
    answer.get.mockImplementation(async (url: string) => {
      if (url === "/auth/me") throw new Error("offline");
      return usual(url);
    });
    open("/dashboard");
    expect(await screen.findByText("today")).toBeTruthy();
  });
});
