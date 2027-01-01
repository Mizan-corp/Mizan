// @vitest-environment jsdom
// A sale's answer is lost on a device that can't keep the sale: whatever the cashier does next, it is recorded once, and
// they are told what was recorded.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/sound", async (real) => ({ ...(await real<object>()), sound: new Proxy({}, { get: () => () => {} }) }));
vi.mock("@/lib/api", () => ({
  api, apiUrl: (p: string) => p, ApiError: class extends Error { constructor(readonly status: number, message: string, readonly body?: unknown) { super(message); } },
  isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn(),
}));
vi.mock("@/stores/auth", () => {
  const state = { user: { id: "u1", full_name: "Hana Aly" }, tenant: null, can: () => true };
  return { useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});
vi.mock("../offlineTill", async (real) => ({ ...(await real<object>()), syncCatalogue: async () => null, keptCatalogue: async () => null }));
vi.mock("@app/lib/saleSync", async (real) => {
  const { NotKept } = await vi.importActual<typeof import("@app/lib/offline")>("@app/lib/offline");
  return { ...(await real<object>()), checkout: async (_: unknown, __: boolean, send: () => Promise<{ id: string }>) => {
    const recorded = await send().catch(() => { throw new NotKept(true); });
    return { id: recorded.id, recorded };
  } };
});

import { ToastProvider } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { D } from "@/lib/format";
import { recordedBefore, recordedOtherwise, type SaleResult } from "@app/lib/alreadyRecorded";
import PosPage from "../PosPage";

const PRODUCTS = [["tea", "شاي", "45.00"], ["gum", "لبان", "5.00"]]
  .map(([id, name, retail_price]) => ({ id, name, barcode: id, unit: "قطعة", retail_price, wholesale_price: "0", current_qty: "50", extra: {} }));
const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "b", name: "الفرع", mine: true }], "/shifts/current": { id: "s", started_at: "2026-12-29T08:00:00Z" },
  "/products": { items: PRODUCTS }, "/pos/settings": { values: {} }, "/wallets": [{ id: "w", name: "فودافون كاش", type: "mobile" }],
  "/sales/discount-limit": { percent: "50" }, "/settings/workspace-profile": { activity: "general", variants: {}, fields: {} },
  "/customers": [{ id: "m", name: "أحمد", phone: null, balance: "0", credit_limit: null }],
};
interface Sent { local_id: string; customer_id: string | null; items: { product_id: string; qty: string; unit_price: string }[]; is_credit: boolean; payment_method: string; wallet_id: string | null }
/** The shop's sales, one for each `local_id`, as the server keeps them. */
const sales = new Map<string, SaleResult>();
let lost = false;

beforeEach(() => {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: /1024|fine/.test(q), addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} }));
  Element.prototype.scrollIntoView = () => {}; // jsdom has none
  api.get.mockImplementation(async (path: string) => {
    if (!path.startsWith("/pos/scan/")) return ANSWERS[path] ?? null;
    const product = PRODUCTS.find((p) => p.id === decodeURIComponent(path.slice(10)));
    return product ? { product, qty: "1", available: "50" } : null;
  });
  api.post.mockImplementation(async (path: string, sent: Sent) => {
    if (path !== "/sales") return {};
    const before = sales.get(sent.local_id);
    const total = sent.items.reduce((sum, i) => sum + Number(i.qty) * Number(i.unit_price), 0).toFixed(2);
    const sale = before ?? {
      id: sent.local_id, invoice_number: `INV-${sales.size + 1}`, customer_id: sent.customer_id, customer_name: sent.customer_id && "أحمد", items: sent.items,
      payments: [{ method: sent.is_credit ? "credit" : sent.payment_method, amount: total, wallet_id: sent.wallet_id }],
    };
    sales.set(sent.local_id, sale);
    const lines = (s: { items?: { product_id: string; qty: string }[] }) => s.items!.map((i) => `${i.product_id} ${Number(i.qty)}`).sort().join();
    if (before && lines(before) !== lines(sent)) throw new ApiError(409, `اتسجّلت قبل كده برقم ${before.invoice_number}`, { detail: "", recorded: before });
    if (lost) { lost = false; throw new Error("lost"); }
    return { ...sale, already_recorded: !!before };
  });
});
afterEach(() => { cleanup(); sales.clear(); lost = false; vi.unstubAllGlobals(); vi.clearAllMocks(); localStorage.clear(); sessionStorage.clear(); });

