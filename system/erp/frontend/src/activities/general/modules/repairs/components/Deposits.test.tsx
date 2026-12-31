// @vitest-environment jsdom
// Money taken for a ticket before its invoice: the card, taking it, putting it right, giving it back, the invoice that takes it
// off, a price below it, and what is asked before a ticket is cancelled over it.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const allowed = vi.hoisted(() => ({ now: new Set<string>() }));
const erp = vi.hoisted(() => ({ get: vi.fn() }));
const shift = vi.hoisted(() => ({ here: vi.fn() }));
const print = vi.hoisted(() => vi.fn());
vi.mock("@/stores/auth", () => ({
  useAuth: (sel: (s: unknown) => unknown) => sel({ user: { id: "me" }, can: (p: string) => p.split("|").some((one) => allowed.now.has(one)) }),
}));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get: erp.get } }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "b1", warehouses: [{ id: "b1", name: "الفرع الرئيسي" }] }) }));
vi.mock("@app/lib/saleSync", () => ({ shiftHere: shift.here }));
vi.mock("@app/lib/tenant", () => ({ useTenantNav: () => ({ tenantTo: (p: string) => p }) }));
vi.mock("@app/lib/documents", () => ({ printDocument: print }));

import type { Stage } from "@app/framework/stages";
import { type HeldPayment, RepairsError, type RepairsClient, type Ticket, type TicketBill, type TicketPrice } from "../api";
import BillCard from "./BillCard";
import CancelDialog from "./CancelDialog";

const NO_SHIFT = "مفيش وردية مفتوحة ليك في الفرع ده.";
const STAGES = [["received", "open"], ["diagnosis", "active"], ["ready", "active"], ["delivered", "done"], ["unrepaired", "done"]]
  .map(([id, kind]) => ({ id, name: id, name_en: null, kind, hidden: false })) as Stage[];
const PRICE = { id: "p1", amount: "650.00", currency: "EGP", state: "approved", purpose: "repair" } as TicketPrice;
const INSPECTION = { ...PRICE, id: "p0", amount: "100.00", purpose: "inspection" } as TicketPrice;
const TICKET = {
  id: "t1", tracking_code: "MNT-1", customer_name: "منى سالم", customer_phone: "01012345678", device_label: "iPhone 13", stage: "ready", step_key: "ready", cancelled: false,
  moves: [{ id: "delivered", how: "forward" }, { id: "unrepaired", how: "forward" }], price: PRICE,
} as unknown as Ticket;
const PAYMENT: HeldPayment = { id: "h1", amount: "200.00", left: "200.00", method: "cash", paid_on: null, place: null, safe_id: null, at: "2026-12-29T10:00:00Z", by: "منى", by_id: "me" };
const HELD = { total: "200.00", left: "450.00", over: null, payments: [PAYMENT] };
const NONE = { total: "0.00", left: "650.00", over: null, payments: [] };
const BILL: TicketBill = {
  parts: [], parts_total: "0.00", labour: "650.00", inspection: null, over_by: null, branch_id: null, adds: true, bills: true, can_change: true, can_bill: true,
  invoice: null, held: NONE, takes_deposit: true, agreed_inspection: null,
};
const DESK = ["repairs:manage", "repairs:bill", "shifts:own"];
const calls = { takeDeposit: vi.fn(), correctDeposit: vi.fn(), giveBack: vi.fn(), invoice: vi.fn(), setPrice: vi.fn(), bill: vi.fn(), cancel: vi.fn() };
const api = calls as unknown as RepairsClient;
const onBill = vi.fn(), onSaved = vi.fn(), onClose = vi.fn(), onInspection = vi.fn();

