// @vitest-environment jsdom
// Money held for work that has no invoice yet: said over the sales list, and listed; and what an invoice paid from it says.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { arabicShown } from "@app/testing/arabicShown";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { HeldMoney } from "../components/HeldMoney";
import SalesPage from "../screens/SalesPage";

const REPAIR = { module: "repairs", record: "r1", held: "500.00", payments: 2, since: "2026-12-01T10:00:00Z", label: "Repair MNT-0007, iPhone 13", name: "Mona Ali", phone: "01012345678" };
const VISIT = { module: "clinic", record: "v1", held: "250.00", payments: 1, since: "2026-12-20T10:00:00Z", label: "Visit", name: null, phone: null };
const SALE = {
  id: "s1", invoice_number: "INV-000012", customer_name: "منى", net_total: "1000.00", paid_amount: "1000.00", returns_total: "0", is_credit: false,
  status: "confirmed", sale_mode: "retail", payment_method: "cash", created_at: "2026-12-28T10:00:00Z", source: "till", paid_before: "300.00",
  items: [{ id: "l1", product_id: "p1", product_name: "شاشة", qty: "1", unit_price: "1000.00" }],
};
let held: () => Promise<unknown>;
const get = vi.fn(async (path: string, _params?: Record<string, unknown>) =>
  path === "/sales/held" ? held()
    : path === "/sales/page" ? { items: [SALE], total: 1, page: 1, page_size: 25 }
      : path === "/sales/summary" ? { net_sales: "0", delivery_sales: "0", gross_sales: "0", returns_total: "0", tax_total: "0", outstanding: "0", invoice_count: 0, returns_count: 0, cancelled_count: 0, quotation_count: 0, draft_count: 0 }
        : { ...SALE, returns: [], remaining: 0 });
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: (p: string, q?: Record<string, unknown>) => get(p, q) } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: () => true }) }));
vi.mock("@app/framework/registry", async (original) => ({
  ...(await original<object>()), moduleDefinition: (id: string) => id === "repairs" ? { recordPath: (record: string) => `/repairs/tickets/${record}` } : undefined,
}));

async function show(ui: React.ReactElement, locale: "ar" | "en" = "ar") {
  await useI18nStore.getState().setLocale(locale);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ToastProvider><MemoryRouter>{ui}</MemoryRouter></ToastProvider>
    </QueryClientProvider>,
  );
}

describe("money paid with no invoice yet", () => {
  beforeEach(() => { get.mockClear(); held = async () => ({ items: [REPAIR, VISIT], total: "750.00", count: 2, page: 1, page_size: 25 }); });
  afterEach(cleanup);

  it("is said over the sales list, and lists what each was taken for", async () => {
    await show(<HeldMoney />);
    fireEvent.click(await screen.findByRole("button", { name: "اعرضها (2)" }));
    const list = within(await screen.findByRole("dialog"));
    const [repair, visit] = list.getAllByRole("listitem");
    for (const words of ["Repair MNT-0007, iPhone 13", "Mona Ali", "01012345678", "500.00", "عدد الدفعات: 2"]) expect(repair.textContent).toContain(words);
    expect(within(repair).getByRole("link").getAttribute("href")).toMatch(/\/repairs\/tickets\/r1$/);
    expect(visit.textContent).toContain("250.00");
    expect(within(visit).queryByRole("link")).toBeNull();
  });

  it("says nothing in a shop that holds none, or when it can't be read", async () => {
    held = async () => ({ items: [], total: "0", count: 0, page: 1, page_size: 25 });
    await show(<HeldMoney />);
    await waitFor(() => expect(get).toHaveBeenCalled());
    expect(screen.queryByRole("button")).toBeNull();
    cleanup();
    held = async () => { throw new Error("x"); };
    await show(<HeldMoney />);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("is in English for an English reader", async () => {
    await show(<HeldMoney />, "en");
    fireEvent.click(await screen.findByRole("button", { name: "Show (2)" }));
    await screen.findByText("Mona Ali");
    expect(arabicShown()).toEqual([]);
  });

  it("an invoice says how much of it was paid before, and that a return keeps it for him", async () => {
    await show(<SalesPage />);
    fireEvent.click(await screen.findByText("INV-000012"));
    expect(await screen.findByText(/منه 300.00 ج.م مدفوع قبل كده/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "مرتجع كامل" }));
    expect(await screen.findByText(/والمدفوع قبل كده يبقى محفوظًا للعميل/)).toBeTruthy();
  });

  it("a return says before it is made that the cash comes out of the drawer, or of the safe it went into", async () => {
    for (const [locale, open, words] of [["ar", "مرتجع كامل", /أو من الخزنة لو كان دخلها/], ["en", "Return all", /or from the safe if it went into one/]] as const) {
      await show(<SalesPage />, locale);
      fireEvent.click(await screen.findByText("INV-000012"));
      fireEvent.click(await screen.findByRole("button", { name: open }));
      expect(await screen.findByText(words)).toBeTruthy();
      cleanup();
    }
  });

  it("an invoice paid into a named account names it, and one paid in the drawer says the way alone", async () => {
    const paid = (...paid_by: unknown[]) => Object.assign(SALE, { paid_by });
    paid({ method: "card", safe_name: "بنك مصر", wallet_name: null, amount: "700.00" }, { method: "wallet", safe_name: null, wallet_name: "محفظة المحل", amount: "300.00" });
    await show(<SalesPage />);
    fireEvent.click(await screen.findByText("INV-000012"));
    const card = await screen.findByText(/كارت —/);
    expect(card.parentElement!.textContent).toMatch(/كارت — بنك مصر 700.00 ج.م · محفظة — محفظة المحل 300.00 ج.م/);
    cleanup();
    paid({ method: "cash", safe_name: null, wallet_name: null, amount: "1000.00" });
    await show(<SalesPage />);
    fireEvent.click(await screen.findByText("INV-000012"));
    const said = await screen.findByText(/كاش/, { selector: "p" });
    expect(said.textContent).not.toContain("—");
  });
});
