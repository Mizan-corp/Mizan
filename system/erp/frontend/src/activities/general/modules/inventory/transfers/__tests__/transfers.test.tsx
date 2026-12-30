// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { useModulesStore } from "@app/stores/modules";
import { useI18nStore } from "@/i18n";
import type { Ask, Branch, Line, Row, Stock, Transfer } from "../api";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: { get, post, put: vi.fn() } }));
import { OnTheirWay } from "../OnTheirWay";
import ReceivePage from "../ReceivePage";
import SendPage from "../SendPage";
import TransferPage from "../TransferPage";
import TransfersPage from "../TransfersPage";

const MAIN = { id: "a", name: "الفرع الرئيسي" }, MAADI = { id: "b", name: "المعادي" };
const branches = (more: Partial<Branch>[] = []): Branch[] => [{ ...MAIN, mine: true, others_receive: false, ...more[0] }, { ...MAADI, mine: true, others_receive: true, ...more[1] }];
const row = (more: Partial<Row> = {}): Row => ({
  id: "t1", number: "TRN-1", status: "sent", from_place: MAIN, to_place: MAADI, sent_by: "منى", sent_at: "2026-12-28T10:00:00Z", carrier: "حسن", request_number: null,
  products: 1, missing: 1, value: null, gap: null, may: { receive: true, take_back: false, decide: false }, ...more,
});
const line = (more: Partial<Line> = {}): Line => ({
  id: "l1", product_id: "p1", name: "ماوس", name_en: null, unit: "عدد", batch_number: null, expiry_date: null, sent: "10", arrived: "0", back: "0", lost: "0", extra: "0",
  on_the_way: "10", counted_there_at: null, known_there: true, counted_at_source_at: null, value: null, ...more,
});
const transfer = (more: Partial<Transfer> = {}): Transfer => ({ ...row(), version: 1, ended: false, note: null, lines: [line()], events: [{ kind: "sent", at: "2026-12-28T10:00:00Z", by: "منى", quantities: { l1: "10" }, responsible: null, note: null }], ...more });

let open: Row[], past: Row[], places: Branch[], asks: Ask[], one: Transfer, stock: Stock[];
beforeEach(() => {
  useModulesStore.setState({ activeModules: ["inventory", "operations"] });
  open = []; past = []; places = branches(); asks = []; one = transfer(); stock = [{ product_id: "p1", counted: true, free: "12" }];
  speak("ar");
  grant("operations", "operations:approve");
  get.mockImplementation(async (path: string, params?: Record<string, unknown>) => {
    if (path === "/inventory/transfers/branches") return places;
    if (path === "/inventory/transfers") { const items = params?.state === "open" ? open : past; return { items, total: items.length, page: 1, pages: 1, value: null }; }
    if (path === "/operations/") return { items: asks.filter((a) => a.status === params?.status) };
    if (path === "/stock/warehouses") return places;
    if (path.startsWith("/products/barcode/")) return { id: "p1", name: "ماوس", name_en: null, unit: "عدد", kind: "stocked" };
    if (path === "/products" || path.startsWith("/products?ids=")) return { items: [{ id: "p1", name: "ماوس", name_en: null, unit: "عدد", kind: "stocked" }] };
    if (path === "/inventory/transfers/t1") return one;
    throw new Error(path);
  });
  post.mockImplementation(async (path: string) => (path.endsWith("/stock") ? stock : one));
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });
const speak = (locale: "ar" | "en") => { useI18nStore.setState({ locale }); document.documentElement.lang = locale; };
const grant = (...held: string[]) => useAuth.setState({ user: { id: "me", full_name: "عمار" } as never, can: (p: string) => p.split("|").some((x) => held.includes(x)) });

function show(at: string) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider><MemoryRouter initialEntries={[at]}><Routes>
    <Route path="/inventory/transfers" element={<TransfersPage />} /><Route path="/inventory/transfers/new" element={<SendPage />} />
    <Route path="/inventory/transfers/:id/receive" element={<ReceivePage />} /><Route path="/inventory/transfers/:id" element={<TransferPage />} />
  </Routes></MemoryRouter></ToastProvider></QueryClientProvider>);
}
const sent = (path: string) => post.mock.calls.find(([p]) => p === path)?.[1];

