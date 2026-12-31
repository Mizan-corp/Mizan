// @vitest-environment jsdom
// Paying an order with the till's own payment step: what is sent, and what the screen says after it.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useI18nStore } from "@/i18n";
import { useAuth, type User } from "@/stores/auth";
import { useConnection } from "@app/lib/connection";
import type { Order, OrderLine, PayBody } from "../ordersApi";
import type { Dish } from "../setupApi";

const srv = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn(), postForm: vi.fn() }));
const on = vi.hoisted(() => ({ wide: true, most: "0" }));
const print = vi.hoisted(() => ({ printDocument: vi.fn(async () => undefined), printReceipt: vi.fn(async () => undefined), receiptParams: () => ({ lang: "ar" }) }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: srv }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "b1", branchName: "فرع المعادي", warehouses: [{ id: "b1" }], noBranch: false }) }));
vi.mock("@app/lib/nav", () => ({ useRoleScreens: () => ({ isPending: false }), useFeature: () => true }));
vi.mock("@app/lib/deviceStore", async (real) => ({ ...(await real<typeof import("@app/lib/deviceStore")>()), kvGet: async () => undefined, kvSet: async () => undefined }));
vi.mock("@app/lib/documents", () => print);
vi.mock("@activities/general/modules/pos/api", () => ({ useCurrentShift: () => ({ data: { id: "s" }, isPending: false, isError: false }), useDiscountLimit: () => on.most, usePosSettings: () => ({ requireActiveShift: true }) }));
import HallPage from "./HallPage";
import OrderPage from "./OrderPage";

const NOW = "2026-12-29T21:00:00+02:00";
const tea: Dish = { id: "tea", name: "شاي", name_en: null, section_id: "s1", price: "20.00", made_here: true, sizes: [], groups: [], sold_out: false, station_id: null, image_url: null, is_demo: false };
const line = (more: Partial<OrderLine> = {}): OrderLine => ({ id: "l1", product_id: "tea", name: "شاي", options: [], note: null, qty: "2.000", price: "20.00", due: "40.00", covered: "0", state: "handed", sent_at: "2026-12-29T20:42:00+02:00", cancel_reason: null, cancelled_by: null, ...more });
const order = (more: Partial<Order> = {}): Order => ({ id: "o1", kind: "table", table_id: "t1", table: "1", number: 7, people: 2, call_out: null, waiter: "محمود", opened_at: "2026-12-29T20:42:00+02:00", state: "bill", to_carry: false, paid: false, handed_over: true, total: "40.00", tax: "0", lines: [line()], before: "40.00", discount: null, bill_old: null, already_paid: "0", shares: [], ...more });
const paid = (o: Order, more = {}) => ({ order: { ...o, paid: true }, sale_id: "s1", invoice_number: "INV-9", total: o.total, already_recorded: false, payments: [{ method: "cash", amount: o.total, wallet_id: null }], ...more });
const who = (...permissions: string[]) => useAuth.setState({ user: { id: "u1", username: "m", full_name: "سارة", role: "cashier", permissions } as unknown as User });
let orders: Order[];

afterEach(cleanup);
beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  on.wide = true;
  on.most = "0";
  window.matchMedia = ((q: string) => ({ matches: on.wide, media: q, addEventListener() {}, removeEventListener() {} })) as never;
  Element.prototype.scrollIntoView = () => undefined;
  useConnection.setState({ reachable: true });
  who("restaurant:serve", "restaurant:cancel", "pos");
  orders = [order()];
  srv.put.mockResolvedValue(order());
  srv.get.mockImplementation(async (path: string) => {
    if (path === "/restaurant/menu") return { sections: [{ id: "s1", name: "مشروبات", name_en: null }], groups: [], top: [], dishes: [tea] };
    if (path === "/restaurant/halls") return { halls: [{ id: "h1", name: "الصالة", tables: [{ id: "t1", name: "1", seats: 4 }] }] };
    if (path === "/restaurant/stations") return { stations: [{ id: "k", name: "المطبخ", how: "screen", main: true, sections: [] }] };
    if (path === "/wallets") return [{ id: "w1", name: "فودافون كاش" }];
    if (path === "/safes") return [{ id: "k1", name: "بنك مصر", safe_type: "bank" }];
    if (path === "/customers") return [{ id: "c1", name: "أحمد سمير", phone: "0100", balance: "0", credit_limit: null }];
    if (path === "/restaurant/orders") return { now: NOW, orders };
    return [];
  });
});

const open = (at: string) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ToastProvider><MemoryRouter initialEntries={[at]}><Routes>
      <Route path="/restaurant/tables" element={<HallPage />} /><Route path="/restaurant/orders/:kind/:id?" element={<OrderPage />} />
    </Routes></MemoryRouter></ToastProvider>
  </QueryClientProvider>);
