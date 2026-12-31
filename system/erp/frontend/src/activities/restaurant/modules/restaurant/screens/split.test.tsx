// @vitest-environment jsdom
// A table's bill paid one person at a time: what is asked of each, what is sent, and what goes back.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useAuth, type User } from "@/stores/auth";
import { useConnection } from "@app/lib/connection";
import type { Order, OrderLine, Share } from "../ordersApi";

const srv = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn(), postForm: vi.fn() }));
const print = vi.hoisted(() => ({ printDocument: vi.fn(async () => undefined), printReceipt: vi.fn(async () => undefined), receiptParams: () => ({ lang: "ar" }) }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: srv }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "b1", branchName: "فرع المعادي", warehouses: [{ id: "b1" }], noBranch: false }) }));
vi.mock("@app/lib/nav", () => ({ useRoleScreens: () => ({ isPending: false }), useFeature: () => true }));
vi.mock("@app/lib/deviceStore", async (real) => ({ ...(await real<typeof import("@app/lib/deviceStore")>()), kvGet: async () => undefined, kvSet: async () => undefined }));
vi.mock("@app/lib/documents", () => print);
vi.mock("@activities/general/modules/pos/api", () => ({ useCurrentShift: () => ({ data: { id: "s" }, isPending: false, isError: false }), useDiscountLimit: () => "0", usePosSettings: () => ({ requireActiveShift: true }) }));
import HallPage from "./HallPage";

const AT = "2026-12-29T20:42:00+02:00";
const line = (id: string, name: string, qty: string, price: string, more: Partial<OrderLine> = {}): OrderLine => ({ id, product_id: id, name, options: [], note: null, qty, price, due: String(Number(qty) * Number(price)), covered: "0", state: "handed", sent_at: AT, cancel_reason: null, cancelled_by: null, ...more });
const share = (id: string, number: number, amount: string, more: Partial<Share> = {}): Share => ({ id, number, amount, left: amount, taken_at: "2026-12-29T20:50:00+02:00", taken_by: "u1", taken_by_name: "سارة", payments: [{ method: "cash", amount, left: amount, wallet: null }], lines: [], ...more });
const LINES = [line("kofta", "كفتة مشوية", "1", "520"), line("shish", "شيش طاووق", "1", "165"), line("rice", "أرز بالشعرية", "3", "30"), line("rest", "مشروبات", "1", "270")];
const order = (more: Partial<Order> = {}): Order => ({ id: "o1", kind: "table", table_id: "t1", table: "5", number: 7, people: 4, call_out: null, waiter: "محمود", opened_at: AT, state: "bill", to_carry: false, paid: false, handed_over: true, total: "1045.00", tax: "0", lines: LINES, before: "1045.00", discount: null, bill_old: null, already_paid: "0", shares: [], ...more });
let orders: Order[];

afterEach(cleanup);
beforeEach(() => {
  vi.resetAllMocks();
  localStorage.clear();
  window.matchMedia = ((q: string) => ({ matches: true, media: q, addEventListener() {}, removeEventListener() {} })) as never;
  Element.prototype.scrollIntoView = () => undefined;
  useConnection.setState({ reachable: true });
  useAuth.setState({ user: { id: "u1", username: "m", full_name: "سارة", role: "cashier", permissions: ["restaurant:serve", "restaurant:cancel", "pos"] } as unknown as User });
  orders = [order()];
  srv.get.mockImplementation(async (path: string) => (path === "/restaurant/halls" ? { halls: [{ id: "h1", name: "الصالة", tables: [{ id: "t1", name: "5", seats: 4 }] }] }
    : path === "/restaurant/orders" ? { now: "2026-12-29T21:00:00+02:00", orders } : path === "/wallets" ? [{ id: "w1", name: "فودافون كاش" }] : []));
});

const open = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ToastProvider><MemoryRouter initialEntries={["/restaurant/tables"]}><Routes><Route path="/restaurant/tables" element={<HallPage />} /></Routes></MemoryRouter></ToastProvider>
  </QueryClientProvider>);