describe("the list", () => {
  it("puts goods to receive before what is on the way, for who works there", async () => {
    places = branches([{ mine: false }]);
    open = [row()];
    show("/inventory/transfers");
    expect(await screen.findByText("جاية لك")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "في الطريق" })).toBeNull();
  });
  it("leaves receiving to the branch when its people are there and he reaches every branch", async () => {
    open = [row()];
    show("/inventory/transfers");
    expect(await screen.findByRole("heading", { name: "في الطريق" })).toBeTruthy();
    expect(screen.queryByText("جاية لك")).toBeNull();
  });
  it("says what is missing and who had it, and asks only who may decide", async () => {
    open = [row({ status: "short", gap: { name: "ماوس", name_en: null, unit: "عدد", qty: "2", extra: false }, may: { receive: false, take_back: false, decide: true } })];
    show("/inventory/transfers");
    expect(await screen.findByText("محتاج قرارك")).toBeTruthy();
    expect(document.body.textContent).toMatch(/ناقص 2.*ماوس.*على .*حسن/);
    expect(screen.getByText("شوف وقرّر")).toBeTruthy();
  });
  it("says why it didn't open, in the words the error came with", async () => {
    get.mockRejectedValue(new ApiError(403, "مالكش صلاحية هنا"));
    show("/inventory/transfers");
    expect(await screen.findByText("التحويلات ما فتحتش")).toBeTruthy();
    expect(screen.getByText("مالكش صلاحية هنا")).toBeTruthy();
  });
  it("offers no new transfer to who only receives", async () => {
    grant("operations:receive");
    show("/inventory/transfers");
    expect(await screen.findByText("لسه مفيش تحويلات")).toBeTruthy();
    expect(screen.queryByText("تحويل جديد")).toBeNull();
    expect(get.mock.calls.some(([p]) => p === "/operations/")).toBe(false);
  });
});