const press = async (name: string | RegExp, role = "button") => { const el = await screen.findByRole(role, { name }); await act(async () => { fireEvent.click(el); }); };
const scan = async (code: string, name: string) => {
  const box = await screen.findByPlaceholderText(/باركود/);
  fireEvent.change(box, { target: { value: code } });
  fireEvent.keyDown(box, { key: "Enter" });
  await screen.findByLabelText(`كمية ${name}`);
};
const toPay = async () => { fireEvent.keyDown(window, { key: "F2" }); await screen.findByRole("dialog", { name: "إتمام الدفع والمحاسبة" }); };
const confirm = async () => { await press(/^تأكيد/); await waitFor(() => expect(screen.queryByRole("button", { name: /^تأكيد/ })?.hasAttribute("disabled")).not.toBe(true)); };
const open = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ToastProvider><PosPage /></ToastProvider></MemoryRouter></QueryClientProvider>);
/** A cash sale of one tea whose answer never came. */
async function paidAndLost() {
  open();
  await scan("tea", "شاي");
  await toPay();
  lost = true;
  await confirm();
  const [, button] = (await screen.findByText(/النت قطع قبل ما رقم الفاتورة يظهر/)).textContent!.match(/دوس «(.+)» تاني/)!;
  expect(screen.getByRole("button", { name: /^تأكيد/ }).textContent!.replace(/ \[F2\]$/, "")).toBe(button);
  expect(sales.size).toBe(1);
}
const told = async () => within(await screen.findByRole("dialog", { name: "البيعة دي اتسجّلت قبل كده" }));

it("the same again is done, with nothing to read", async () => {
  await paidAndLost();
  await confirm();
  await screen.findByRole("dialog", { name: /تم تسجيل البيع بنجاح/ });
  expect(sales.size).toBe(1);
}, 30_000);

it("paid on a wallet the second time: it says it was recorded in cash, and the cart isn't there to pay again", async () => {
  await paidAndLost();
  fireEvent.change(screen.getAllByPlaceholderText("0.00")[0], { target: { value: "" } }); // the wallets show once no cash is typed
  fireEvent.change((await screen.findByText(/^فودافون كاش/)).closest("select")!, { target: { value: "w" } });
  await confirm();
  const says = await told();
  expect(says.getByText("INV-1")).toBeTruthy();
  expect(says.getByText("كاش")).toBeTruthy();
  expect(says.queryByText(/مش فيها/)).toBeNull();
  expect(sales.size).toBe(1);
  expect(screen.queryByLabelText("كمية شاي")).toBeNull();
}, 30_000);

it("put on a customer's account the second time: still one sale, the one in cash", async () => {
  await paidAndLost();
  await press("بيع آجل (على الحساب)", "radio");
  fireEvent.change(await screen.findByLabelText("العميل المستحق عليه الفاتورة"), { target: { value: "m" } });
  await confirm();
  expect((await told()).getByText("كاش")).toBeTruthy();
  expect(sales.size).toBe(1);
}, 30_000);

it("one more product the second time: it names the one that wasn't recorded", async () => {
  await paidAndLost();
  await press("إغلاق النافذة");
  await scan("gum", "لبان");
  await toPay();
  await confirm();
  const says = await told();
  expect(says.getByText("صنف واحد")).toBeTruthy();
  expect(says.getByText(/مش فيها: لبان\./)).toBeTruthy();
  expect(says.getByText(/^لو الدفع كان غير كده/)).toBeTruthy(); // it isn't told to return the sale for what it lacks
  expect(sales.size).toBe(1);
}, 30_000);

it.each([
  ["cancelled", { status: "cancelled" }, /^الفاتورة دي اتلغت بعد ما اتسجّلت/],
  ["returned", { status: "confirmed", returns_total: "45.00" }, /^اترجع منها .*45.*بعد ما اتسجّلت/],
] as const)("%s before its number was seen: the cashier is told, and it isn't sold as a new one", async (_, since, words) => {
  await paidAndLost();
  for (const [id, sale] of sales) sales.set(id, { ...sale, ...since });
  await confirm();
  const says = await told();
  expect(says.getByText(words)).toBeTruthy();
  expect(says.queryByText(/اعملها مرتجع/)).toBeNull();
  expect(sales.size).toBe(1);
}, 30_000);

