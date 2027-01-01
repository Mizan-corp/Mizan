// @vitest-environment jsdom
import { cleanup, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useI18nStore } from "@/i18n";
import { useAuth, type User } from "@/stores/auth";
import { useConnection } from "@app/lib/connection";
import type { Kitchen, Order, OrderLine, SendBody } from "../ordersApi";
import type { Dish, Menu } from "../setupApi";

const srv = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn(), postForm: vi.fn() }));
const on = vi.hoisted(() => ({ tables: true, wide: true }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: srv }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "b1", branchName: "فرع المعادي", warehouses: [{ id: "b1" }], noBranch: false }) }));
vi.mock("@app/lib/nav", () => ({ useRoleScreens: () => ({ isPending: false }), useFeature: () => on.tables }));
vi.mock("@app/lib/deviceStore", async (real) => ({ ...(await real<typeof import("@app/lib/deviceStore")>()), kvGet: async () => undefined, kvSet: async () => undefined }));
import HallPage from "./HallPage";
import KitchenPage from "./KitchenPage";
import OrderPage from "./OrderPage";
import { useOrderWords } from "../components/orderParts";

const NOW = "2026-12-29T21:00:00+02:00";
const dish = (id: string, name: string, more: Partial<Dish> = {}): Dish => ({ id, name, name_en: null, section_id: "s1", price: "45.00", made_here: true, sizes: [], groups: [], sold_out: false, station_id: null, image_url: null, is_demo: false, ...more });
const line = (more: Partial<OrderLine> = {}): OrderLine => ({ id: "l1", product_id: "tea", name: "شاي", options: [], note: null, qty: "2.000", price: "20.00", due: "40.00", covered: "0", state: "sent", sent_at: "2026-12-29T20:42:00+02:00", cancel_reason: null, cancelled_by: null, ...more });
const order = (more: Partial<Order> = {}): Order => ({ id: "o1", kind: "table", table_id: "t1", table: "1", number: 7, people: 2, call_out: null, waiter: "محمود", opened_at: "2026-12-29T20:42:00+02:00", state: "making", to_carry: false, paid: false, handed_over: false, total: "40.00", tax: "0", lines: [line()], before: "40.00", discount: null, bill_old: null, already_paid: "0", shares: [], ...more });
let menu: Menu;
let orders: Order[];
let kitchen: Kitchen;
let how: string;

afterEach(cleanup);
beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  Object.assign(on, { tables: true, wide: true });
  window.matchMedia = ((q: string) => ({ matches: on.wide, media: q, addEventListener() {}, removeEventListener() {} })) as never;
  useConnection.setState({ reachable: true });
  useAuth.setState({ user: { id: "u1", username: "m", full_name: "محمود", role: "manager", permissions: ["restaurant:serve", "restaurant:kitchen", "restaurant:cancel"] } as unknown as User });
  menu = { sections: [{ id: "s1", name: "أطباق", name_en: null }], groups: [], top: [],
    dishes: [dish("koshary", "كشري", { sizes: [{ id: "s", name: "صغير", price: "45.00" }, { id: "l", name: "كبير", price: "75.00" }] }), dish("tea", "شاي", { price: "20.00" }), dish("okra", "بامية", { sold_out: true })] };
  orders = [];
  how = "screen";
  kitchen = { now: NOW, tickets: [], last: null };
  srv.get.mockImplementation(async (path: string) => {
    if (path === "/restaurant/menu") return menu;
    if (path === "/restaurant/halls") return { halls: [{ id: "h1", name: "الصالة", tables: [{ id: "t1", name: "1", seats: 4 }, { id: "t2", name: "2", seats: 2 }] }] };
    if (path === "/restaurant/stations") return { stations: [{ id: "k", name: "المطبخ", how, main: true, sections: [] }] };
    if (path === "/restaurant/kitchen") return kitchen;
    return { now: NOW, orders };
  });
});

const open = (at: string) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ToastProvider><MemoryRouter initialEntries={[at]}><Routes>
      <Route path="/restaurant/tables" element={<HallPage />} /><Route path="/restaurant/orders/:kind/:id?" element={<OrderPage />} /><Route path="/restaurant/kitchen/:station?" element={<KitchenPage />} />
    </Routes></MemoryRouter></ToastProvider>
  </QueryClientProvider>);