describe("sending", () => {
  const ask: Ask = { id: "r1", doc_number: "REQ-1", status: "approved", created_by: "u9", created_at: "2026-12-28T10:00:00Z", metadata: { from: "الفرع الرئيسي", to: "المعادي", from_id: "a", to_id: "b", items: [{ product_id: "p1", name: "ماوس", qty: 20 }] } };
  it("fills a branch's request, stops at what is there, and answers the request", async () => {
    asks = [ask];
    show("/inventory/transfers/new?request=r1");
    fireEvent.click(await screen.findByRole("button", { name: /خليها 12/ }));
    fireEvent.click(screen.getByRole("button", { name: "ابعتها" }));
    await waitFor(() => expect(sent("/operations/stock-requests/r1/fulfil")).toMatchObject({ arrived: false, carrier: null, items: [{ product_id: "p1", qty: "12" }] }));
    expect(sent("/inventory/transfers")).toBeUndefined();
  });
  it("is one tap for who works in both places with nobody there", async () => {
    places = branches([{}, { others_receive: false }]); asks = [{ ...ask, metadata: { ...ask.metadata, items: [{ product_id: "p1", name: "ماوس", qty: 3 }] } }];
    show("/inventory/transfers/new?request=r1");
    const now = await screen.findByRole("button", { name: "انقلها دلوقتي" });
    await waitFor(() => expect((now as HTMLButtonElement).disabled).toBe(false));
    expect(screen.queryByText("مين هياخدها؟")).toBeNull();
    fireEvent.click(now);
    await waitFor(() => expect(sent("/operations/stock-requests/r1/fulfil")).toMatchObject({ arrived: true }));
  });
  it("asks for a count before goods nobody counted leave", async () => {
    asks = [ask]; stock = [{ product_id: "p1", counted: false, free: "0" }]; grant("operations", "inventory");
    show("/inventory/transfers/new?request=r1");
    expect(await screen.findByRole("button", { name: "اكتب فيه كام" })).toBeTruthy();
    expect((screen.getByRole("button", { name: "ابعتها" }) as HTMLButtonElement).disabled).toBe(true);
  });
  it("sends at most what was approved, when that is less", async () => {
    asks = [{ ...ask, metadata: { ...ask.metadata, approved_items: [{ product_id: "p1", name: "", qty: 7 }] } }];
    show("/inventory/transfers/new?request=r1");
    expect(await screen.findByDisplayValue("7")).toBeTruthy();
  });
  it("asks for a request's products one by one, not as one name", async () => {
    asks = [{ ...ask, metadata: { ...ask.metadata, items: [{ product_id: "p1", name: "ماوس", qty: 3 }, { product_id: "p2", name: "كيبورد", qty: 1 }] } }];
    show("/inventory/transfers/new?request=r1");
    await waitFor(() => expect(get.mock.calls.map(([p]) => p)).toContain("/products?ids=p1&ids=p2"));
  });
  it("never sends a request's goods as an ordinary transfer once the request is gone", async () => {
    asks = [{ ...ask, metadata: { ...ask.metadata, items: [{ product_id: "p1", name: "ماوس", qty: 3 }] } }];
    show("/inventory/transfers/new?request=r1");
    const send = await screen.findByRole("button", { name: "ابعتها" });
    await waitFor(() => expect((send as HTMLButtonElement).disabled).toBe(false));
    post.mockImplementation(async (path: string) => { if (path.endsWith("/stock")) return stock; asks = []; throw new Error("الطلب ده اتلغى"); });
    fireEvent.click(send);
    expect(await screen.findByText("الطلب ده مبقاش مستني تجهيز.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "ابعتها" })).toBeNull();
    expect(sent("/inventory/transfers")).toBeUndefined();
  });
  it("makes one line of two of a product scanned before the first answered", async () => {
    show("/inventory/transfers/new");
    const box = await screen.findByPlaceholderText("امسح الباركود أو اكتب الاسم");
    for (let i = 0; i < 2; i++) { fireEvent.change(box, { target: { value: "6221004536755" } }); fireEvent.keyDown(box, { key: "Enter" }); }
    expect((await screen.findByDisplayValue("2") as HTMLInputElement).getAttribute("aria-label")).toContain("ماوس");
    expect(screen.getAllByLabelText(/^الكمية/).length).toBe(1);
  });
  it("asks what «1,500» of a weight is, and a scan meanwhile never makes it 1", async () => {
    const cheese = { id: "p1", name: "جبنة", name_en: null, unit: "كجم", kind: "stocked" };
    const usual = get.getMockImplementation()!;
    get.mockImplementation(async (path: string, params?: Record<string, unknown>) => (path.startsWith("/products/barcode/") ? cheese : usual(path, params)));
    show("/inventory/transfers/new");
    const box = await screen.findByPlaceholderText("امسح الباركود أو اكتب الاسم");
    const scan = () => { fireEvent.change(box, { target: { value: "6221004536755" } }); fireEvent.keyDown(box, { key: "Enter" }); };
    const typed = () => (screen.getByLabelText(/^الكمية/) as HTMLInputElement).value;
    scan();
    fireEvent.change(await screen.findByLabelText(/^الكمية/), { target: { value: "1,500" } });
    scan();
    expect(await screen.findByText(/ما اتزودش/)).toBeTruthy();
    expect(typed()).toBe("1,500");
    expect((screen.getByRole("button", { name: "ابعتها" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "1.5 كجم" }));
    expect(typed()).toBe("1.5");
    scan();
    await waitFor(() => expect(typed()).toBe("2.5"));
    fireEvent.click(screen.getByRole("button", { name: "ابعتها" }));
    await waitFor(() => expect(sent("/inventory/transfers")).toMatchObject({ items: [{ product_id: "p1", qty: "2.5" }] }));
  });
  it("asks the same of the first count before any of it leaves", async () => {
    stock = [{ product_id: "p1", counted: false, free: "0" }];
    const usual = get.getMockImplementation()!;
    get.mockImplementation(async (path: string, params?: Record<string, unknown>) => (path.startsWith("/products/barcode/") ? { id: "p1", name: "جبنة", name_en: null, unit: "كجم", kind: "stocked" } : usual(path, params)));
    grant("operations", "inventory");
    show("/inventory/transfers/new");
    const box = await screen.findByPlaceholderText("امسح الباركود أو اكتب الاسم");
    fireEvent.change(box, { target: { value: "6221004536755" } }); fireEvent.keyDown(box, { key: "Enter" });
    fireEvent.click(await screen.findByRole("button", { name: "اكتب فيه كام" }));
    const many = screen.getByLabelText(/فيه كام دلوقتي/), save = screen.getByRole("button", { name: "سجّل" }) as HTMLButtonElement;
    fireEvent.change(many, { target: { value: "1,500" } });
    expect(save.disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "1.5 كجم" }));
    fireEvent.click(save);
    await waitFor(() => expect(post.mock.calls.map(([, body]) => body)).toContainEqual(expect.objectContaining({ warehouse_id: "a", items: [{ product_id: "p1", qty: "1.5" }] })));
  });
  it("says why a quantity can't be sent, and sends half a piece only where there is a half", async () => {
    asks = [ask];
    show("/inventory/transfers/new?request=r1");
    const box = await screen.findByLabelText(/^الكمية/), button = () => screen.getByRole("button", { name: "ابعتها" }) as HTMLButtonElement;
    fireEvent.change(box, { target: { value: "0" } });
    expect(screen.getByText("اكتب كمية أكبر من صفر، أو شيل الصنف.")).toBeTruthy();
    expect(button().disabled).toBe(true);
    fireEvent.change(box, { target: { value: "1.5" } });
    expect(document.body.textContent).toMatch(/ماوس.*بيتعد بالواحدة/);
    expect(button().disabled).toBe(true);
    cleanup();
    stock = [{ product_id: "p1", counted: true, free: "7.5" }];
    show("/inventory/transfers/new?request=r1");
    fireEvent.change(await screen.findByLabelText(/^الكمية/), { target: { value: "1.5" } });
    await waitFor(() => expect(button().disabled).toBe(false));
  });
  it("leaves another branch's request to its people", async () => {
    asks = [ask]; places = branches([{ mine: false }]);
    show("/inventory/transfers/new?request=r1");
    expect(await screen.findByText(/الطلب ده بيجهّزه اللي شغال في/)).toBeTruthy();
  });
});

describe("before a count", () => {
  const notice = (branch: string) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><OnTheirWay branch={branch} /></MemoryRouter></QueryClientProvider>);
  it("says what is on its way to the branch being counted, and to no other", async () => {
    open = [row(), row({ id: "t2", status: "short" })];
    notice("b");
    expect(await screen.findByText("فيه بضاعة جاية للفرع ده")).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "استلمها" }).map((a) => a.getAttribute("href"))).toEqual([expect.stringContaining("/inventory/transfers/t1/receive")]);
    cleanup();
    notice("a");
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    expect(screen.queryByText("فيه بضاعة جاية للفرع ده")).toBeNull();
  });
  it("asks nothing of the server for who may not see transfers", async () => {
    grant("inventory:approve_count");
    notice("b");
    expect(get).not.toHaveBeenCalled();
  });
});

