// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const allowed = vi.hoisted(() => ({ now: new Set<string>() }));
const erp = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/stores/auth", () => ({ useAuth: (sel: (s: unknown) => unknown) => sel({ can: (p: string) => p.split("|").some((one) => allowed.now.has(one)) }) }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get: erp.get } }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "b1", warehouses: [{ id: "b1", name: "الفرع الرئيسي" }, { id: "b2", name: "فرع المعادي" }] }) }));
const shift = vi.hoisted(() => ({ here: vi.fn() }));
vi.mock("@app/lib/saleSync", () => ({ shiftHere: shift.here }));
vi.mock("@app/lib/tenant", () => ({ useTenantNav: () => ({ tenantTo: (p: string) => p }) }));

import type { Stage } from "@app/framework/stages";
import type { RepairsClient, Ticket, TicketBill } from "../api";
import type { Step } from "../ticketView";
import BillCard from "./BillCard";

const STAGES = [["received", "open"], ["ready", "active"], ["delivered", "done"]].map(([id, kind]) => ({ id, name: { received: "تم الاستلام", ready: "جاهز", delivered: "تم التسليم" }[id]!, name_en: null, kind, hidden: false })) as Stage[];
const TICKET = {
  id: "t1", tracking_code: "MNT-1", customer_name: "منى سالم", customer_phone: "01012345678", device_label: "iPhone 13", stage: "ready", step_key: "ready", cancelled: false,
  moves: [{ id: "delivered", how: "forward" }], price: { id: "p1", amount: "1850.00", currency: "EGP", state: "approved" },
} as unknown as Ticket;
const PART = { id: "x1", product_id: "s1", name: "شاشة", name_en: "Screen", unit: "قطعة", qty: "2", list_price: "450.00", price: "400.00", total: "800.00", added_by: "منى", added_at: "2026-12-28T10:00:00Z" };
const BILL: TicketBill = { parts: [PART], parts_total: "800.00", labour: "1050.00", inspection: null, over_by: null, branch_id: "b2", adds: true, bills: true, can_change: true, can_bill: true, invoice: null };
const INVOICE = { id: "i1", number: "INV-7", total: "1850.00", paid: "1850.00", returned: "0.00", over_credit_limit: null, at: "2026-12-28T12:00:00Z" };
const EVERYTHING = ["repairs:manage", "repairs:bill", "repairs:price", "sales:discount", "sales", "shifts"];

