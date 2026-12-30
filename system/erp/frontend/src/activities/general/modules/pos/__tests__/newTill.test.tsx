// @vitest-environment jsdom
// The new till as a cashier drives it, at a counter, on an upright tablet and on a phone: what goes to the server.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
const sound = vi.hoisted(() => ({ click: vi.fn(), error: vi.fn(), scan: vi.fn(), success: vi.fn(), hold: vi.fn(), warning: vi.fn() }));
/** With `off`, no connection: the sale stays on the device, as `kept`. */
const cut = vi.hoisted(() => ({ off: false, kept: null as { receipt: Sold } | null }));
vi.mock("@/lib/sound", async (real) => ({ ...(await real<object>()), sound }));
vi.mock("@/lib/api", () => ({
  api, apiUrl: (p: string) => p, ApiError: class extends Error { status = 0; }, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn(),
}));
vi.mock("@/stores/auth", () => {
  const state = { user: { id: "u1", full_name: "Hana Aly" }, tenant: null, can: () => true };
  return { useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});
vi.mock("../offlineTill", async (real) => ({ ...(await real<object>()), syncCatalogue: async () => null, keptCatalogue: async () => null }));
vi.mock("@app/lib/saleSync", async (real) => ({ ...(await real<object>()), checkout: async (sale: { receipt: Sold }, _: boolean, send: () => Promise<unknown>) => (cut.off ? (cut.kept = sale, { id: "4f2a91c7-0000-4000-8000-000000000000" }) : { id: "1", recorded: await send() }) }));

import { ToastProvider } from "@/components/ui";
import TillPage from "../screens/TillPage";
import type { Sold } from "../temporaryReceipt";

const TEA = "6221000000039", GUM = "96385074"; // an EAN-13 and an EAN-8
const CHEESE = "6221000000058"; // weighed
const PRODUCTS = [[TEA, "شاي", "45.00"], [GUM, "لبان", "5.00"], ["MZ-100", "كيس", "1.00"], [CHEESE, "جبنة", "120.00"]]
  .map(([id, name, retail_price]) => ({ id, name, barcode: id, unit: id === CHEESE ? "كجم" : "قطعة", retail_price, wholesale_price: "0", current_qty: "50", extra: {} }));
const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "b", name: "الفرع", mine: true }], "/shifts/current": { id: "s", started_at: "2026-12-29T08:00:00Z" },
  "/products": { items: PRODUCTS }, "/pos/settings": { values: { allow_price_override: true } }, "/wallets": [], "/sales/receipt/blank": { page: "", units: {}, words: {} }, "/sales/discount-limit": { percent: "50" },
  "/customers": [{ id: "m", name: "أحمد", phone: null, balance: "0", credit_limit: null }], "/settings/workspace-profile": { activity: "general", variants: {}, fields: {} },
};
/** Holds back a scan's answer until it is let go. */
let slow: Promise<void> | null = null;