const press = async (name: string | RegExp) => fireEvent.click((await screen.findAllByRole("button", { name }))[0]);
const sent = (n = 0) => srv.post.mock.calls[n][1] as SendBody;

it("writes an order for a free table and sends it once", async () => {
  srv.post.mockImplementation(async (_: string, body: SendBody) => { orders = [order({ people: body.people })]; return orders[0]; });
  open("/restaurant/tables");
  await press(/^ترابيزة 2/);
  fireEvent.click(screen.getByRole("radio", { name: "3" }));
  await press("افتح الطلب");
  await press("ضيف شاي");
  await press("زوّد شاي");
  await press("ضيف كشري");
  const sheet = screen.getByRole("dialog");
  expect((within(sheet).getByRole("button", { name: "اختار الحجم" }) as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(within(sheet).getByRole("radio", { name: /كبير/ }));
  fireEvent.change(within(sheet).getByLabelText("ملاحظة للمطبخ"), { target: { value: "شطة زيادة" } });
  fireEvent.click(within(sheet).getByRole("button", { name: /ضيف/ }));
  await press("ابعت للمطبخ");
  await screen.findByRole("region", { name: "صالة المطعم" });
  expect(sent()).toMatchObject({ branch_id: "b1", table_id: "t2", people: 3, samples: false, lines: [
    { product_id: "tea", qty: "2", options: [], note: null, price: "20.00" }, { product_id: "koshary", qty: "1", options: ["l"], note: "شطة زيادة", price: "75.00" }] });
  expect(Object.keys(localStorage).filter((k) => k.includes("draft"))).toEqual([]);
});

it("keeps what got no answer, and sends the same lines again", async () => {
  srv.post.mockRejectedValue(new ApiError(0, "x"));
  const page = open("/restaurant/orders/table/t2");
  await press("ضيف شاي");
  await press("ابعت للمطبخ");
  expect((await screen.findAllByText("لسه ما وصلش المطبخ. ابعته تاني، أو قوله للمطبخ.")).length).toBeGreaterThan(0);
  expect(screen.queryByRole("button", { name: "زوّد شاي" })).toBeNull();
  page.unmount(); // the phone's page was closed
  srv.post.mockResolvedValue(order());
  open("/restaurant/orders/table/t2");
  await press("ابعت تاني");
  await waitFor(() => expect(srv.post).toHaveBeenCalledTimes(2));
  expect(sent(1)).toEqual(sent(0));
});

it("says which dish can't go, and sends the rest", async () => {
  srv.post.mockImplementationOnce(async (_: string, body: SendBody) => { throw new ApiError(409, "x", { lines: [{ id: body.lines[0].id, why: "sold_out", name: "شاي", price: null }] }); }).mockResolvedValue(order());
  open("/restaurant/orders/table/t2");
  await press("ضيف شاي");
  await press("ضيف كشري");
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("radio", { name: /صغير/ }));
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /ضيف/ }));
  await press("ابعت للمطبخ");
  await press("ابعت الباقي");
  await waitFor(() => expect(srv.post).toHaveBeenCalledTimes(2));
  expect(sent(1).lines.map((x) => x.product_id)).toEqual(["koshary"]);
});

it("asks before it sells the example menu", async () => {
  srv.post.mockImplementationOnce(async (_: string, body: SendBody) => { throw new ApiError(409, "x", { lines: body.lines.map((x) => ({ id: x.id, why: "sample", name: "شاي", price: null })) }); }).mockResolvedValue(order());
  open("/restaurant/orders/new");
  await press("ضيف شاي");
  await press("ابعت للمطبخ");
  await press("أيوه، ابعت");
  await waitFor(() => expect(srv.post).toHaveBeenCalledTimes(2));
  expect([sent(0).samples, sent(1).samples, sent(1).table_id]).toEqual([false, true, null]);
});