const press = async (name: string | RegExp) => { const [el] = await screen.findAllByRole("button", { name }); await act(async () => { fireEvent.click(el); }); };
const body = (at = 0) => srv.post.mock.calls.filter(([path]) => (path as string).endsWith("/pay"))[at][1] as PayBody;

it("goes from the amber table to the money, and says the change", async () => {
  srv.post.mockImplementation(async () => { orders = []; return paid(order()); });
  open("/restaurant/tables");
  await press(/^ترابيزة 1، عايزين الحساب/);
  await press(/^ادفع\s*40$/);
  fireEvent.change(await screen.findByLabelText("استلمت"), { target: { value: "50" } });
  await press(/^تم الدفع/);
  const said = await screen.findByText("ادّي العميل");
  expect(said.parentElement!.textContent).toContain("10.00");
  expect(srv.post.mock.calls[0][0]).toBe("/restaurant/orders/o1/pay");
  expect(body()).toMatchObject({ total: "40.00", customer_id: null, payments: [{ method: "cash", amount: "40.00" }] });
  expect(body().send).toBeUndefined();
  await press("اطبع الإيصال");
  expect(print.printReceipt).toHaveBeenCalledWith("s1");
  await press("تمام");
  expect(await screen.findByRole("button", { name: /^ترابيزة 1، فاضية/ })).toBeTruthy();
});

it("tries again as the same payment, and shows the new total when the order changed", async () => {
  srv.post.mockRejectedValueOnce(new ApiError(0, "x")).mockImplementationOnce(async () => {
    orders = [order({ total: "60.00", lines: [line({ qty: "3.000" })] })];
    throw new ApiError(409, "الطلب اتغيّر، وبقى 60.00 ج.م. راجعه وادفع تاني.", { total: "60.00" });
  });
  open("/restaurant/tables");
  await press(/^ترابيزة 1/);
  await press(/^ادفع/);
  await press(/^تم الدفع/);
  await press(/^تم الدفع/);
  expect(await screen.findByText("الطلب اتغيّر، وبقى 60.00 ج.م. راجعه وادفع تاني.")).toBeTruthy();
  expect(body(1).request_id).toBe(body(0).request_id);
  await waitFor(() => expect(document.body.textContent).toContain("60.00"));
});

it("says how it was paid when it had been paid another way", async () => {
  srv.post.mockResolvedValue(paid(order(), { already_recorded: true, payments: [{ method: "wallet", amount: "40.00", wallet_id: null }] }));
  open("/restaurant/tables");
  await press(/^ترابيزة 1/);
  await press(/^ادفع/);
  await press(/^تم الدفع/);
  expect(await screen.findByText("الطلب ده اتدفع قبل كده")).toBeTruthy();
  expect(screen.getByText("محفظة")).toBeTruthy();
});

it.each([true, false])("a takeaway is paid as it is ordered (wide: %s)", async (wide) => {
  on.wide = wide;
  orders = [];
  srv.post.mockImplementation(async (path: string, sent: PayBody) => path.endsWith("/price") ? { total: "22.80", tax: "2.80" }
    : paid(order({ kind: "takeaway", table_id: null, table: null, total: "22.80", handed_over: false, lines: [line({ id: sent.send!.lines[0].id, qty: "1.000" })] })));
  open("/restaurant/orders/new");
  await press("ضيف شاي");
  await press(/^ادفع\s*20$/);
  expect(await screen.findByText("ضريبة القيمة المضافة")).toBeTruthy();
  await press(/^تم الدفع/);
  await screen.findByText("المبلغ كامل");
  expect(body()).toMatchObject({ total: "22.80", send: { table_id: null, lines: [{ product_id: "tea", qty: "1", price: "20.00" }] } });
  expect(srv.post.mock.calls.map(([path]) => path)).toEqual(["/restaurant/orders/price", `/restaurant/orders/${body().send!.id}/pay`]);
  expect(Object.keys(localStorage).filter((k) => k.includes("draft"))).toEqual([]);
});

it("can still be sent now and paid later", async () => {
  orders = [];
  srv.post.mockResolvedValue(order({ kind: "takeaway", table_id: null }));
  open("/restaurant/orders/new");
  await press("ضيف شاي");
  await press("ابعته ويدفع بعدين");
  expect(srv.post.mock.calls[0][0]).toBe("/restaurant/orders/send");
});

it("prints the bill, and the table then wants it", async () => {
  orders = [order({ state: "made" })];
  open("/restaurant/tables");
  await press(/^ترابيزة 1/);
  await press("اطبع الحساب");
  expect(print.printDocument).toHaveBeenCalledWith("/restaurant/orders/o1/bill", { lang: "ar" });
  expect(srv.put).toHaveBeenCalledWith("/restaurant/orders/o1/bill", { asked: true });
});