async function open(at: "counter" | "tablet" | "phone") {
  vi.stubGlobal("matchMedia", (q: string) => ({
    matches: at === "counter" ? /1024/.test(q) : at === "tablet" ? /768/.test(q) : false, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {},
  }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ToastProvider><TillPage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  await screen.findByLabelText("امسح أو ابحث");
  await waitFor(() => expect(api.get.mock.calls.some(([path]) => path === "/shifts/current")).toBe(true));
}

/** What a reader or a hand types: each key to what has the focus, then its character there. */
function type(text: string, ...keys: string[]) {
  for (const k of [...text, ...keys]) {
    const on = document.activeElement ?? document.body;
    if (!fireEvent.keyDown(on, { key: k }) || k.length > 1) continue;
    const to = document.activeElement;
    if (!(to instanceof HTMLInputElement)) continue;
    const from = to.selectionStart ?? to.value.length, end = to.selectionEnd ?? from;
    fireEvent.input(to, { target: { value: to.value.slice(0, from) + k + to.value.slice(end) } });
    to.setSelectionRange(from + 1, from + 1);
  }
}
const lines = () => within(screen.getByRole("list", { name: "الفاتورة" })).getAllByRole("listitem");
const scan = async (code: string, then: number) => { type(code, "Enter"); await waitFor(() => expect(lines()).toHaveLength(then)); };
const press = async (name: string | RegExp, role = "button") => { const el = await screen.findByRole(role, { name }); await act(async () => { el.focus(); fireEvent.click(el); }); };
const sold = () => api.post.mock.calls.filter(([path]) => path === "/sales").map(([, sent]) => sent as { is_credit: boolean; paid_amount: string; customer_id: string; items: { qty: string; unit_price: string }[] });
const received = () => screen.getByLabelText<HTMLInputElement>("استلمت");

beforeEach(() => {
  slow = null; cut.off = false;
  Element.prototype.scrollIntoView = () => {}; // jsdom has none
  api.get.mockImplementation(async (path: string) => {
    if (!path.startsWith("/pos/scan/")) return ANSWERS[path] ?? null;
    await slow;
    const product = PRODUCTS.find((p) => p.id === decodeURIComponent(path.slice(10)));
    return product ? { product, qty: "1", available: "50" } : null;
  });
  api.post.mockResolvedValue({ id: "1", invoice_number: "INV-1", total_amount: "45.00" });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks(); localStorage.clear(); sessionStorage.clear(); });

describe("at a counter", () => {
  it("a quantity that can't be sold stops the sale, and stays as it was typed", async () => {
    await open("counter");
    await scan(TEA, 1);
    const qty = screen.getByLabelText<HTMLInputElement>("كمية شاي");
    act(() => qty.focus());
    type("1.2", "F2");
    await waitFor(() => expect(qty.getAttribute("aria-invalid")).toBe("true"));
    expect(qty.value).toBe("1.2");
    expect(sold()).toEqual([]);
    type("12", "Enter", "F2");
    await waitFor(() => expect(sold()).toHaveLength(1));
    expect(sold()[0].items[0].qty).toBe("12");
  }, 30_000);

  it("«1,500» of what is weighed is asked about, on its line and before its name", async () => {
    await open("counter");
    type("1,500*جبن");
    await press(/^جبنة/, "option");
    expect(screen.getByText("«جبنة» لسه ما اتضافش. كتبت 1,500.")).toBeTruthy();
    await press("1.5 كجم");
    await waitFor(() => expect(lines()).toHaveLength(1));
    expect(screen.queryByText(/لسه ما اتضافش/)).toBeNull();
    const qty = screen.getByLabelText<HTMLInputElement>("كمية جبنة");
    expect(qty.value).toBe("1.5");
    act(() => qty.focus());
    type("2,250", "F2");
    await screen.findByText("تقصد كام؟");
    expect(sold()).toEqual([]);
    await press("2.25 كجم");
    type("", "F2");
    await waitFor(() => expect(sold()).toHaveLength(1));
    expect(sold()[0].items[0].qty).toBe("2.25");
  }, 30_000);

  it("an amount being typed is typed to its end, though a scan's answer comes meanwhile", async () => {
    await open("counter");
    await scan(TEA, 1);
    let answer = () => {};
    slow = new Promise((done) => { answer = done; });
    type(GUM, "Enter", "Enter"); // the second, on an empty box: to the money
    expect(document.activeElement).toBe(received());
    type("20");
    await act(async () => { answer(); });
    await waitFor(() => expect(lines()).toHaveLength(2));
    type("0");
    expect(received().value).toBe("200");
  }, 30_000);

  it("a short barcode, or a code with letters, over an amount being typed: the product is added and the amount stays", async () => {
    await open("counter");
    await scan(TEA, 1);
    act(() => received().focus());
    type("500"); await scan(GUM, 2);
    await waitFor(() => expect(received().value).toBe("500"));
    act(() => received().focus());
    await scan("MZ-100", 3);
    expect(received().value).toBe("500");
    expect(screen.queryByRole("button", { name: /^شيل .* من هنا$/ })).toBeNull(); // no missed code
  }, 30_000);

  it("a medicine that has all expired stays off the bill, and the till says why until it is closed", async () => {
    const gone = { ...PRODUCTS[0]!, id: "11111111", barcode: "11111111", name: "منتهي", unit: "علبة", current_qty: "0", expired_qty: "3" };
    const answer = api.get.getMockImplementation()!;
    api.get.mockImplementation(async (path: string) => (path === "/pos/scan/11111111" ? { product: gone, qty: "1", available: "0" } : answer(path)));
    await open("counter");
    await scan(TEA, 1);
    type("11111111", "Enter");
    const why = "«منتهي» مفيش منه حاجة تتباع في الفرع ده: الـ3 علب صلاحيتها منتهية. ما اتضافش للفاتورة.";
    expect(await screen.findByText(why)).toBeTruthy();
    await scan(GUM, 2); // only the tea and the gum
    expect(screen.getAllByText(why)).toHaveLength(1);
    await press("شيل منتهي من هنا");
    expect(screen.queryByText(why)).toBeNull();
    expect(lines()).toHaveLength(2);
  }, 30_000);

  it("F4 right behind a scan holds the sale with that product in it", async () => {
    await open("counter");
    let answer!: () => void;
    slow = new Promise((r) => { answer = r; });
    type(TEA, "Enter", "F4");
    expect(localStorage.getItem("mizan.held_bills")).toBeNull();
    await act(async () => answer());
    await waitFor(() => expect(JSON.parse(localStorage.getItem("mizan.held_bills") ?? "[]")).toMatchObject([{ cart: [{ product: { id: TEA }, qty: "1" }] }]));
    expect(screen.queryByRole("list", { name: "الفاتورة" })).toBeNull();
  }, 30_000);

  it("F2 right behind the next sale's first scan sells it, however late its answer comes", async () => {
    await open("counter");
    await scan(TEA, 1);
    type("", "F2");
    await screen.findByText(/اتباعت/);
    let answer!: () => void;
    slow = new Promise((r) => { answer = r; });
    type(GUM, "Enter", "F2");
    expect(sold()).toHaveLength(1);
    await act(async () => answer());
    await waitFor(() => expect(sold()).toHaveLength(2));
    expect(sold()[1].items).toMatchObject([{ product_id: GUM, qty: "1" }]);
  }, 30_000);

  it("sold without a connection: it has a temporary number and receipt, which says how it was paid", async () => {
    cut.off = true;
    await open("counter");
    await scan(TEA, 1);
    await press("بنك", "radio");
    await press(/^التحويل وصل/);
    await screen.findByText("T-4F2A-91C7");
    expect(screen.getByRole("button", { name: "طباعة إيصال مؤقت" })).toBeTruthy();
    expect(cut.kept!.receipt).toMatchObject({ ways: [["bank", "45.00"]], owed: "0.00", total: "45.00", customer: "" });
    await press("بيعة جديدة");
    await scan(GUM, 1);
    await press("آجل", "radio");
    await press(/أحمد/);
    await press(/^سجّل على الحساب/);
    await waitFor(() => expect(cut.kept!.receipt).toMatchObject({ ways: [], owed: "5.00", customer: "أحمد" }));
  }, 30_000);

  it("a sale that was recorded before another way says so, and stays until it is read", async () => {
    await open("counter");
    await scan(TEA, 1);
    api.post.mockResolvedValue({ id: "1", invoice_number: "INV-1", already_recorded: true, items: [{ product_id: TEA, qty: "1" }], payments: [{ method: "wallet", amount: "45.00" }] });
    type("", "F2");
    const says = within((await screen.findByText("البيعة دي اتسجّلت قبل كده")).parentElement!);
    expect(says.getByText("محفظة")).toBeTruthy();
    type(GUM, "Enter"); // the next customer's goods don't take it away
    expect(await screen.findByText(/^اقرا الأول اللي مكتوب/)).toBeTruthy();
    expect(screen.getByText("INV-1")).toBeTruthy();
    await press("بيعة جديدة");
    await scan(GUM, 1);
    expect(screen.queryByText("INV-1")).toBeNull();
  }, 30_000);
});