const inApp = (ui: React.ReactNode, at = "/") => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[at]}>{ui}</MemoryRouter></QueryClientProvider>
);
function open(bill: Partial<TicketBill> = {}, { can = DESK, ticket = {} as Partial<Ticket>, prices = [] as TicketPrice[], at = "/" } = {}) {
  allowed.now = new Set(can);
  render(inApp(<BillCard ticket={{ ...TICKET, ...ticket }} prices={prices} bill={{ ...BILL, ...bill }} stages={STAGES} next={null} api={api} onBill={onBill} onBilled={vi.fn()} onPriced={vi.fn()} />, at));
}
const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>("button", { name });
const none = (name: string | RegExp) => expect(screen.queryByRole("button", { name })).toBeNull();
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const dialog = async () => within(await screen.findByRole("dialog"));

beforeEach(() => shift.here.mockResolvedValue({ id: "sh1" }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

describe("money taken before the invoice", () => {
  it("takes it once however often it is pressed, into the branch he works in, and offers its receipt", async () => {
    calls.takeDeposit.mockRejectedValueOnce(new Error("")).mockResolvedValueOnce({ payment_id: "h1", bill: { ...BILL, held: HELD } });
    open();
    fireEvent.click(button("استلم مقدم"));
    const d = await dialog();
    expect(d.getByText("الباقي من السعر 650 ج.م")).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "استلم مقدم" }));
    expect(d.getByRole("alert").textContent).toBe("اكتب المبلغ الأول.");
    expect(d.getByRole("alert").parentElement!.contains(screen.getByLabelText("المبلغ"))).toBe(true); // beside its field
    expect(calls.takeDeposit).not.toHaveBeenCalled();
    type("المبلغ", "٢٠٠");
    fireEvent.click(d.getByRole("button", { name: "استلم 200 ج.م" }));
    expect((await d.findByRole("alert")).textContent).toBe("مقدرناش نسجّل الفلوس. جرّب تاني.");
    fireEvent.click(d.getByRole("button", { name: "استلم 200 ج.م" }));
    await waitFor(() => expect(onBill).toHaveBeenCalled());
    const [first, second] = calls.takeDeposit.mock.calls.map(([, draft]) => draft);
    expect(first).toEqual({ request_id: expect.any(String), amount: "200", method: "cash", wallet_id: null, safe_id: null, warehouse_id: "b1" });
    expect(second).toEqual(first);
    expect((await screen.findByRole("status")).textContent).toBe("استلمت 200 ج.م.");
    fireEvent.click(button("اطبع الإيصال"));
    expect(print).toHaveBeenCalledWith("/sales/held/h1/receipt", { lang: "ar" });
  });

  it("asks which bank account a card or a transfer goes into, and only those: the one there is, or theirs to choose", async () => {
    const SAFE = { id: "s1", name: "الخزنة الرئيسية", safe_type: "main" }, BANK = { id: "k1", name: "بنك مصر", safe_type: "bank", theirs: false /* the company's: it takes a branch's money */ }, OTHER = { ...BANK, id: "k2", name: "CIB" };
    const with_ = async (safes: object[], method: string) => {
      cleanup();
      calls.takeDeposit.mockReset().mockResolvedValue({ payment_id: "h1", bill: { ...BILL, held: HELD } });
      erp.get.mockImplementation(async (path: string) => (path === "/safes" ? safes : path === "/wallets" ? [{ id: "w1", name: "فودافون كاش" }] : []));
      open();
      fireEvent.click(button("استلم مقدم"));
      const d = await dialog();
      type("المبلغ", "200");
      fireEvent.click(d.getByRole("button", { name: method }));
      return { d, take: () => fireEvent.click(d.getByRole("button", { name: "استلم 200 ج.م" })) };
    };
    const sent = (method: string, safe_id: string | null) => waitFor(() => expect(calls.takeDeposit).toHaveBeenCalledWith("t1", expect.objectContaining({ method, safe_id, wallet_id: null })));

    let { d, take } = await with_([SAFE, BANK, OTHER], "كارت");
    await d.findByRole("option", { name: "بنك مصر" });
    expect(d.getAllByRole("option").map((o) => o.textContent)).toEqual(["اختار الحساب", "بنك مصر", "CIB"]);
    take();
    expect(d.getByRole("alert").textContent).toBe("اختار الحساب اللي الكارت بينزل عليه.");
    expect(calls.takeDeposit).not.toHaveBeenCalled();
    fireEvent.change(d.getByLabelText("الحساب البنكي"), { target: { value: "safe:k2" } });
    take();
    await sent("card", "k2");

    ({ d, take } = await with_([SAFE, BANK], "كارت"));
    await waitFor(() => expect(d.getByLabelText<HTMLSelectElement>("الحساب البنكي").value).toBe("safe:k1"));
    take();
    await sent("card", "k1");

    // No bank account written down: a card says so, and a transfer is taken as it always was.
    ({ d, take } = await with_([SAFE], "كارت"));
    await d.findByText("مفيش حساب بنكي لسه. ضيفه من «الخزائن».");
    take();
    expect(d.getByRole("alert").textContent).toBe("الكارت محتاج حساب بنكي ينزل عليه.");
    ({ d, take } = await with_([SAFE], "تحويل بنكي"));
    await waitFor(() => expect(d.queryByLabelText("الحساب البنكي")).toBeNull());
    take();
    await sent("bank", null);
  });

  it("an inspection's money is written already, and its invoice waits until it is known whether a repair follows", async () => {
    const at = { stage: "diagnosis", step_key: "diagnosis", price: INSPECTION };
    open({ held: { ...NONE, left: "100.00" } }, { ticket: at, prices: [INSPECTION] });
    none("اعمل الفاتورة");
    expect(screen.getByText(/فاتورة الكشف بتتعمل مع تسليم الجهاز/)).toBeTruthy();
    fireEvent.click(button("استلم الكشف"));
    expect((await dialog()).getByRole("button", { name: "استلم 100 ج.م" })).toBeTruthy();
    cleanup();
    // Paid in full: still no invoice to make by mistake.
    open({ held: { total: "100.00", left: "0.00", over: null, payments: [PAYMENT] }, takes_deposit: false }, { ticket: at, prices: [INSPECTION] });
    none(/استلم|اعمل الفاتورة/);
    cleanup();
    // The repair was refused: now it is due.
    open({}, { ticket: at, prices: [{ ...PRICE, state: "declined" }, INSPECTION] });
    expect(button("اعمل الفاتورة")).toBeTruthy();
    cleanup();
    // It went out without one: it can still be made.
    open({ takes_deposit: false }, { ticket: { ...at, stage: "delivered", step_key: "delivered", moves: [] }, prices: [INSPECTION] });
    expect(button("اعمل الفاتورة")).toBeTruthy();
  });

  it("says before he presses that he has no open shift, and where to open one", async () => {
    shift.here.mockResolvedValue(null);
    open();
    fireEvent.click(button("استلم مقدم"));
    expect(await (await dialog()).findByText(NO_SHIFT)).toBeTruthy();
    expect(screen.getByRole("link", { name: "افتح وردية" }).getAttribute("href")).toBe("/shifts");
    expect(shift.here).toHaveBeenCalledWith("b1");
  });

  it("shows what is held, who took it and what is left, and only its taker may correct it", async () => {
    calls.correctDeposit.mockResolvedValue({ payment_id: "h2", bill: { ...BILL, held: HELD } });
    open({ held: HELD });
    const card = within(screen.getByRole("region", { name: "مدفوع قبل الفاتورة" }));
    expect(card.getByRole("listitem").textContent).toMatch(/200 ج\.م.*كاش.*منى/);
    expect(card.getByText("الباقي على العميل").nextSibling!.textContent).toBe("450 ج.م");
    fireEvent.click(button("إجراءات 200 ج.م"));
    fireEvent.click(await screen.findByRole("menuitem", { name: "صحّح المبلغ أو طريقة الدفع" }));
    const d = await dialog();
    type("المبلغ", "250");
    fireEvent.click(d.getByRole("button", { name: "احفظ التصحيح" }));
    expect(d.getByRole("alert").textContent).toBe("اكتب سبب التصحيح.");
    type("السبب", " كتبت 200 بدل 250 ");
    fireEvent.click(d.getByRole("button", { name: "احفظ التصحيح" }));
    await waitFor(() => expect(calls.correctDeposit).toHaveBeenCalledWith("t1", "h1",
      { request_id: expect.any(String), amount: "250", method: "cash", wallet_id: null, safe_id: null, reason: "كتبت 200 بدل 250" }));
    cleanup();
    // Somebody else's, or partly used: its receipt only.
    for (const payment of [{ ...PAYMENT, by_id: "other" }, { ...PAYMENT, left: "50.00" }]) {
      open({ held: { ...HELD, payments: [payment] } });
      fireEvent.click(button(/^إجراءات/));
      expect((await screen.findAllByRole("menuitem")).map((m) => m.textContent)).toEqual(["اطبع الإيصال"]);
      cleanup();
    }
  });

  it("gives it back with a reason, never more than is held, and says how it goes back", async () => {
    calls.giveBack.mockRejectedValueOnce(new Error("رد الفلوس دي محتاج حد معاه صلاحية المرتجعات")).mockResolvedValueOnce(BILL);
    open({ held: { ...HELD, payments: [PAYMENT, { ...PAYMENT, id: "h2", method: "bank" }] } });
    fireEvent.click(button("رجّع فلوس للعميل"));
    const d = await dialog();
    expect(d.getByText("مدفوع قبل الفاتورة 200 ج.م. بترجع بنفس الطريقة اللي اتدفعت بيها (كاش، تحويل بنكي).")).toBeTruthy();
    type("المبلغ", "201");
    expect(d.getByRole("alert").textContent).toBe("المدفوع 200 ج.م بس.");
    expect(d.getByRole<HTMLButtonElement>("button", { name: "رجّع فلوس للعميل" }).disabled).toBe(true);
    type("المبلغ", "200");
    fireEvent.click(d.getByRole("button", { name: "رجّع 200 ج.م" }));
    expect(d.getByRole("alert").textContent).toBe("اكتب السبب عشان ترجّعها.");
    type("السبب", "العميل غيّر رأيه");
    fireEvent.click(d.getByRole("button", { name: "رجّع 200 ج.م" }));
    expect((await d.findByRole("alert")).textContent).toContain("صلاحية المرتجعات");
    fireEvent.click(d.getByRole("button", { name: "رجّع 200 ج.م" }));
    await waitFor(() => expect(onBill).toHaveBeenCalledWith(BILL));
    const [first, second] = calls.giveBack.mock.calls.map(([, back]) => back);
    expect(first).toEqual({ request_id: expect.any(String), amount: "200", warehouse_id: "b1", reason: "العميل غيّر رأيه" });
    expect(second).toEqual(first);
  });

  it("a technician sees what was paid and takes nothing; turned off, what is held is still finished", () => {
    open({ held: HELD }, { can: ["repairs:view", "repairs:manage"] });
    expect(screen.getByRole("region", { name: "مدفوع قبل الفاتورة" })).toBeTruthy();
    none(/استلم|رجّع/);
    cleanup();
    open({ held: HELD, adds: false, takes_deposit: false });
    none("استلم مقدم");
    for (const name of ["رجّع فلوس للعميل", "اعمل الفاتورة"]) expect(button(name)).toBeTruthy();
    cleanup();
    // Giving back is rare before the invoice, so it is a quiet link and the invoice leads; on a cancelled ticket it is what is left to do.
    open({ held: HELD });
    expect(screen.getAllByRole("button").map((b) => b.textContent).slice(-3)).toEqual(["اعمل الفاتورة", "ضيف قطعة", "استلم مقدم"]);
    expect(button("رجّع فلوس للعميل").className).toContain("underline");
    cleanup();
    open({ held: HELD, adds: false, takes_deposit: false, can_bill: false, bills: false }, { ticket: { cancelled: true } });
    expect(button("رجّع فلوس للعميل").className).not.toContain("underline-offset");
    expect(screen.queryByText("الباقي على العميل")).toBeNull();
    expect(screen.getByText("التذكرة اتلغت والفلوس دي لسه للعميل.")).toBeTruthy();
    cleanup();
    // From a server before money could be taken first.
    open({ held: undefined, takes_deposit: undefined, agreed_inspection: undefined });
    none(/استلم|رجّع/);
  });
});

