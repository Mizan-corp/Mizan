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
/** With `only`, what the cashier's role holds and nothing else. */
const may = vi.hoisted(() => ({ only: null as string[] | null }));
vi.mock("@/stores/auth", () => {
  const state = { user: { id: "u1", full_name: "Hana Aly" }, tenant: null, can: (perm: string) => !may.only || perm.split("|").some((p) => may.only!.includes(p)) };
  return { useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});
const stock = vi.hoisted(() => ({ kept: null as object | null }));
vi.mock("../offlineTill", async (real) => ({ ...(await real<object>()), syncCatalogue: async () => null, keptCatalogue: async () => null, freshCatalogue: async () => stock.kept }));
vi.mock("@app/lib/saleSync", async (real) => ({ ...(await real<object>()), checkout: async (sale: { receipt: Sold }, _: boolean, send: () => Promise<unknown>) => (cut.off ? (cut.kept = sale, { id: "4f2a91c7-0000-4000-8000-000000000000" }) : { id: "1", recorded: await send() }) }));

import { ToastProvider } from "@/components/ui";
import { UNREAD } from "../money";
import TillPage from "../screens/TillPage";
import type { Sold } from "../temporaryReceipt";

const TEA = "6221000000039", GUM = "96385074"; // an EAN-13 and an EAN-8
const CHEESE = "6221000000058"; // weighed
const PRODUCTS = [[TEA, "شاي", "45.00"], [GUM, "لبان", "5.00"], ["MZ-100", "كيس", "1.00"], [CHEESE, "جبنة", "120.00"]]
  .map(([id, name, retail_price]) => ({ id, name, barcode: id, unit: id === CHEESE ? "كجم" : "قطعة", retail_price, wholesale_price: "0", current_qty: "50", extra: {} }));
const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "b", name: "الفرع", mine: true }], "/shifts/current": { id: "s", started_at: "2026-12-29T08:00:00Z" },
  "/products": { items: PRODUCTS }, "/pos/settings": { values: { allow_price_override: true } }, "/wallets": [], "/sales/receipt/blank": { page: "", words: {} }, "/sales/discount-limit": { percent: "50" },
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
  slow = null; cut.off = false; stock.kept = null; may.only = null;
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