describe("receiving", () => {
  it("takes one press when everything came", async () => {
    show("/inventory/transfers/t1/receive");
    fireEvent.click(await screen.findByRole("button", { name: "وصل كله" }));
    await waitFor(() => expect(sent("/inventory/transfers/t1/receive")).toMatchObject({ version: 1, more_coming: false, lines: [{ line_id: "l1", qty: "10", in_count: null }] }));
  });
  it("receives once, and says so once, on a double tap", async () => {
    show("/inventory/transfers/t1/receive");
    const all = await screen.findByRole("button", { name: "وصل كله" });
    fireEvent.click(all); fireEvent.click(all);
    expect(await screen.findAllByText("استلمتها. بقت في رصيد الفرع.")).toHaveLength(1);
    expect(post.mock.calls.filter(([p]) => p === "/inventory/transfers/t1/receive")).toHaveLength(1);
  });
  it("says what to write when the box is empty or has half a piece", async () => {
    show("/inventory/transfers/t1/receive");
    const box = await screen.findByLabelText(/اللي وصل من/);
    fireEvent.change(box, { target: { value: "" } });
    expect(screen.getByText("اكتب وصل كام. لو موصلش حاجة، اكتب صفر.")).toBeTruthy();
    fireEvent.change(box, { target: { value: "1.5" } });
    expect(document.body.textContent).toMatch(/ماوس.*بيتعد بالواحدة/);
    expect(box.getAttribute("aria-invalid")).toBe("true");
    expect(document.body.textContent).not.toContain("ناقص"); // a number that is refused is no shortage
  });
  it("says which goods the branch hasn't counted, instead of saying they are in its stock", async () => {
    one = transfer({ lines: [line(), line({ id: "l2", product_id: "p2", known_there: false })] });
    show("/inventory/transfers/t1/receive");
    fireEvent.click(await screen.findByRole("button", { name: "وصل كله" }));
    expect(await screen.findByText("استلمتها. لسه ما اتجردش في الفرع: صنف واحد. الكمية هتبان بعد الجرد.")).toBeTruthy();
    expect(screen.queryByText("استلمتها. بقت في رصيد الفرع.")).toBeNull();
  });
  it("counts what the branch never counted from the transfer it came with, for whoever may count", async () => {
    post.mockResolvedValue({ items: [{ status: "counted" }] });
    one = transfer({ status: "received", ended: true, lines: [line({ arrived: "10", on_the_way: "0" }), line({ id: "l2", product_id: "p2", name: "رز", arrived: "4", sent: "4", on_the_way: "0", known_there: false })] });
    show("/inventory/transfers/t1");
    expect(await screen.findByText(/وصل واتسجل، ورصيده في .* هيبان بعد أول جرد/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "اكتب فيه كام" })).toBeNull();
    cleanup();
    grant("inventory");
    show("/inventory/transfers/t1");
    await screen.findByText(/هيبان لما تكتب فيه كام/);
    expect(document.body.textContent).not.toContain("بعد أول جرد");
    fireEvent.click(screen.getByRole("button", { name: "اكتب فيه كام" })); // one: only the rice
    fireEvent.change(await screen.findByLabelText(/فيه كام دلوقتي في/), { target: { value: "9" } });
    fireEvent.click(screen.getByRole("button", { name: "سجّل" }));
    await waitFor(() => expect(sent("/inventory/stock/counts")).toMatchObject({ warehouse_id: one.to_place.id, items: [{ product_id: "p2", qty: "9" }] }));
  });
  it("asks whether the rest is coming when less came", async () => {
    show("/inventory/transfers/t1/receive");
    fireEvent.change(await screen.findByLabelText(/اللي وصل من/), { target: { value: "٨" } });
    expect(screen.queryByRole("button", { name: "وصل كله" })).toBeNull();
    expect(screen.getByText("ناقص 2")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "الباقي لسه جاي" }));
    await waitFor(() => expect(sent("/inventory/transfers/t1/receive")).toMatchObject({ more_coming: true, lines: [{ qty: "8" }] }));
  });
  it("asks what «1,500» of a weight is before adding to it or receiving it", async () => {
    one = transfer({ lines: [line({ unit: "كجم", on_the_way: "1.5" })] });
    show("/inventory/transfers/t1/receive");
    const box = await screen.findByLabelText(/اللي وصل من/) as HTMLInputElement, more = screen.getByRole("button", { name: /^أكتر/ }) as HTMLButtonElement;
    fireEvent.change(box, { target: { value: "1,500" } });
    expect(more.disabled).toBe(true);
    expect((screen.getByRole("button", { name: "وصل كله" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "1.5 كجم" }));
    expect(box.value).toBe("1.5");
    fireEvent.click(more);
    expect(box.value).toBe("2.5");
    fireEvent.click(screen.getByRole("button", { name: /^أقل/ }));
    fireEvent.click(screen.getByRole("button", { name: "وصل كله" }));
    await waitFor(() => expect(sent("/inventory/transfers/t1/receive")).toMatchObject({ lines: [{ line_id: "l1", qty: "1.5" }] }));
  });
  it("waits for the answer about a count made after they were sent, and asks it once for two batches", async () => {
    one = transfer({ lines: [line({ counted_there_at: "2026-12-28T12:00:00Z" }), line({ id: "l2", counted_there_at: "2026-12-28T12:00:00Z", batch_number: "B2" })] });
    show("/inventory/transfers/t1/receive");
    const all = await screen.findByRole("button", { name: "وصل كله" });
    expect((all as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "أيوه، اتعدّت" }));
    fireEvent.click(all);
    await waitFor(() => expect(sent("/inventory/transfers/t1/receive")).toMatchObject({ lines: [{ in_count: true }, { in_count: true }] }));
  });
});