const press = async (name: string | RegExp) => { const [el] = await screen.findAllByRole("button", { name }); await act(async () => { fireEvent.click(el); }); };
const tab = async (name: string) => { const el = await screen.findByRole("tab", { name }); await act(async () => { fireEvent.click(el); }); };
const sent = (end: string) => srv.post.mock.calls.filter(([path]) => (path as string).endsWith(end)).map(([, body]) => body);
/** The server takes shares as they come. */
const takes = () => srv.post.mockImplementation(async (path: string, body: { request_id: string; amount: string; payments: { method: string; amount: string }[] }) => {
  const was = orders[0];
  if (path.endsWith("/shares")) {
    orders = [{ ...was, already_paid: String(Number(was.already_paid) + Number(body.amount)), shares: [...was.shares, share(body.request_id, was.shares.length + 1, body.amount)] }];
    return orders[0];
  }
  orders = [];
  return { order: { ...was, paid: true }, sale_id: "s1", invoice_number: "INV-9", total: was.total, already_recorded: false, payments: [...body.payments, { method: "held", amount: was.already_paid }] };
});

it("takes the same from each, and the last one's makes the invoice", async () => {
  takes();
  orders = [order({ people: 2 })];
  open();
  await press(/^ترابيزة 5/);
  await press("قسّم الحساب");
  await screen.findByText("كل واحد 522، والأخير 523");
  await press(/^الأول يدفع/);
  expect(screen.queryByRole("radio", { name: /آجل/ })).toBeNull();
  fireEvent.change(await screen.findByLabelText("استلمت"), { target: { value: "600" } });
  await press(/^تم الدفع/);
  expect((await screen.findByText("ادّي العميل")).parentElement!.textContent).toContain("78.00");
  expect(sent("/shares")[0]).toMatchObject({ total: "1045.00", paid: "0", amount: "522.00", payments: [{ method: "cash", amount: "522.00" }], lines: [] });
  await press("اطبع إيصال باللي دفعه");
  expect(print.printDocument).toHaveBeenCalledWith(expect.stringMatching(/^\/restaurant\/orders\/o1\/shares\/.+\/receipt$/), { lang: "ar" });
  await press("اللي بعده");
  await screen.findByText("الأخير يدفع الباقي كله");
  await press(/^الأخير يدفع/);
  await press(/^تم الدفع/);
  await screen.findByText(/الحساب كله اتدفع/);
  expect(sent("/pay")[0]).toMatchObject({ total: "1045.00", paid: "522.00", payments: [{ method: "cash", amount: "523.00" }] });
  await press("تمام");
  expect(await screen.findByRole("button", { name: /^ترابيزة 5، فاضية/ })).toBeTruthy();
});

it("lets him pick his dishes: a quarter of one, two of three", async () => {
  takes();
  open();
  await press(/^ترابيزة 5/);
  await press("قسّم الحساب");
  await tab("كل واحد وأصنافه");
  expect((screen.getByRole("button", { name: "اختار أصنافه" }) as HTMLButtonElement).disabled).toBe(true);
  await press(/^كفتة مشوية/);
  await press("ربعها");
  await press(/^أرز بالشعرية/);
  await press("زوّد");
  await press(/^الأول يدفع\s*190$/);
  await press(/^تم الدفع/);
  await screen.findByText("الأول دفع 190");
  expect(sent("/shares")[0]).toMatchObject({ amount: "190.00", lines: [{ id: "kofta", qty: "0.25" }, { id: "rice", qty: "2" }] });
});

it("says what is paid, what is left of a dish, and why he pays less than his dishes", async () => {
  orders = [order({ already_paid: "700", shares: [share("a", 1, "700")], lines: [line("kofta", "كفتة مشوية", "1", "520", { covered: "0.25" }), line("shish", "شيش طاووق", "1", "165", { covered: "1" }), line("rice", "أرز بالشعرية", "12", "30", { sent_at: "2026-12-29T20:55:00+02:00" })] })];
  open();
  await press(/^ترابيزة 5، باقي 345، اتدفع 700/);
  await screen.findByText("اتضافت بعد ما الأول دفع");
  await press(/^كمّل الدفع/);
  await tab("كل واحد وأصنافه");
  await screen.findByText("اتدفعت");
  expect(screen.queryByRole("button", { name: /^شيش طاووق/ })).toBeNull();
  await press(/^كفتة مشوية.*فاضل 3 أرباعها/);
  await screen.findByText("أصنافه 390، بس فاضل على الترابيزة 345: فيه حد دفع بالمبلغ قبله.");
  await screen.findByRole("button", { name: /^الأخير يدفع\s*345$/ });
});

