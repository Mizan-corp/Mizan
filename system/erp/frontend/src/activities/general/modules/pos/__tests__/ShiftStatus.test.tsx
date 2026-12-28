// @vitest-environment jsdom
// The home's shift card: it said «الوردية مغلقة» whenever the server couldn't be asked, with the shift open.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const { shiftHere } = vi.hoisted(() => ({ shiftHere: vi.fn() }));
vi.mock("@app/lib/saleSync", () => ({ shiftHere }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "w" }) }));
vi.mock("@app/lib/tenant", () => ({ useTenantNav: () => ({ tenantTo: (p: string) => p }) }));

import { ShiftStatus } from "../widgets";

afterEach(cleanup);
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