it("never offers a waiter the money", async () => {
  who("restaurant:serve");
  open("/restaurant/tables");
  await press(/^ترابيزة 1/);
  expect(screen.getByText("طلبوا الحساب.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^ادفع|^اطبع الحساب/ })).toBeNull();
});

it("a takeaway that left without paying says what it owes", async () => {
  orders = [order({ kind: "takeaway", table_id: null, table: null, state: "made", total: "65.00" }), order({ id: "o2", kind: "takeaway", table_id: null, table: null, number: 8, state: "ready", to_carry: true, paid: true, handed_over: false })];
  open("/restaurant/tables");
  fireEvent.click(await screen.findByRole("tab", { name: /تيك أواي/ }));
  expect(screen.getByText("عليه").textContent).toContain("65");
  await press(/مدفوع/);
  expect(screen.getByRole("button", { name: "اتسلّم" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^ادفع|^ضيف للطلب/ })).toBeNull();
});

const less = (more: object = {}) => ({ kind: "percent" as const, value: "10.00", off: "4.00", by: "سارة أحمد", at: "2026-12-29T21:01:00+02:00", over: false, most: "4.00", ...more });
const give = async (text: string) => {
  await press("خصم على الحساب كله");
  fireEvent.change(screen.getByRole("textbox", { name: "خصم على الحساب كله" }), { target: { value: text } });
  await press("تمام");
};

it("gives a table's bill a discount, up to what the role may, and everybody reads who gave it", async () => {
  on.most = "10";
  srv.put.mockImplementation(async () => { orders = [order({ discount: less(), total: "36.00", bill_old: "without" })]; return orders[0]; });
  open("/restaurant/tables");
  await press(/^ترابيزة 1، عايزين الحساب/);
  await give("25%");
  expect(screen.getByText(/أقصى خصم .*10%.*4\.00 هنا/)).toBeTruthy();
  expect(srv.put).not.toHaveBeenCalled();
  fireEvent.change(screen.getByRole("textbox", { name: "خصم على الحساب كله" }), { target: { value: "10%" } });
  await press("تمام");
  expect(srv.put.mock.calls[0]).toEqual(["/restaurant/orders/o1/discount", { discount: { kind: "percent", value: "10" } }]);
  expect(await screen.findByText("سارة أحمد")).toBeTruthy();
  expect(screen.getByText("الحساب اتطبع قبل الخصم. اطبعه تاني.")).toBeTruthy();
  await press(/^ادفع\s*36$/);
  expect(await screen.findByText("سارة أحمد")).toBeTruthy();
  srv.post.mockImplementation(async () => paid(orders[0]));
  await press(/^تم الدفع/);
  expect(body()).toMatchObject({ total: "36.00" });
  expect(body().discount).toBeFalsy();
});

it.each([["other", "الحساب اتطبع بالخصم القديم. اطبعه تاني."], ["without", "الحساب اتطبع قبل الخصم. اطبعه تاني."], [null, null]] as const)("names the paper in his hand on the bill (%s)", async (bill_old, said) => {
  orders = [order({ discount: less(), total: "36.00", bill_old })];
  open("/restaurant/tables");
  await press(/^ترابيزة 1، عايزين الحساب/);
  expect(await screen.findByText("سارة أحمد")).toBeTruthy();
  expect(screen.queryByText(/^الحساب اتطبع/)?.textContent ?? null).toBe(said);
});

it("stops the payment when the discount is over the limit, and says who can change it", async () => {
  orders = [order({ discount: less({ over: true }), total: "36.00" })];
  open("/restaurant/tables");
  await press(/^ترابيزة 1، عايزين الحساب/);
  expect((await screen.findByRole("alert")).textContent).toContain("محتاج مدير يغيّره.");
  expect((screen.getByRole("button", { name: /^ادفع/ }) as HTMLButtonElement).disabled).toBe(true);
  expect(screen.queryByRole("button", { name: "خصم على الحساب كله" })).toBeNull();
});

it.each([true, false])("takes a new takeaway's discount to the kitchen's door with its money (wide: %s)", async (wide) => {
  on.wide = wide;
  on.most = "50";
  srv.post.mockImplementation(async (path: string, sent: { discount?: object | null }) =>
    path.endsWith("/price") ? { before: "20.00", off: sent.discount ? "2.00" : "0.00", total: sent.discount ? "18.00" : "20.00", tax: "0.00" } : paid(order({ total: "18.00" })));
  open("/restaurant/orders/new");
  await press("ضيف شاي");
  await press(/^ادفع\s*20$/);
  await give("10%");
  expect(screen.queryByText(/المطلوب كان/)).toBeNull();
  const keypad = () => screen.queryByRole("button", { name: "امسح آخر رقم" });
  expect(keypad()).toBeNull();
  await act(async () => { screen.getByLabelText("استلمت").focus(); });
  expect(!!keypad()).toBe(!wide);
  await press(/^تم الدفع/);
  expect(body()).toMatchObject({ total: "18.00", discount: { kind: "percent", value: "10" }, payments: [{ amount: "18.00" }] });
});

const choose = async (way: string) => { const el = await screen.findByRole("radio", { name: way }); await act(async () => { fireEvent.click(el); }); };

/** The payment step of a table that owes 40, whose cashier may give up to half; what is given comes off as the server would. */
async function payingWithDiscount() {
  on.most = "50";
  srv.put.mockImplementation(async (_: string, { discount }: { discount: { kind: "percent"; value: string } | null }) => {
    const off = discount ? (40 * Number(discount.value)) / 100 : 0;
    orders = [order({ discount: discount && less({ value: discount.value, off: off.toFixed(2) }), total: (40 - off).toFixed(2) })];
    return orders[0];
  });
  srv.post.mockImplementation(async () => paid(orders[0]));
  open("/restaurant/tables");
  await press(/^ترابيزة 1، عايزين الحساب/);
  await press(/^ادفع\s*40$/);
}

it("keeps the wallet that was chosen when a discount is given after it", async () => {
  await payingWithDiscount();
  await choose("محفظة");
  await give("10%");
  expect(screen.queryByText(/المطلوب كان/)).toBeNull();
  await press(/^التحويل وصل/);
  expect(body()).toMatchObject({ total: "36.00", payments: [{ method: "wallet", amount: "36.00", wallet_id: "w1" }] });
});

it("prints the bill again from the payment's own line, and keeps the wallet that was chosen", async () => {
  await payingWithDiscount();
  await choose("محفظة");
  srv.put.mockImplementation(async () => { orders = [order({ discount: less({ value: "20", off: "8.00" }), total: "32.00", bill_old: "other" })]; return orders[0]; });
  await give("20%");
  expect(await screen.findByText("الحساب اتطبع بالخصم القديم. اطبعه تاني.")).toBeTruthy();
  print.printDocument.mockImplementationOnce(async () => { orders = [{ ...orders[0], bill_old: null }]; return undefined; });
  await press("اطبع الحساب");
  expect(print.printDocument).toHaveBeenCalledWith("/restaurant/orders/o1/bill", { lang: "ar" });
  await waitFor(() => expect(screen.queryByText("الحساب اتطبع بالخصم القديم. اطبعه تاني.")).toBeNull());
  await press(/^التحويل وصل/);
  expect(body()).toMatchObject({ total: "32.00", payments: [{ method: "wallet", amount: "32.00", wallet_id: "w1" }] });
});

it("keeps «آجل» and whose account it is", async () => {
  await payingWithDiscount();
  await choose("آجل");
  await press(/^أحمد سمير/);
  await give("10%");
  await press(/^سجّل على الحساب/);
  expect(body()).toMatchObject({ total: "36.00", customer_id: "c1", payments: [{ method: "credit", amount: "36.00" }] });
});

it("clears only the amounts that no longer fit the new total", async () => {
  await payingWithDiscount();
  const received = () => screen.getByLabelText("استلمت") as HTMLInputElement;
  fireEvent.change(received(), { target: { value: "50" } });
  await give("10%");
  expect(received().value).toBe("50");

  await press("قسّم الدفع");
  const box = (name: string) => screen.getByRole("textbox", { name }) as HTMLInputElement;
  fireEvent.change(box("فودافون كاش"), { target: { value: "20" } });
  fireEvent.change(box("بنك مصر"), { target: { value: "16" } });
  await give("20%");
  expect([box("فودافون كاش").value, box("بنك مصر").value]).toEqual(["", ""]);
  expect(screen.getByText("لسه ناقص")).toBeTruthy();
  expect(srv.post).not.toHaveBeenCalled();
});

it("says in the payment step why it waits, when dishes are cancelled meanwhile", async () => {
  await payingWithDiscount();
  await give("10%");
  srv.put.mockImplementation(async () => { orders = [order({ discount: less({ value: "20", off: "8.00", over: true }), total: "32.00" })]; return orders[0]; });
  await give("20%");
  expect(await screen.findByText(/بقى أكبر من المسموح: 4\.00\. غيّره قبل الدفع\./)).toBeTruthy();
  expect((screen.getByRole("button", { name: /^تم الدفع/ }) as HTMLButtonElement).disabled).toBe(true);
});

it("says it in English too, to the button that closes it", async () => {
  useI18nStore.setState({ locale: "en" });
  try {
    open("/restaurant/tables");
    await press(/^Table 1/);
    await press(/^Pay\s*40$/);
    await press(/^Paid/);
    await screen.findByText(/INV-/);
    await press("OK");
  } finally { useI18nStore.setState({ locale: "ar" }); }
});