it("only the refusal that says what was recorded is an answer", () => {
  const was = { id: "s", invoice_number: "INV-1" };
  expect(recordedOtherwise(new ApiError(409, "", { recorded: was }))).toEqual({ ...was, already_recorded: true });
  for (const e of [new ApiError(409, "", { detail: "لموظف تاني" }), new ApiError(400, "", { recorded: was }), new ApiError(409, ""), new Error("lost")]) expect(recordedOtherwise(e)).toBeNull();
});

it("held and brought back: still the same sale", async () => {
  await paidAndLost();
  await press("إغلاق النافذة");
  fireEvent.keyDown(window, { key: "F4" });
  await waitFor(() => expect(screen.queryByLabelText("كمية شاي")).toBeNull());
  fireEvent.keyDown(window, { key: "F4" });
  await press("استئناف");
  await toPay();
  await confirm();
  await screen.findByRole("dialog", { name: /تم تسجيل البيع بنجاح/ });
  expect(sales.size).toBe(1);
}, 30_000);

it("the page reloaded, and a product added: still the same sale", async () => {
  await paidAndLost();
  cleanup();
  open();
  await screen.findByLabelText("كمية شاي");
  await scan("gum", "لبان");
  await toPay();
  await confirm();
  expect((await told()).getByText(/مش فيها: لبان\./)).toBeTruthy();
  expect(sales.size).toBe(1);
}, 30_000);

it("the next customer's cart is another sale", async () => {
  await paidAndLost();
  await press("إغلاق النافذة");
  await press("حذف الصنف");
  await scan("gum", "لبان");
  await toPay();
  await confirm();
  await screen.findByRole("dialog", { name: /تم تسجيل البيع بنجاح/ });
  expect(sales.size).toBe(2);
}, 30_000);

it("a quotation says it was saved, with its number, and not that it was sold", async () => {
  open();
  await scan("tea", "شاي");
  await toPay();
  api.post.mockResolvedValueOnce({ id: "q", invoice_number: "QUO-000001", status: "quotation", items: [] });
  await press("عرض سعر");
  const says = within(await screen.findByRole("dialog", { name: "تم حفظ عرض السعر ✓" }));
  expect(says.getByText("QUO-000001")).toBeTruthy();
  expect(says.queryByText(/فاتورة المسجلة/)).toBeNull();
  expect(sales.size).toBe(0);
}, 30_000);

it("a payment added by wallet starts on this branch's own, and another branch's isn't offered", async () => {
  api.get.mockImplementation(async (path: string) => path === "/wallets"
    ? [{ id: "far", name: "محفظة أكتوبر", type: "mobile", warehouse_id: "c" }, { id: "all", name: "محفظة الشركة", type: "mobile" }, { id: "own", name: "محفظة الفرع", type: "mobile", warehouse_id: "b" }]
    : path.startsWith("/pos/scan/") ? { product: PRODUCTS[0], qty: "1", available: "50" } : ANSWERS[path] ?? null);
  open();
  await scan("tea", "شاي");
  await toPay();
  await press("+ إضافة دفعة");
  const box = screen.getByText("محفظة الفرع").closest("select")!;
  expect(box.value).toBe("own");
  expect([...box.options].map((o) => o.text)).toEqual(["اختر المحفظة", "محفظة الفرع", "محفظة الشركة"]);
}, 30_000);

it("a transfer that named no account and went into the only one is the same payment, and another account isn't", () => {
  const sent = { customer_id: null, items: [{ product_id: "tea", qty: "1" }], is_credit: false, payment_method: "bank", wallet_id: null, paid_amount: "50" };
  const got = { id: "s", invoice_number: "INV-1", already_recorded: true, items: sent.items, payments: [{ method: "bank", amount: "50.00", safe_id: "misr" }] };
  expect(recordedBefore(sent, D("50"), got)).toBeNull();
  expect(recordedBefore({ ...sent, safe_id: "misr" }, D("50"), got)).toBeNull();
  expect(recordedBefore({ ...sent, safe_id: "cib" }, D("50"), got)?.paid).toEqual(got.payments);
});