it("writes a name to call out on a takeaway, and shows it on the list and the ticket", async () => {
  srv.post.mockRejectedValueOnce(new ApiError(0, "x")).mockImplementation(async (_: string, body: SendBody) => order({ call_out: body.call_out }));
  const page = open("/restaurant/orders/new");
  await press("ضيف شاي");
  fireEvent.change(screen.getAllByLabelText("الاسم أو الموبايل (اختياري)")[0], { target: { value: " أم كريم " } });
  await press("ابعت للمطبخ");
  await press("ابعت تاني");
  await waitFor(() => expect(srv.post).toHaveBeenCalledTimes(2));
  expect([sent(0).call_out, sent(1).call_out]).toEqual(["أم كريم", "أم كريم"]);
  page.unmount();

  const takeaway = { kind: "takeaway" as const, table_id: null, table: null };
  orders = [order({ ...takeaway, call_out: "أم كريم" }), order({ ...takeaway, id: "o2", number: 8 })];
  open("/restaurant/tables");
  fireEvent.click(await screen.findByRole("tab", { name: /تيك أواي/ }));
  const [first, second] = within(screen.getByRole("list")).getAllByRole("button").map((b) => b.textContent);
  expect(first).toContain("أم كريم");
  expect(second).toContain("صنف واحد");
  cleanup();
  kitchen = { now: NOW, last: null, tickets: [{ id: "k1", station_id: "k", kind: "takeaway", table: null, number: 7, call_out: "أم كريم", waiter: null, added: false, sent_at: NOW, lines: [] }] };
  open("/restaurant/kitchen");
  expect((await screen.findByRole("article")).textContent).toContain("أم كريم");
  cleanup();
  open("/restaurant/orders/table/t2");
  await press("ضيف شاي");
  expect(screen.queryByLabelText("الاسم أو الموبايل (اختياري)")).toBeNull(); // a table is called by its name
});

it("has no kitchen step where nobody needs one", async () => {
  how = "none";
  open("/restaurant/orders/new");
  await press("ضيف شاي");
  expect(screen.queryByRole("button", { name: "ابعت للمطبخ" })).toBeNull();
  expect(screen.getAllByRole("button", { name: "سجّل الطلب" }).length).toBeGreaterThan(0);
});

it("says what each table needs, and its next step", async () => {
  orders = [order({ state: "ready", to_carry: true })];
  srv.post.mockImplementation(async () => { orders = [order({ state: "made", handed_over: true })]; return orders[0]; });
  srv.put.mockImplementation(async () => { orders = [order({ state: "bill" })]; return orders[0]; });
  open("/restaurant/tables");
  await press(/ترابيزة 1.*الأكل جاهز/);
  await press("الأكل وصلهم");
  await press("عايزين الحساب");
  expect(await screen.findByText("طلبوا الحساب.")).toBeTruthy();
  expect(srv.put).toHaveBeenCalledWith("/restaurant/orders/o1/bill", { asked: true });
});

it("cancels some of a line with a reason, for who may", async () => {
  orders = [order()];
  srv.post.mockResolvedValue(order());
  open("/restaurant/tables");
  await press(/^ترابيزة 1/);
  await press("إلغاء شاي");
  const box = screen.getByRole("dialog");
  const go = within(box).getByRole("button", { name: "الغيه" }) as HTMLButtonElement;
  expect(go.disabled).toBe(true);
  fireEvent.click(within(box).getByRole("button", { name: "قلّل" }));
  fireEvent.click(within(box).getByRole("button", { name: "اتأخر" }));
  fireEvent.click(go);
  await waitFor(() => expect(srv.post).toHaveBeenCalledWith("/restaurant/orders/o1/lines/l1/cancel", { id: expect.any(String), qty: "1", reason: "اتأخر" }));
  cleanup();
  useAuth.setState({ user: { id: "u1", permissions: ["restaurant:serve"] } as unknown as User });
  orders = [order({ lines: [line(), line({ id: "l2" })] })];
  open("/restaurant/tables");
  await press(/^ترابيزة 1/);
  expect(screen.queryByRole("button", { name: "إلغاء شاي" })).toBeNull();
  expect(screen.getAllByText("الإلغاء بعد ما الأكل يوصل المطبخ من المدير أو الكاشير")).toHaveLength(1); // two dishes, said once
});