describe("the invoice of a ticket with money held", () => {
  const invoice = async (bill: Partial<TicketBill>, options = {}) => {
    calls.invoice.mockResolvedValue({ already_recorded: false, payments: [] });
    open(bill, options);
    fireEvent.click(button("اعمل الفاتورة"));
    return dialog();
  };
  const go = (d: Awaited<ReturnType<typeof dialog>>) => fireEvent.click(d.getByRole("button", { name: "اعمل الفاتورة" }));

  it("takes only what is left", async () => {
    const d = await invoice({ held: HELD });
    expect(d.getByText("مدفوع قبل الفاتورة").nextSibling!.textContent).toBe("200 ج.م");
    expect(d.getByText("الباقي على العميل").nextSibling!.textContent).toBe("450 ج.م");
    go(d);
    await waitFor(() => expect(calls.invoice).toHaveBeenCalledWith("t1", expect.objectContaining({ price_id: "p1", payments: [{ method: "cash", wallet_id: null, safe_id: null }] })));
    expect(calls.invoice.mock.calls[0][1]).not.toHaveProperty("rest");
  });

  it("paid in full: asks for no way of paying and no shift", async () => {
    shift.here.mockResolvedValue(null);
    const d = await invoice({ held: { ...HELD, total: "650.00", left: "0.00" }, takes_deposit: false });
    expect(d.getByText("مدفوعة بالكامل. مفيش فلوس تتدفع دلوقتي.")).toBeTruthy();
    expect(d.queryByRole("button", { name: "كاش" })).toBeNull();
    expect(d.queryByText(NO_SHIFT)).toBeNull();
    go(d);
    await waitFor(() => expect(calls.invoice).toHaveBeenCalledWith("t1", expect.objectContaining({ payments: [], customer_id: null })));
  });

  it("more was paid than the price: asks where the rest goes, and gives it back only for who may", async () => {
    const over = { held: { ...HELD, total: "700.00", left: "0.00", over: "50.00" }, takes_deposit: false };
    const d = await invoice(over);
    expect(d.getByText("الباقي للعميل").nextSibling!.textContent).toBe("50 ج.م");
    expect(d.queryByRole("button", { name: "رجّعهم دلوقتي" })).toBeNull();
    go(d);
    expect(d.getByRole("alert").textContent).toBe("اختار الباقي للعميل يروح فين.");
    erp.get.mockResolvedValue([{ id: "c1", name: "منى سالم", phone: null }]);
    fireEvent.click(d.getByRole("button", { name: "على حساب العميل" }));
    go(d);
    expect(d.getByRole("alert").textContent).toBe("اختار صاحب الحساب الأول.");
    fireEvent.click(await d.findByRole("radio"));
    go(d);
    await waitFor(() => expect(calls.invoice).toHaveBeenCalledWith("t1", expect.objectContaining({ payments: [], customer_id: "c1", rest: "account" })));
    cleanup();
    calls.invoice.mockClear();
    const kept = await invoice(over);
    fireEvent.click(kept.getByRole("button", { name: "سيبهم محفوظين له" }));
    go(kept);
    await waitFor(() => expect(calls.invoice).toHaveBeenCalled());
    expect(calls.invoice.mock.calls[0][1]).not.toHaveProperty("rest");
    cleanup();
    calls.invoice.mockClear();
    const boss = await invoice(over, { can: [...DESK, "sales:return"] });
    fireEvent.click(boss.getByRole("button", { name: "رجّعهم دلوقتي" }));
    go(boss);
    await waitFor(() => expect(calls.invoice).toHaveBeenCalledWith("t1", expect.objectContaining({ rest: "back" })));
  });

  it("from the cancel window, bills the inspection alone and hands the device over", async () => {
    calls.invoice.mockResolvedValue({ already_recorded: false, payments: [] });
    open({ can_bill: false, held: { ...HELD, total: "100.00", left: null }, agreed_inspection: { id: "p0", amount: "100.00" } },
      { at: "/?invoice=inspection", ticket: { price: { ...PRICE, state: "asked" } }, prices: [{ ...PRICE, state: "asked" }, INSPECTION] });
    const d = await dialog();
    expect(d.getByText("فاتورة الكشف")).toBeTruthy();
    expect(d.getByRole<HTMLInputElement>("checkbox").checked).toBe(true);
    go(d);
    await waitFor(() => expect(calls.invoice).toHaveBeenCalledWith("t1", expect.objectContaining({ price_id: "p0", inspection_only: true, payments: [], stage: "unrepaired" })));
  });

  it("once made, says how much of it was paid before", () => {
    open({ can_bill: false, takes_deposit: false, held: { ...NONE, left: null },
      invoice: { id: "i1", number: "INV-7", total: "650.00", paid: "650.00", paid_before: "200.00", returned: "0.00", over_credit_limit: null, at: "2026-12-29T12:00:00Z" } });
    expect(screen.getByText(/منها 200 ج\.م مدفوعة قبل الفاتورة/)).toBeTruthy();
    expect(screen.queryByRole("region", { name: "مدفوع قبل الفاتورة" })).toBeNull();
  });
});

