// @vitest-environment jsdom
// The sales screen in English writes nothing of its own in Arabic: the list, an opened invoice, the row's
// actions and the dialogs. The names here are English, so any Arabic left is the screen's.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";
import SalesPage from "../screens/SalesPage";

const sale = (id: string, status: string, more = {}) => ({
  id, status, invoice_number: `DOC-${id}`, customer_name: "Nasr", customer_id: "c1", net_total: "335.00", paid_amount: "100.00", returns_total: "0", is_credit: true,
  sale_mode: "retail", payment_method: "credit", created_at: "2026-12-28T10:00:00Z", source: "till", created_by_name: "Ahmed", warehouse_id: "w1",
  discount_amount: "10", rounding_amount: "0.50", tax_amount: "35.00", delivery_fee: "20.00", notes: "Call first", remaining: "235.00",
  items: [{ product_id: "p1", product_name: "Cable", qty: "3", returned_qty: "1", unit_price: "114.00", discount: "0" }],
  returns: [{ id: "r", invoice_number: "RET-1", net_total: "5.00" }], ...more });
const ROWS = [sale("1", "confirmed"), sale("2", "quotation", { returns: [] }), sale("3", "draft", { returns: [] }),
  sale("4", "returned", { return_of: "1", return_of_number: "DOC-1", returns: [] }),
  sale("5", "confirmed", { is_credit: false, payment_method: "cod", source: "website", order_id: "o", order_number: "ORD-1" })];
const SUMMARY = { net_sales: "300.00", delivery_sales: "45.00", gross_sales: "300.00", returns_total: "503.50", tax_total: "35.00", outstanding: "230.00",
  invoice_count: 48, returns_count: 7, cancelled_count: 0, quotation_count: 1, draft_count: 2 };

const state = vi.hoisted(() => ({ rows: [] as unknown[], post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { post: state.post, get: async (path: string) => {
  if (path === "/sales/page") return { items: state.rows, total: state.rows.length, page: 1, page_size: 25 };
  if (path === "/sales/summary") return SUMMARY;
  if (path.startsWith("/sales/")) return ROWS.find((r) => r.id === path.slice(7)) ?? {};
  if (path === "/products") return { items: [] };
  return path === "/shifts/current" ? null : [];
} } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: () => true }) }));

// A busy machine draws the first screen in more than the usual second.
configure({ asyncUtilTimeout: 10_000 });
vi.setConfig({ testTimeout: 30_000 });

const show = (client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) => render(
  <QueryClientProvider client={client}>
    <ToastProvider><MemoryRouter><SalesPage /></MemoryRouter></ToastProvider>
  </QueryClientProvider>,
);
const fromMenu = async (id: string, item: string | RegExp) => {
  show();
  await screen.findByText(`DOC-${id}`);
  fireEvent.click(screen.getByRole("button", { name: `Actions for DOC-${id}` }));
  const choice = await screen.findByRole("menuitem", { name: item });
  expect(arabicShown()).toEqual([]);
  fireEvent.click(choice);
};

describe("the sales screen in English", () => {
  beforeEach(() => { state.rows = ROWS; useI18nStore.getState().setLocale("en"); });
  afterEach(() => { cleanup(); vi.restoreAllMocks(); useI18nStore.getState().setLocale("ar"); });

  it.each([["a wide screen", 0], ["a phone", 358]])("lists the sales on %s", async (_, width) => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(width);
    show();
    await screen.findByText("DOC-1");
    expect(arabicShown()).toEqual([]);
  });

  it("says which branch it holds to who sees one, so another's invoice isn't taken for a lost one", async () => {
    state.rows = [];
    const client = new QueryClient();
    client.setQueryData(["warehouses"], [{ id: "a", name: "Maadi", seen: true }, { id: "b", name: "Dokki", seen: false }]);
    show(client);
    await screen.findByText("You see only Maadi");
    expect(arabicShown()).toEqual([]);
  });

  it("says there are none", async () => {
    state.rows = [];
    show();
    await screen.findByText("No sales yet");
    expect(arabicShown()).toEqual([]);
  });

  it.each(["1", "2", "3", "4", "5"])("opens document %s", async (id) => {
    show();
    fireEvent.click(await screen.findByText(`DOC-${id}`));
    await screen.findByRole("button", { name: /PDF/ });
    expect(arabicShown()).toEqual([]);
  });

  it.each([
    ["1", "Return all", /Everything not returned yet/], ["1", "Cancel the invoice", /cannot be undone/], ["3", "Delete", /deleted for good/],
    ["2", "Make it an invoice", "Where does the money go?"], ["3", "Confirm the draft", /Saved way of paying/], ["2", "Edit", "Add a product"],
  ])("document %s: %s", async (id, item, text) => {
    await fromMenu(id, item);
    await screen.findByText(text);
    expect(arabicShown()).toEqual([]);
  });
});

describe("a return", () => {
  afterEach(() => { cleanup(); useI18nStore.getState().setLocale("ar"); });

  it("is confirmed, by its number", async () => {
    state.rows = ROWS;
    useI18nStore.getState().setLocale("en");
    state.post.mockResolvedValueOnce({ doc_number: "RET-7", sale_id: "r7" });
    await fromMenu("1", "Return all");
    fireEvent.click(await screen.findByRole("button", { name: "Record the return" }));
    expect((await screen.findAllByText("Return RET-7 recorded")).length).toBeGreaterThan(0);
    expect(state.post).toHaveBeenCalledWith("/sales/1/return");
  });
});

describe("the line under the totals on a phone", () => {
  afterEach(() => { cleanup(); useI18nStore.getState().setLocale("ar"); });

  // On production the browser drew 48 beside «delivery» and 45.00 beside «invoices»: numbers between Arabic
  // words on an English page. Each number and its word are now a piece of their own.
  it.each([["ar", ["48 فاتورة", "مرتجعات 503.50", "منها توصيل 45.00"]], ["en", ["48 invoices", "Returns 503.50", "Delivery included 45.00"]]] as const)(
    "keeps each number with its word (%s)", async (locale, pieces) => {
      state.rows = ROWS;
      useI18nStore.getState().setLocale(locale);
      show();
      const count = await screen.findByText((_, e) => e?.tagName === "SPAN" && e.textContent === pieces[0]);
      const line = [...count.parentElement!.children].map((e) => [e.tagName, e.textContent]);
      expect(line.map(([tag]) => tag)).toEqual(["SPAN", "SPAN", "SPAN"]);
      pieces.forEach((p, i) => expect(line[i][1]).toContain(p));
    });
});