describe("a transfer", () => {
  it("records a loss against whoever carried it", async () => {
    one = transfer({ status: "short", ended: true, lines: [line({ arrived: "8", on_the_way: "2", value: "100" })], may: { receive: false, take_back: false, decide: true } });
    show("/inventory/transfers/t1");
    fireEvent.click(await screen.findByRole("button", { name: "قرّر" }));
    fireEvent.click(screen.getByRole("radio", { name: /ضاع أو اتكسر/ }));
    fireEvent.click(screen.getByRole("button", { name: "سجّل القرار" }));
    await waitFor(() => expect(sent("/inventory/transfers/t1/decide")).toMatchObject({ line_id: "l1", decision: "lost", responsible: "carrier", in_count: null }));
  });
  it("says in its story how many came over what was sent, whatever was decided after", async () => {
    const at = "2026-12-28T12:00:00Z", said = { at, by: "هدى", responsible: null, note: null };
    one = transfer({ status: "received", ended: true, lines: [line({ sent: "3", arrived: "3", on_the_way: "0" })], events: [
      { ...said, kind: "sent", quantities: { l1: "2" } }, { ...said, kind: "part", quantities: { l1: "1" } }, { ...said, kind: "received", quantities: { l1: "2" } }, { ...said, kind: "sent_more", quantities: { l1: "1" } }] });
    show("/inventory/transfers/t1");
    await screen.findByText("مين عمل إيه");
    expect(document.body.textContent).toMatch(/استلم، ووصل زيادة 1 ×/);
    expect(document.body.textContent).not.toContain("استلم الكل");
    expect(document.body.textContent).toContain("استلم جزء، والباقي جاي");
  });
  it("shows as arrived what was counted, the extra too, beside the difference, and keeps a code in a name whole", async () => {
    one = transfer({ status: "short", ended: true, lines: [line({ name: "ماوس W-13", sent: "2", arrived: "2", extra: "1", on_the_way: "0" })] });
    show("/inventory/transfers/t1");
    const row = (await screen.findAllByRole("row"))[1], head = screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(head).toEqual(["الصنف", "اتبعت", "وصل", "الفرق"]);
    expect([...row.querySelectorAll("td")].slice(1).map((c) => c.textContent)).toEqual(["2", "3", "زيادة 1"]);
    expect(within(row).getByText("W-13").className).toContain("whitespace-nowrap");
  });
  it("writes an amount with both its decimals", async () => {
    one = transfer({ value: "14.4" });
    show("/inventory/transfers/t1");
    expect(await screen.findByText("14.40 ج.م")).toBeTruthy();
  });
  it("offers nothing to who may only look", async () => {
    grant("operations:receive");
    one = transfer({ may: { receive: false, take_back: false, decide: false } });
    show("/inventory/transfers/t1");
    expect(await screen.findByRole("button", { name: "اطبع الإذن" })).toBeTruthy();
    for (const name of ["استلم", "الغي التحويل", "رجّعها", "قرّر"]) expect(screen.queryByText(name)).toBeNull();
  });
  it("has all its words in English", async () => {
    speak("en");
    one = transfer({ from_place: { id: "a", name: "Main" }, to_place: { id: "b", name: "Maadi" }, carrier: "Hassan", sent_by: "Mona", lines: [line({ name: "Mouse", unit: "piece" })],
      events: [{ kind: "sent", at: "2026-12-28T10:00:00Z", by: "Mona", quantities: {}, responsible: null, note: null }], may: { receive: true, take_back: true, decide: false } });
    show("/inventory/transfers/t1");
    await screen.findByRole("button", { name: "Print the note" });
    expect(document.body.textContent?.match(/[\u0600-\u06ff][^a-z]*/g)).toBeNull();
  });
});