it("puts right the phone of a takeaway that was sent", async () => {
  const out = (call_out: string) => order({ kind: "takeaway", table_id: null, table: null, call_out });
  orders = [out("0100")];
  srv.put.mockImplementation(async () => { orders = [out("0101")]; return orders[0]; });
  open("/restaurant/tables");
  fireEvent.click(await screen.findByRole("tab", { name: /تيك أواي/ }));
  await press(/0100/);
  const box = () => screen.getByLabelText("الاسم أو الموبايل (اختياري)") as HTMLInputElement;
  expect(screen.queryByRole("button", { name: "احفظ" })).toBeNull();
  fireEvent.change(box(), { target: { value: "0101 " } });
  await press("احفظ");
  await screen.findByRole("button", { name: /0101/ });
  expect(srv.put).toHaveBeenCalledWith("/restaurant/orders/o1/call-out", { call_out: "0101" });
  await waitFor(() => expect(box().value).toBe("0101"));
  expect(screen.queryByRole("button", { name: "احفظ" })).toBeNull();
});

it("shows the kitchen the oldest first, and calls the last one back", async () => {
  const ticket = { id: "k1", station_id: "k", kind: "table" as const, table: "7", number: 3, call_out: null, waiter: null, added: true, sent_at: "2026-12-29T20:39:00+02:00",
    lines: [{ id: "a", name: "كشري", options: [{ name: "كبير", name_en: "Large" }], note: "شطة", qty: "2.000", cancelled: false }, { id: "b", name: "مكرونة", options: [], note: null, qty: "1.000", cancelled: true }] };
  kitchen = { now: NOW, tickets: [ticket], last: null };
  srv.put.mockImplementation(async () => { kitchen = { now: NOW, tickets: [], last: ticket }; });
  open("/restaurant/kitchen");
  const card = await screen.findByRole("article", { name: "ترابيزة 7" });
  expect(card.textContent).toContain("21 دقيقة");
  expect(card.textContent).toContain("زيادة على الطلب");
  expect(card.textContent).toContain("كبير، شطة");
  expect(within(card).getByText("اتلغى")).toBeTruthy();
  await press("ترابيزة 7 جاهز");
  await press("رجّع ترابيزة 7");
  await waitFor(() => expect(srv.del).toHaveBeenCalledWith("/restaurant/tickets/k1/done"));
  expect(srv.put).toHaveBeenCalledWith("/restaurant/tickets/k1/done");
});

it("reads an order in the reader's language, and in the other where there is only one", async () => {
  kitchen = { now: NOW, last: null, tickets: [{ id: "k1", station_id: "k", kind: "table", table: "7", number: 3, call_out: null, waiter: null, added: false, sent_at: NOW,
    lines: [{ id: "a", name: "كشري", name_en: "Koshary", options: [{ name: "كبير", name_en: "Large" }, { name: "دقة", name_en: null }], note: null, qty: "1.000", cancelled: false }] }] };
  useI18nStore.setState({ locale: "en" });
  try {
    open("/restaurant/kitchen");
    const card = await screen.findByRole("article", { name: "Table 7" });
    expect(card.textContent).toContain("Koshary");
    expect(card.textContent).toContain("Large, دقة");
  } finally { useI18nStore.setState({ locale: "ar" }); }
});

it("leads a kitchen that works from paper to the printing page", async () => {
  how = "paper";
  open("/restaurant/kitchen");
  expect((await screen.findByRole("link", { name: "افتح صفحة الطباعة" })).getAttribute("href")).toMatch(/\/print$/);
});

it("never looks simply quiet when the internet is down", async () => {
  open("/restaurant/kitchen");
  await screen.findByText("مفيش طلبات دلوقتي.");
  useConnection.setState({ reachable: false });
  expect(await screen.findByText(/الطلبات الجديدة مش بتوصل/)).toBeTruthy();
});

it("says how long a table has waited the way people do", () => {
  const { since } = renderHook(() => useOrderWords()).result.current;
  const after = (minutes: number) => since("2026-12-29T10:00:00Z", new Date(Date.UTC(2026, 11, 29, 10, minutes)).toISOString());
  expect([0, 9, 60, 62, 125, 190].map(after)).toEqual(["دلوقتي", "9 دقايق", "ساعة", "ساعة و2 د", "ساعتين و5 د", "3 ساعات و10 د"]);
});
