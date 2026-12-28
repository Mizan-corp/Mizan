// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import SalesPage from "../screens/SalesPage";

const SALE = {
  id: "s1", invoice_number: "INV-000012", customer_name: "منى", net_total: "335.00", paid_amount: "335.00", returns_total: "0",
  is_credit: false, status: "confirmed", sale_mode: "retail", payment_method: "cod", created_at: "2026-12-28T10:00:00Z",
  source: "website", order_id: "o1", order_number: "ORD-2612-0007", delivery_fee: "57.00", tax_amount: "35.00",
  items: [{ product_id: "p1", product_name: "كابل", qty: "2", unit_price: "114.00" }],
};
const get = vi.fn(async (path: string, _params?: Record<string, unknown>) =>
  path === "/sales/page" ? { items: [SALE], total: 1, page: 1, page_size: 25 }
    : path === "/sales/summary" ? { net_sales: "300.00", delivery_sales: "50.00", gross_sales: "300.00", returns_total: "0.00", tax_total: "35.00",
        outstanding: "0.00", invoice_count: 1, returns_count: 0, cancelled_count: 0, quotation_count: 0, draft_count: 0 }
      : { ...SALE, returns: [], remaining: 0 });
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: (p: string, q?: Record<string, unknown>) => get(p, q) } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: () => true }) }));

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ToastProvider><MemoryRouter><SalesPage /></MemoryRouter></ToastProvider>
    </QueryClientProvider>,
  );

describe("a website order's invoice on the sales screen", () => {
  beforeEach(() => get.mockClear());
  afterEach(cleanup);

  it("says where it was sold and filters by it", async () => {
    show();
    expect(await screen.findByText("ORD-2612-0007")).toBeTruthy();
    expect(screen.getByText("عند الاستلام")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("المصدر"), { target: { value: "website" } });
    await waitFor(() => expect(get).toHaveBeenCalledWith("/sales/page", expect.objectContaining({ source: "website" })));
  });

  it("shows the delivery apart from the goods, and no cancel", async () => {
    show();
    fireEvent.click(await screen.findByText("INV-000012"));
    expect(await screen.findByText("التوصيل")).toBeTruthy();
    expect(screen.getByText(/لإلغائها أرجِع الطلب خطوة/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "مرتجع كامل" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /إلغاء الفاتورة/ })).toBeNull();
  });
});
