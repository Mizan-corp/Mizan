// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import SalesPage from "../screens/SalesPage";

configure({ asyncUtilTimeout: 5000 }); // the list, then its invoice: a busy machine needs longer than 1 s

const SALE = {
  id: "s1", invoice_number: "INV-000012", customer_name: "منى", net_total: "335.00", paid_amount: "335.00", returns_total: "0",
  is_credit: false, status: "confirmed", sale_mode: "retail", payment_method: "cod", created_at: "2026-12-28T10:00:00Z",
  source: "website", order_id: "o1", order_number: "ORD-2612-0007", delivery_fee: "57.00", tax_amount: "35.00",
  items: [{ product_id: "p1", product_name: "كابل", qty: "2", unit_price: "114.00" }],
};
const LOST = { id: "o9", order_number: "ORD-2612-0009", customer_name: "كريم", total_amount: "335.00", completed_at: "2026-12-28T12:00:00Z",
  by_hand_by: null as string | null, by_hand_at: null as string | null };
const lost = { rows: [] as (typeof LOST)[] };
const allowed = { no: "" };
const post = vi.fn(async (path: string) => {
  lost.rows = path.endsWith("/by-hand") ? [{ ...LOST, by_hand_by: "منى", by_hand_at: "2026-12-29T09:00:00Z" }] : [];
  return { id: "s9", invoice_number: "INV-000013" };
});
const del = vi.fn(async (_path: string) => { lost.rows = [LOST]; return LOST; });
let drafted_at: string | null = null;
const get = vi.fn(async (path: string, _params?: Record<string, unknown>) =>
  path === "/sales/orders-without-invoice" ? lost.rows :
  path === "/sales/page" ? { items: [SALE], total: 1, page: 1, page_size: 25 }
    : path === "/sales/summary" ? { net_sales: "300.00", delivery_sales: "50.00", gross_sales: "300.00", returns_total: "0.00", tax_total: "35.00",
        outstanding: "0.00", invoice_count: 1, returns_count: 0, cancelled_count: 0, quotation_count: 0, draft_count: 0 }
      : { ...SALE, drafted_at, returns: [], remaining: 0 });
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: (p: string, q?: Record<string, unknown>) => get(p, q), post: (p: string) => post(p), del: (p: string) => del(p) } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: (p: string) => p !== allowed.no }) }));

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ToastProvider><MemoryRouter><SalesPage /></MemoryRouter></ToastProvider>
    </QueryClientProvider>,
  );

describe("an invoice that was a quotation first", () => {
  afterEach(() => { cleanup(); drafted_at = null; });

  it("says when it was written, beside when it was sold; the others don't", async () => {
    show();
    fireEvent.click(await screen.findByText("INV-000012"));
    expect(await screen.findByText("التوصيل")).toBeTruthy();
    expect(screen.queryByText(/اتكتبت/)).toBeNull();
    cleanup();
    drafted_at = "2026-11-18T10:00:00Z";
    show();
    fireEvent.click(await screen.findByText("INV-000012"));
    expect((await screen.findByText(/اتكتبت/)).textContent).toMatch(/18/);
  });
});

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

describe("website orders completed with no invoice", () => {
  beforeEach(() => { get.mockClear(); post.mockClear(); lost.rows = [LOST]; allowed.no = ""; });
  afterEach(() => { cleanup(); lost.rows = []; allowed.no = ""; });

  it("lists them, and makes an invoice only when asked", async () => {
    show();
    const box = await screen.findByRole("region", { name: "طلبات مكتملة من غير فاتورة" });
    expect(box.textContent).toContain("ORD-2612-0009");
    expect(box.textContent).toContain("335.00");
    expect(post).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "اعمل فاتورة الطلب ORD-2612-0009" }));
    await waitFor(() => expect(post).toHaveBeenCalledWith("/sales/orders-without-invoice/o9"));
    expect(await screen.findByText("اتعملت الفاتورة INV-000013")).toBeTruthy();
    await waitFor(() => expect(screen.queryByRole("region", { name: "طلبات مكتملة من غير فاتورة" })).toBeNull());
  });

  it("takes one the shop recorded itself off the list, says who said so, and can put it back", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "سجّلت بيع الطلب ORD-2612-0009 بنفسي" }));
    expect(await screen.findByText("طلبات سجّلتوا بيعها بنفسكم: 1")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "طلبات مكتملة من غير فاتورة" })).toBeNull();
    expect(screen.queryByRole("button", { name: /^اعمل فاتورة الطلب/ })).toBeNull();
    expect(screen.getByText(/^قال كده منى، /)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "رجّع الطلب ORD-2612-0009 للقايمة", hidden: true }));
    await waitFor(() => expect(del).toHaveBeenCalledWith("/sales/orders-without-invoice/o9/by-hand"));
    expect(await screen.findByRole("button", { name: "اعمل فاتورة الطلب ORD-2612-0009" })).toBeTruthy();
  });

  it("asks for them only for whoever handles both sales and website orders", async () => {
    allowed.no = "site.orders";
    show();
    expect(await screen.findByText("ORD-2612-0007")).toBeTruthy();
    expect(get).not.toHaveBeenCalledWith("/sales/orders-without-invoice", undefined);
  });
});