const print = vi.hoisted(() => vi.fn());
vi.mock("@app/lib/documents", () => ({ printDocument: print }));
const calls = { findParts: vi.fn(), addPart: vi.fn(), lowerPart: vi.fn(), removePart: vi.fn(), invoice: vi.fn(), setPrice: vi.fn() };
const onBill = vi.fn(), onBilled = vi.fn(), onPriced = vi.fn();
beforeEach(() => shift.here.mockResolvedValue({ id: "sh1" }));
function open(bill: Partial<TicketBill> = {}, { can = EVERYTHING, ticket = TICKET, next = "invoice" as Step, at = "/" }: { can?: string[]; ticket?: Ticket; next?: Step; at?: string } = {}) {
  allowed.now = new Set(can);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[at]}>
      <BillCard ticket={ticket} prices={[]} bill={{ ...BILL, ...bill }} stages={STAGES} next={next} api={calls as unknown as RepairsClient} onBill={onBill} onBilled={onBilled} onPriced={onPriced} />
    </MemoryRouter></QueryClientProvider>,
  );
}
const button = (name: string) => screen.getByRole<HTMLButtonElement>("button", { name });
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("a ticket's parts and invoice", () => {
  it("shows what each part costs him, and the rest of the price as labour", () => {
    open();
    const part = within(screen.getByRole("list", { name: "القطع" })).getByRole("listitem");
    for (const text of ["شاشة", "2 × 400 ج.م", "بدل 450 ج.م", "800 ج.م"]) expect(part.textContent).toContain(text);
    expect(screen.getByText("المصنعية").nextSibling!.textContent).toBe("1,050 ج.م");
  });

  it("with parts turned off, finishes what is on the ticket and adds nothing", () => {
    open({ adds: false });
    expect(screen.queryByRole("button", { name: "ضيف قطعة" })).toBeNull();
    expect(button("إجراءات شاشة")).toBeTruthy();
    expect(button("اعمل الفاتورة").disabled).toBe(false);
    expect(screen.getByText(/اللي على التذكرة يدخل في فاتورتها/)).toBeTruthy();
    cleanup();
    // A shop with no sales any more can only take them off.
    open({ adds: false, bills: false, can_bill: false });
    expect(button("إجراءات شاشة")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /الفاتورة|مجانية/ })).toBeNull();
    expect(screen.getByText(/شيل اللي على التذكرة عشان يرجع المخزون/)).toBeTruthy();
  });

  it("says why a device went without its invoice, until it has one", () => {
    const gone = { ...TICKET, stage: "delivered", step_key: "delivered", unbilled: { reason: "دفع لصاحب المحل", by: "منى", at: "2026-12-29T10:00:00Z" } } as Ticket;
    open({}, { ticket: gone });
    expect(screen.getByText("اتسلّم من غير فاتورة").parentElement!.textContent).toContain("دفع لصاحب المحلمنى");
    cleanup();
    open({ invoice: INVOICE }, { ticket: gone });
    expect(screen.queryByText("اتسلّم من غير فاتورة")).toBeNull();
  });

  it("opens the invoice for who chose to make it while handing the device over", async () => {
    open({}, { at: "/?invoice=1" });
    expect(await screen.findByRole("dialog")).toBeTruthy();
    cleanup();
    open({}, { at: "/?invoice=1", can: ["repairs:manage"] }); // the technician takes no money
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("bills the approved price, takes the money and hands the device over in one press", async () => {
    calls.invoice.mockRejectedValueOnce(new Error("السعر اتغيّر")).mockResolvedValueOnce({ already_recorded: false, payments: [] });
    open();
    fireEvent.click(button("اعمل الفاتورة"));
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByText("القطع 800 ج.م والمصنعية 1,050 ج.م")).toBeTruthy();
    expect(dialog.getByRole<HTMLInputElement>("checkbox", { name: "وسلّم الجهاز دلوقتي (المرحلة تبقى «تم التسليم»)" }).checked).toBe(true);
    fireEvent.click(dialog.getByRole("button", { name: "اعمل الفاتورة" }));
    expect((await dialog.findByRole("alert")).textContent).toBe("السعر اتغيّر");
    fireEvent.click(dialog.getByRole("button", { name: "اعمل الفاتورة" }));
    await waitFor(() => expect(onBilled).toHaveBeenCalled());
    const [first, second] = calls.invoice.mock.calls.map(([, draft]) => draft);
    expect(first).toEqual({ request_id: expect.any(String), price_id: "p1", free_reason: null, warehouse_id: "b2", customer_id: null,
      payments: [{ method: "cash", wallet_id: null, safe_id: null }], stage: "delivered" });
    expect(second.request_id).toBe(first.request_id); // pressed again: the same request
  });

  it("puts it on an account only for a customer of the shop, and on a wallet only when one is chosen", async () => {
    erp.get.mockImplementation(async (path: string) => (path === "/wallets" ? [{ id: "w1", name: "فودافون كاش" }, { id: "w2", name: "أورنج كاش" }] : [{ id: "c1", name: "منى سالم", phone: "01012345678" }]));
    calls.invoice.mockResolvedValue({ already_recorded: true, payments: [{ method: "cash", amount: "1850.00", wallet_id: null }] });
    open();
    fireEvent.click(button("اعمل الفاتورة"));
    const dialog = within(await screen.findByRole("dialog"));
    const go = dialog.getByRole<HTMLButtonElement>("button", { name: "اعمل الفاتورة" });
    fireEvent.click(dialog.getByRole("button", { name: "محفظة" }));
    fireEvent.click(go);
    expect(dialog.getByRole("alert").textContent).toBe("اختار المحفظة الأول.");
    await dialog.findByRole("option", { name: "فودافون كاش" });
    fireEvent.change(dialog.getByLabelText("المحفظة"), { target: { value: "wallet:w1" } });
    expect(dialog.queryByRole("alert")).toBeNull();
    fireEvent.click(dialog.getByRole("button", { name: "على الحساب" }));
    fireEvent.click(go);
    expect(dialog.getByRole("alert").textContent).toBe("اختار صاحب الحساب الأول.");
    expect(calls.invoice).not.toHaveBeenCalled();
    fireEvent.click(await dialog.findByRole("radio"));
    fireEvent.click(go);
    await waitFor(() => expect(calls.invoice).toHaveBeenCalledWith("t1", expect.objectContaining({ customer_id: "c1", payments: [{ method: "credit", wallet_id: null, safe_id: null }] })));
    // An earlier press had recorded it, and in cash: say so.
    expect((await screen.findByRole("status")).textContent).toBe("الفاتورة كانت اتسجلت من أول مرة: كاش 1,850 ج.م.");
  });

  it("says in one wording, before he presses and after, that he has no open shift, and where to open one", async () => {
    const NO_SHIFT = "مفيش وردية مفتوحة ليك في الفرع ده.";
    shift.here.mockResolvedValue(null);
    calls.invoice.mockRejectedValueOnce(new Error("لا توجد وردية مفتوحة لك في هذا الفرع — افتح وردية لتسجيل النقدية"))
      .mockRejectedValueOnce(new Error("إعدادات نقطة البيع تشترط وردية مفتوحة للبيع — افتح وردية أولاً"));
    erp.get.mockImplementation(async (path: string) => (path === "/safes" ? [{ id: "k1", name: "بنك مصر", safe_type: "bank" }] : []));
    open();
    fireEvent.click(button("اعمل الفاتورة"));
    const dialog = within(await screen.findByRole("dialog"));
    expect(await dialog.findByText(NO_SHIFT)).toBeTruthy();
    expect(dialog.getByRole("link", { name: "افتح وردية" }).getAttribute("href")).toBe("/shifts");
    expect(shift.here).toHaveBeenCalledWith("b2"); // the branch the parts left
    fireEvent.click(dialog.getByRole("button", { name: "اعمل الفاتورة" }));
    expect((await dialog.findByRole("alert")).textContent).toBe(NO_SHIFT);
    // No money, no shift needed; a transfer needs one when the till's setting says so, which the server knows.
    fireEvent.click(dialog.getByRole("button", { name: "على الحساب" }));
    expect(dialog.queryByText(NO_SHIFT)).toBeNull();
    fireEvent.click(dialog.getByRole("button", { name: "تحويل بنكي" }));
    await waitFor(() => expect(dialog.getByRole<HTMLSelectElement>("combobox").value).toBe("safe:k1"));
    fireEvent.click(dialog.getByRole("button", { name: "اعمل الفاتورة" }));
    expect((await dialog.findByRole("alert")).textContent).toBe(NO_SHIFT);
    expect(dialog.getByRole("link", { name: "افتح وردية" })).toBeTruthy();
  });

  it("offers a shift to a receptionist too, who may only open and close their own", async () => {
    shift.here.mockResolvedValue(null);
    open({}, { can: ["repairs:manage", "repairs:bill", "shifts:own"] });
    fireEvent.click(button("اعمل الفاتورة"));
    expect((await screen.findByRole("link", { name: "افتح وردية" })).getAttribute("href")).toBe("/shifts");
  });

  it("a free repair says why, and takes no money", async () => {
    calls.invoice.mockResolvedValue({ already_recorded: false, payments: [] });
    open({ can_bill: false });
    expect(screen.queryByRole("button", { name: "اعمل الفاتورة" })).toBeNull();
    shift.here.mockResolvedValue(null);
    fireEvent.click(button("صيانة مجانية"));
    const go = await screen.findByRole<HTMLButtonElement>("button", { name: "سجّلها مجانية" });
    expect(screen.queryByRole("link", { name: "افتح وردية" })).toBeNull(); // no money, no shift
    fireEvent.click(go);
    expect(screen.getByRole("alert").textContent).toBe("اكتب السبب عشان نسجّلها مجانية.");
    expect(calls.invoice).not.toHaveBeenCalled();
    type("السبب", " رجع بنفس العطل ");
    fireEvent.click(go);
    await waitFor(() => expect(calls.invoice).toHaveBeenCalledWith("t1", expect.objectContaining({ free_reason: "رجع بنفس العطل", price_id: null, payments: [] })));
  });

  it("adds a part from the branch the others left, once however often it is sent", async () => {
    const found = { name_en: null, code: "P-7", unit: "قطعة", service: false };
    calls.findParts.mockResolvedValue([{ ...found, id: "s2", name: "بطارية", price: "300.00", left: "4" }, { ...found, id: "s3", name: "غطا", price: "0.00", left: null }, { ...found, id: "s4", name: "كاميرا", price: "90.00", left: "0" }]);
    calls.addPart.mockRejectedValueOnce(new Error("")).mockResolvedValueOnce(BILL);
    open();
    fireEvent.click(button("ضيف قطعة"));
    expect(await screen.findByText("القطعة بتخرج من مخزون فرع المعادي أول ما تضيفها.")).toBeTruthy();
    type("بحث عن صنف", "بط");
    expect((await screen.findByRole("button", { name: /بطارية/ }, { timeout: 3000 })).textContent).toMatch(/P-7.*300 ج\.م.*باقي 4/);
    expect(screen.getByRole("button", { name: /كاميرا/ }).textContent).toContain("خلص من الفرع");
    expect(calls.findParts).toHaveBeenCalledWith("t1", "b2", "بط");
    expect(erp.get).not.toHaveBeenCalled(); // the products' own list isn't his to read
    fireEvent.click(await screen.findByRole("button", { name: /غطا/ }, { timeout: 3000 }));
    expect(screen.getByRole("alert").textContent).toContain("من غير سعر");
    expect(button("ضيفها").disabled).toBe(true);
    fireEvent.click(button("غيّرها"));
    type("بحث عن صنف", "بطا");
    fireEvent.click(await screen.findByRole("button", { name: /بطارية/ }, { timeout: 3000 }));
    type("الكمية", "٢");
    expect(screen.getByText("الإجمالي 600 ج.م")).toBeTruthy();
    fireEvent.click(button("ضيفها"));
    expect((await screen.findByRole("alert")).textContent).toBe("مقدرناش نضيف القطعة. جرّب تاني.");
    fireEvent.click(button("ضيفها"));
    await waitFor(() => expect(onBill).toHaveBeenCalledWith(BILL));
    const [first, second] = calls.addPart.mock.calls.map(([, part]) => part);
    expect(first).toEqual({ id: expect.any(String), product_id: "s2", warehouse_id: "b2", qty: "2" });
    expect(second).toEqual(first);
  });

  it("lowers a part's price, never above its own, and takes a part off", async () => {
    calls.lowerPart.mockResolvedValue(BILL);
    calls.removePart.mockResolvedValue({ ...BILL, parts: [] });
    open();
    fireEvent.click(button("إجراءات شاشة"));
    fireEvent.click(await screen.findByRole("menuitem", { name: "قلّل السعر" }));
    await screen.findByRole("dialog");
    type("سعر الواحدة", "451");
    expect(button("احفظ السعر").disabled).toBe(true);
    expect(screen.getByText("السعر ينفع يقل عن 450 ج.م، ما يزيدش.")).toBeTruthy();
    type("سعر الواحدة", "٣٥٠٫٥");
    fireEvent.click(button("احفظ السعر"));
    await waitFor(() => expect(calls.lowerPart).toHaveBeenCalledWith("t1", "x1", "350.50"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(button("إجراءات شاشة"));
    fireEvent.click(await screen.findByRole("menuitem", { name: "شيلها ورجّعها المخزون" }));
    await waitFor(() => expect(calls.removePart).toHaveBeenCalledWith("t1", "x1"));
  });

  it("says what the invoice waits for", () => {
    open({ can_bill: false }, { ticket: { ...TICKET, price: { ...TICKET.price!, state: "asked" } } });
    expect(screen.getByText("الفاتورة بتتعمل بعد ما العميل يوافق على السعر.")).toBeTruthy();
  });

  it("parts past the price: says by how much and offers another price, with no labour and no invoice", async () => {
    calls.setPrice.mockResolvedValue({});
    open({ can_bill: false, parts_total: "2000.00", labour: null, over_by: "150.00" });
    expect(screen.getByText(/القطع أغلى من سعر الإصلاح بـ 150 ج\.م/)).toBeTruthy();
    expect(screen.queryByText("المصنعية")).toBeNull();
    expect(screen.queryByRole("button", { name: "اعمل الفاتورة" })).toBeNull();
    fireEvent.click(button("غيّر السعر"));
    fireEvent.change(await screen.findByLabelText("المبلغ"), { target: { value: "2200" } });
    fireEvent.click(button("احفظ السعر"));
    await waitFor(() => expect(onPriced).toHaveBeenCalled());
    expect(calls.setPrice).toHaveBeenCalledWith("t1", expect.objectContaining({ amount: "2200" }));
    cleanup();
    open({ can_bill: false, labour: null, over_by: "150.00" }, { can: ["repairs:manage"] });
    expect(screen.queryByRole("button", { name: "غيّر السعر" })).toBeNull(); // whoever sets prices does it
  });

  it("once billed, shows the invoice and what is left of it, with nothing to change", () => {
    open({ can_change: false, can_bill: false, invoice: { ...INVOICE, paid: "0.00" } });
    expect(screen.getByRole("link", { name: "INV-7" }).getAttribute("href")).toBe("/sales?sale=i1");
    expect(screen.getByText(/باقي 1,850 ج\.م على حساب العميل/)).toBeTruthy();
    expect(screen.getAllByRole("button")).toEqual([button("اطبع الفاتورة")]);
    fireEvent.click(button("اطبع الفاتورة"));
    expect(print).toHaveBeenCalledWith("/repairs/tickets/t1/invoice/print");
  });

  it("a technician puts parts on, and takes no money", () => {
    open({}, { can: ["repairs:view", "repairs:manage"] });
    expect(button("ضيف قطعة")).toBeTruthy();
    for (const name of ["اعمل الفاتورة", "صيانة مجانية"]) expect(screen.queryByRole("button", { name })).toBeNull();
  });

  it("someone who only looks has nothing to press", () => {
    open({}, { can: ["repairs:view"] });
    expect(screen.getByText("شاشة")).toBeTruthy();
    expect(screen.queryAllByRole("button")).toEqual([]);
  });
});