it("knows a share whose answer was lost, and goes back to the split when the table changed", async () => {
  open();
  await press(/^ترابيزة 5/);
  await press("قسّم الحساب");
  srv.post.mockRejectedValueOnce(new ApiError(409, "الباقي على الطلب بقى 900.00 ج.م. راجعه وادفع تاني.", {} as never));
  await press(/^الأول يدفع/);
  await press(/^تم الدفع/);
  await screen.findByText("على كام واحد؟", { selector: "h3" });
  srv.post.mockImplementationOnce(async (_: string, body: { request_id: string }) => {
    orders = [order({ already_paid: "261", shares: [share(body.request_id, 1, "261")] })];
    throw new ApiError(0, "مفيش نت", {} as never);
  });
  await press(/^الأول يدفع/);
  await press(/^تم الدفع/);
  await screen.findByText("الأول دفع 261");
  await screen.findByText("باقي على الترابيزة 784");
});

it("gives one person's money back with a reason, by whoever took it", async () => {
  orders = [order({ already_paid: "361", shares: [share("a", 1, "261"), share("b", 2, "100", { taken_by: "other" })] })];
  srv.post.mockImplementation(async () => { orders = [order({ already_paid: "100", shares: [share("b", 2, "100", { taken_by: "other" })] })]; return orders[0]; });
  open();
  await press(/^ترابيزة 5/);
  expect(screen.getAllByRole("button", { name: /^رجّع فلوس/ })).toHaveLength(1);
  await press("رجّع فلوس الأول");
  const box = await screen.findByRole("dialog");
  fireEvent.click(within(box).getByRole("button", { name: "غلط في المبلغ" }));
  await act(async () => { fireEvent.click(within(box).getByRole("button", { name: "رجّع 261" })); });
  expect(srv.post.mock.calls[0]).toMatchObject(["/restaurant/orders/o1/shares/a/back", { reason: "غلط في المبلغ" }]);
  await waitFor(() => expect(screen.queryByText("الأول دفع 261")).toBeNull());
});

it("owes the table when dishes were cancelled, and picks nobody by itself", async () => {
  const shares = [share("a", 1, "261"), share("b", 2, "40"), share("c", 3, "261", { payments: [{ method: "wallet", amount: "261", left: "261", wallet: "فودافون كاش" }] })];
  orders = [order({ total: "479.00", already_paid: "562", shares })];
  srv.post.mockImplementation(async (path: string) => { if (path.endsWith("/over")) return (orders = [order({ total: "479.00", already_paid: "479", shares })])[0]; orders = []; return {}; });
  open();
  await press(/^ترابيزة 5، ليهم 83، دفعوا أكتر/);
  const button = () => screen.getByRole("button", { name: /^رجّع واقفل الحساب/ }) as HTMLButtonElement;
  expect(button().disabled).toBe(true);
  const [first, second, third] = screen.getAllByRole("radio") as HTMLInputElement[];
  expect([first.checked, second.disabled, third.checked]).toEqual([false, true, false]);
  fireEvent.click(third);
  await screen.findByText("ترجع له فودافون كاش");
  await act(async () => { fireEvent.click(button()); });
  await waitFor(() => expect(sent("/pay")).toHaveLength(1));
  await screen.findByText("رجّعت لهم 83، والحساب اتقفل");
  expect(sent("/over")[0]).toMatchObject({ amount: "83.00", share_id: "c" });
  expect(sent("/pay")[0]).toMatchObject({ total: "479.00", paid: "479", payments: [] });
});

it("says what was given back when closing the bill then fails, and leaves the closing to be pressed again", async () => {
  const shares = [share("a", 1, "261"), share("b", 2, "301")];
  orders = [order({ total: "479.00", already_paid: "562", shares })];
  srv.post.mockImplementation(async (path: string) => { if (path.endsWith("/over")) return (orders = [order({ total: "479.00", already_paid: "479", shares })])[0]; throw new ApiError(0, "مفيش نت", {} as never); });
  open();
  await press(/^ترابيزة 5، ليهم 83/);
  fireEvent.click(screen.getAllByRole("radio")[0]);
  await press(/^رجّع واقفل الحساب/);
  await screen.findByText("رجّعت لهم 83");
  await screen.findByText("مفيش نت");
  await press("اقفل الحساب");
  await waitFor(() => expect(sent("/pay")).toHaveLength(2));
  expect(sent("/pay")[1].request_id).toBe(sent("/pay")[0].request_id);
  expect(sent("/over")).toHaveLength(1);
});