/** He opens it here, so he finds where it is closed. */
it.each(["counter", "tablet", "phone"] as const)("who has only his own shift gets to the drawer, and nowhere he may not go (%s)", async (at) => {
  may.only = ["pos", "shifts:own"];
  await open(at);
  if (at !== "counter") await press("القايمة");
  expect((await screen.findByRole("link", { name: "الدرج" })).getAttribute("href")).toMatch(/\/shifts$/);
  expect(screen.queryByRole("link", { name: "الفواتير" })).toBeNull();
  expect(screen.queryByRole("link", { name: "العملاء" })).toBeNull();
}, 30_000);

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

  it.each(["counter", "tablet", "phone"] as const)("a medicine that has all expired stays off the bill, and the till says why until it is closed (%s)", async (at) => {
    const gone = { ...PRODUCTS[0]!, id: "11111111", barcode: "11111111", name: "منتهي", unit: "علبة", current_qty: "0", expired_qty: "3" };
    const answer = api.get.getMockImplementation()!;
    api.get.mockImplementation(async (path: string) => (path === "/pos/scan/11111111" ? { product: gone, qty: "1", available: "0" } : answer(path)));
    await open(at);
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

  it("more than there is stops the sale at its line before the money, where it may not be sold", async () => {
    const kept = (stock_checked: boolean, left: string) => ({ warehouse_id: "b", stock_checked, products: PRODUCTS.map((p) => ({ ...p, tracked: true, current_qty: left })) });
    stock.kept = kept(true, "50");
    await open("counter");
    await scan(TEA, 1);
    type(`51*${GUM}`, "Enter");
    await screen.findByText("«لبان» المتاح منه 50 بس. عدّله الأول.");
    act(() => fireEvent.click(lines()[1]));
    expect(screen.getByRole<HTMLButtonElement>("button", { name: /^تم الدفع/ }).disabled).toBe(true);
    type("", "F2");
    await waitFor(() => expect(lines()[0].getAttribute("aria-current")).toBe("true"));
    expect(sold()).toEqual([]);
    await press("خليها 50");
    await waitFor(() => expect(screen.getByRole<HTMLButtonElement>("button", { name: /^تم الدفع/ }).disabled).toBe(false));
    type("", "F2");
    await waitFor(() => expect(sold()).toHaveLength(1));
  }, 30_000);

  it("a delivery that came in since the scan, or a seller who may go below the stock: nothing stops it", async () => {
    for (const kept of [{ stock_checked: true, left: "60" }, { stock_checked: false, left: "50" }]) {
      stock.kept = { warehouse_id: "b", stock_checked: kept.stock_checked, products: PRODUCTS.map((p) => ({ ...p, tracked: true, current_qty: kept.left })) };
      await open("counter");
      type(`51*${TEA}`, "Enter");
      await screen.findByText("المتاح 50 بس");
      type("", "F2");
      await waitFor(() => expect(sold()).toHaveLength(1));
      expect(sold()[0].items[0].qty).toBe("51");
      cleanup(); api.post.mockClear(); localStorage.clear(); sessionStorage.clear();
    }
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

describe("on an upright tablet", () => {
  it("«آجل» stays while a line is corrected, and nothing is written as paid", async () => {
    await open("tablet");
    await scan(TEA, 1);
    await press(/^ادفع/); await press("آجل", "radio"); await press(/أحمد/);
    await press(/شاي/); // back to the line
    await press("2");
    await press(/^ادفع/);
    expect((await screen.findByRole("radio", { name: "آجل" })).getAttribute("aria-checked")).toBe("true");
    await press(/^سجّل على الحساب/);
    await waitFor(() => expect(sold()).toHaveLength(1));
    expect(sold()[0]).toMatchObject({ is_credit: true, customer_id: "m", paid_amount: "0.00" });
  }, 30_000);

  it("a sale being recorded can't be held", async () => {
    await open("tablet");
    await screen.findByText(/الوردية من/);
    await scan(TEA, 1);
    api.post.mockImplementation(() => new Promise(() => {}));
    await press(/^ادفع/); await press(/^تم الدفع/);
    await waitFor(() => expect(sold()).toHaveLength(1));
    expect(screen.getByRole("button", { name: "المزيد", hidden: true }).closest("[inert]")).not.toBeNull();
    type("", "F4");
    expect(localStorage.getItem("mizan.held_bills")).toBeNull();
    expect(lines()).toHaveLength(1);
  }, 30_000);
});

describe("on a phone", () => {
  const line = () => press(/شاي/);
  it("one more scanned while its line is open is still there once that is closed", async () => {
    await open("phone");
    await scan(TEA, 1);
    await line();
    const box = await screen.findByLabelText<HTMLInputElement>("الكمية");
    act(() => { box.focus(); box.select(); });
    type(TEA, "Enter");
    await waitFor(() => expect(box.value).toBe("2"));
    await press(/^تمام/);
    await press(/^ادفع/); await press(/^تم الدفع/);
    await waitFor(() => expect(sold()).toHaveLength(1));
    expect(sold()[0].items[0].qty).toBe("2");
  }, 30_000);

  it("sold on a phone without a connection: its temporary receipt is one tap away", async () => {
    cut.off = true;
    await open("phone");
    await scan(TEA, 1);
    await press(/^ادفع/); await press(/^تم الدفع/);
    await screen.findByText("T-4F2A-91C7");
    expect(screen.getByRole("button", { name: "طباعة إيصال مؤقت" })).toBeTruthy();
    expect(cut.kept!.receipt).toMatchObject({ ways: [["cash", "45.00"]], total: "45.00" });
  }, 30_000);

  it("«1,500» of what is weighed is asked about in its line's sheet", async () => {
    await open("phone");
    await scan(CHEESE, 1);
    await press(/جبنة/);
    const box = await screen.findByLabelText<HTMLInputElement>("الكمية");
    fireEvent.change(box, { target: { value: "1,500" } });
    expect(screen.queryByText("تقصد كام؟")).toBeNull(); // not while it is being typed
    await press(/^تمام/);
    expect(screen.getByText("تقصد كام؟")).toBeTruthy();
    await press("1.5 كجم");
    expect(box.value).toBe("1.5");
    await press(/^تمام/);
    await press(/^ادفع/); await press(/^تم الدفع/);
    await waitFor(() => expect(sold()).toHaveLength(1));
    expect(sold()[0].items[0].qty).toBe("1.5");
  }, 30_000);

  it("a price that can't be read is said, and isn't the product's own; looked at and closed, the line has none", async () => {
    await open("phone");
    await scan(TEA, 1);
    await line(); await press("السعر", "tab");
    const box = await screen.findByLabelText<HTMLInputElement>("السعر");
    fireEvent.change(box, { target: { value: "12.505" } });
    await press(/^تمام/);
    expect(box.getAttribute("aria-invalid")).toBe("true");
    expect(screen.getByText(UNREAD)).toBeTruthy();
    fireEvent.change(box, { target: { value: "45" } });
    await press(/^تمام/);
    // The till keeps the open cart: in this window's own storage while it can't tell windows apart.
    const kept = JSON.stringify({ ...localStorage, ...sessionStorage });
    expect(kept).toContain("retail_price");
    expect(kept).not.toMatch(/\\"price\\"/);
  }, 30_000);

  it("a scan under an open window is told of, and adds nothing", async () => {
    await open("phone");
    await scan(TEA, 1);
    await press("المزيد");
    await screen.findByText("احفظها عرض سعر");
    act(() => (document.activeElement as HTMLElement).blur());
    sound.error.mockClear();
    type(GUM, "Enter");
    expect(sound.error).toHaveBeenCalled();
    expect(await screen.findByText(/اللي اتمسح ما اتضافش/)).toBeTruthy();
  }, 30_000);
});