describe("a price below what was paid", () => {
  it("is said while it is typed", async () => {
    open({ held: HELD, over_by: "10.00", can_bill: false }, { can: [...DESK, "repairs:price"] });
    fireEvent.click(button("غيّر السعر"));
    const d = await dialog();
    type("المبلغ", "200");
    expect(d.queryByRole("status")).toBeNull();
    type("المبلغ", "150");
    expect(d.getByRole("status").textContent).toContain("العميل دافع 200 ج.م قبل الفاتورة");
    expect(d.getByRole("status").textContent).toContain("هيبقى له 50 ج.م");
  });
});

describe("cancelling a ticket with money held", () => {
  const cancel = (bill: Partial<TicketBill> | null, can = DESK) => {
    allowed.now = new Set(can);
    if (bill) calls.bill.mockResolvedValue({ ...BILL, ...bill });
    else calls.bill.mockRejectedValue(new RepairsError(404, "مقفول"));
    calls.cancel.mockResolvedValue({ ok: true, item: { ...TICKET, cancelled: true } });
    render(inApp(<CancelDialog ticket={TICKET} stages={STAGES} api={api} onSaved={onSaved} onClose={onClose} onInspection={onInspection} />));
  };
  const choices = async () => (await screen.findAllByRole<HTMLInputElement>("radio"));

  it("asks nothing when none is held", async () => {
    cancel(null);
    await waitFor(() => expect(calls.bill).toHaveBeenCalled());
    fireEvent.click(button("أيوه، الغِ التذكرة"));
    await waitFor(() => expect(calls.cancel).toHaveBeenCalledWith("t1", {}));
    expect(screen.queryByRole("radio")).toBeNull();
  });

  it("asks what becomes of it, with nothing picked, the inspection's invoice first", async () => {
    cancel({ held: HELD, agreed_inspection: { id: "p0", amount: "100.00" } });
    const all = await choices();
    expect(all.map((c) => [c.value, c.checked])).toEqual([["invoice", false], ["back", false], ["later", false]]);
    expect(button("أيوه، الغِ التذكرة").disabled).toBe(true);
    // What he still has to do is said with the question, not under the optional reason.
    const question = within(screen.getByRole("group", { name: /العميل دافع 200 ج\.م قبل الفاتورة/ }));
    expect(question.getByText("اختار عشان تقدر تكمّل.")).toBeTruthy();
    // 200 were paid and the inspection is 100: where the rest goes is asked in the invoice's own window.
    fireEvent.click(all[0]);
    expect(screen.queryByText(/هتفضل في القايمة كـ«ملغي»/)).toBeNull();
    fireEvent.click(button("كمّل للفاتورة"));
    expect(onInspection).toHaveBeenCalledWith(TICKET);
    expect(calls.invoice).not.toHaveBeenCalled();
    expect(calls.cancel).not.toHaveBeenCalled();
    fireEvent.click(all[1]);
    type("سبب الإلغاء (اختياري)", " العميل سافر ");
    fireEvent.click(button("رجّعها والغِ التذكرة"));
    await waitFor(() => expect(calls.cancel).toHaveBeenCalledWith("t1", { internal_note: "العميل سافر", held: "back", request_id: expect.any(String), warehouse_id: "b1" }));
  });

  it.each([0, 80])("starts at the question, not at the optional reason, when the money is read after %i ms", async (ms) => {
    cancel({ held: HELD });
    if (ms) {
      cleanup();
      calls.bill.mockImplementation(() => new Promise((done) => setTimeout(() => done({ ...BILL, held: HELD }), ms)));
      render(inApp(<CancelDialog ticket={TICKET} stages={STAGES} api={api} onSaved={onSaved} onClose={onClose} />));
    }
    await choices();
    await act(() => new Promise((done) => setTimeout(done, 60))); // the window's own first focus comes a frame late
    expect(document.activeElement).toBe(screen.getByRole("group"));
  });

  it("bills the inspection and hands the device over in one press, when what was paid is its price", async () => {
    const done = { ok: true, item: { ...TICKET, stage: "unrepaired" }, bill: BILL };
    calls.invoice.mockRejectedValueOnce(new Error("")).mockResolvedValueOnce(done);
    cancel({ held: { ...HELD, total: "100.00", payments: [{ ...PAYMENT, amount: "100.00", left: "100.00" }] }, agreed_inspection: { id: "p0", amount: "100.00" } });
    fireEvent.click((await choices())[0]);
    fireEvent.click(button("اعمل الفاتورة وسلّم الجهاز"));
    expect((await screen.findByRole("alert")).textContent).toBe("مقدرناش نعمل الفاتورة. جرّب تاني.");
    expect(onInspection).not.toHaveBeenCalled();
    fireEvent.click(button("اعمل الفاتورة وسلّم الجهاز"));
    await waitFor(() => expect(onInspection).toHaveBeenCalledWith(TICKET, done));
    const [first, second] = calls.invoice.mock.calls.map(([, draft]) => draft);
    expect(first).toEqual({ request_id: expect.any(String), price_id: "p0", inspection_only: true, free_reason: null, warehouse_id: "b1", customer_id: null, payments: [], stage: "unrepaired" });
    expect(second).toEqual(first);
    expect(calls.cancel).not.toHaveBeenCalled();
  });

  it("leaves it for him to collect", async () => {
    cancel({ held: HELD });
    const all = await choices();
    expect(all.map((c) => c.value)).toEqual(["back", "later"]);
    fireEvent.click(all[1]);
    fireEvent.click(button("أيوه، الغِ التذكرة"));
    await waitFor(() => expect(calls.cancel).toHaveBeenCalledWith("t1", { held: "later" }));
  });

  it("someone who takes no money can't give it back, and is told when some was taken meanwhile", async () => {
    cancel({ held: HELD, agreed_inspection: { id: "p0", amount: "100.00" } }, ["repairs:manage"]);
    expect((await choices()).map((c) => c.value)).toEqual(["later"]);
    cleanup();
    cancel({});
    await waitFor(() => expect(calls.bill).toHaveBeenCalled());
    calls.cancel.mockRejectedValueOnce(new RepairsError(409, "العميل دافع 200 ج.م", "money_held"));
    calls.bill.mockResolvedValue({ ...BILL, held: HELD });
    fireEvent.click(button("أيوه، الغِ التذكرة"));
    expect(await choices()).toHaveLength(2);
    expect(screen.getByRole("alert").textContent).toBe("العميل دافع 200 ج.م");
  });
});
