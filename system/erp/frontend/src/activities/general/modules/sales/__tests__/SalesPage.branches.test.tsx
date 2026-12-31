// @vitest-environment jsdom
// The sales list shows every branch the user works in until one is chosen, here or in the top bar, and then its figures,
// its rows and its Excel file are all that branch's.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";

configure({ asyncUtilTimeout: 5000 });
const { get, on } = vi.hoisted(() => ({ get: vi.fn(), on: { branches: [] as { id: string; name: string }[] } }));
vi.mock("@/lib/api", () => ({ api: { get, post: vi.fn(), del: vi.fn() } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: () => true }) }));
vi.mock("@app/components/AppShell", () => ({
  useBranch: () => ({ warehouses: on.branches, branchId: localStorage.getItem("mizan.branch") ?? on.branches[0].id, branchName: "",
    setBranchId: (id: string) => localStorage.setItem("mizan.branch", id) }),
}));

import SalesPage from "../screens/SalesPage";

const SALE = { id: "s1", invoice_number: "INV-000012", customer_name: "منى", net_total: "335.00", paid_amount: "335.00", returns_total: "0", is_credit: false,
  status: "confirmed", sale_mode: "retail", payment_method: "cash", created_at: "2026-12-28T10:00:00Z", source: "pos", warehouse_id: "w2", items: [] };
const asked = (path: string) => get.mock.calls.filter(([p]) => p === path).map(([, params]) => params.warehouse_id);
function show(branches: { id: string; name: string }[]) {
  on.branches = branches;
  get.mockImplementation(async (path: string) => path === "/sales/page" ? { items: [SALE], total: 1, page: 1, page_size: 25 }
    : path === "/sales/summary" ? { net_sales: "335.00", gross_sales: "335.00", returns_total: "0.00", tax_total: "0.00", outstanding: "0.00", invoice_count: 1,
      returns_count: 0, cancelled_count: 0, quotation_count: 0, draft_count: 0 } : []);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ToastProvider><MemoryRouter><SalesPage /></MemoryRouter></ToastProvider></QueryClientProvider>);
}
afterEach(() => { cleanup(); get.mockReset(); localStorage.clear(); });

it("shows them all with each invoice's branch, then one", async () => {
  show([{ id: "w1", name: "الدقي" }, { id: "w2", name: "المعادي" }]);
  expect((await screen.findByText("INV-000012")).closest("tr")!.textContent).toContain("المعادي");
  expect([asked("/sales/page"), asked("/sales/summary")]).toEqual([[undefined], [undefined]]);
  const branch = screen.getByLabelText("الفرع") as HTMLSelectElement;
  expect([...branch.options].map((o) => o.textContent)).toEqual(["كل فروعي", "الدقي", "المعادي"]);
  fireEvent.change(branch, { target: { value: "w2" } });
  await waitFor(() => expect([asked("/sales/page").at(-1), asked("/sales/summary").at(-1)]).toEqual(["w2", "w2"]));
  await waitFor(() => expect(screen.getByText("INV-000012").closest("tr")!.textContent).not.toContain("المعادي"));
  fireEvent.change(branch, { target: { value: "" } });
  await waitFor(() => expect(screen.getByText("INV-000012").closest("tr")!.textContent).toContain("المعادي"));
});

it("has no choice of branch for who works in one", async () => {
  show([{ id: "w1", name: "الدقي" }]);
  await screen.findByText("INV-000012");
  expect(screen.queryByLabelText("الفرع")).toBeNull();
  expect(asked("/sales/page")).toEqual([undefined]);
});
