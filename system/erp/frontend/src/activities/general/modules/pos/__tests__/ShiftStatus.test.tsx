// @vitest-environment jsdom
// The home's shift card: it said «الوردية مغلقة» whenever the server couldn't be asked, with the shift open.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const { shiftHere } = vi.hoisted(() => ({ shiftHere: vi.fn() }));
vi.mock("@app/lib/saleSync", () => ({ shiftHere }));
const { get, on } = vi.hoisted(() => ({ get: vi.fn(), on: { branches: [] as { id: string; name: string }[] } }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get } }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "w", warehouses: on.branches }) }));
vi.mock("@app/lib/tenant", () => ({ useTenantNav: () => ({ tenantTo: (p: string) => p }) }));

import { useAuth } from "@/stores/auth";
import { ShiftStatus } from "../widgets";

afterEach(() => { cleanup(); on.branches = []; localStorage.clear(); });
const show = () => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><ShiftStatus /></MemoryRouter></QueryClientProvider>);

it("is open, closed, or unknown: never closed because nobody could be asked", async () => {
  shiftHere.mockResolvedValueOnce({ id: "s", started_at: "2026-12-28T06:00:00Z" });
  show(); await screen.findByText("الوردية نشطة"); cleanup();
  shiftHere.mockResolvedValueOnce(null);
  show(); await screen.findByText("الوردية مغلقة"); cleanup();
  shiftHere.mockRejectedValueOnce(new Error("no connection"));
  show(); await screen.findByText("غير معروفة");
  expect(screen.queryByText("الوردية مغلقة")).toBeNull();
});

const BRANCHES = [{ id: "w1", name: "الدقي" }, { id: "w2", name: "المعادي" }, { id: "w3", name: "طنطا" }];

const may = (...permissions: string[]) => useAuth.setState({ user: { id: "u1", permissions } } as never);

it("over several branches counts the open shifts and says where, and never that one person's own is closed", async () => {
  on.branches = BRANCHES;
  may("pos", "shifts");
  get.mockResolvedValueOnce([{ id: "a", warehouse_id: "w1" }, { id: "b", warehouse_id: "w1" }, { id: "c", warehouse_id: "w2" }]);
  show();
  expect(await screen.findByText("الدقي، المعادي")).toBeTruthy();
  expect(screen.getByText("3")).toBeTruthy();
  expect(get).toHaveBeenCalledWith("/shifts", { open_only: "true", limit: 500 });
  expect(screen.queryByText(/الوردية (مغلقة|نشطة)/)).toBeNull();
  cleanup();
  get.mockResolvedValueOnce(BRANCHES.map((b) => ({ id: b.id, warehouse_id: b.id })));
  show();
  expect(await screen.findByText("الدقي، المعادي و1 غيرهم")).toBeTruthy();
  cleanup();
  get.mockRejectedValueOnce(new Error("no connection"));
  show();
  expect(await screen.findByText("تعذر معرفة حالتها الآن")).toBeTruthy();
  expect(screen.getByText("—")).toBeTruthy();
});

it("shows the person's own shift to who sees no others', and once one branch is chosen", async () => {
  on.branches = BRANCHES;
  may("pos");
  shiftHere.mockResolvedValueOnce(null);
  show();
  expect(await screen.findByText("الوردية مغلقة")).toBeTruthy();
  cleanup();
  may("pos", "shifts");
  localStorage.setItem("mizan.branches", "one");
  localStorage.setItem("mizan.branch", "w1");
  shiftHere.mockResolvedValueOnce(null);
  show();
  expect(await screen.findByText("الوردية مغلقة")).toBeTruthy();
});
