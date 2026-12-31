// @vitest-environment jsdom
// What a customer paid before the shop had Mizan: writing it, putting it right or taking it off, and where it comes out of when
// it goes back.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const who = vi.hoisted(() => ({ can: [] as string[], manager: false }));
const erp = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/stores/auth", () => ({
  useAuth: (sel: (s: unknown) => unknown) => sel({ user: { id: "me", is_manager: who.manager }, can: (p: string) => p.split("|").some((one) => who.can.includes(one)) }),
}));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get: erp.get } }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "b1", warehouses: [{ id: "b1", name: "الفرع الرئيسي" }] }) }));
vi.mock("@app/lib/saleSync", () => ({ shiftHere: vi.fn().mockResolvedValue({ id: "sh1" }) }));
vi.mock("@app/lib/tenant", () => ({ useTenantNav: () => ({ tenantTo: (p: string) => p }) }));
vi.mock("@app/lib/documents", () => ({ printDocument: vi.fn() }));

import { today } from "@/lib/format";
import type { Stage } from "@app/framework/stages";
import type { HeldPayment, RepairsClient, Ticket, TicketBill, TicketPrice } from "../api";
import { beforeIn } from "../ticketView";
import BillCard from "./BillCard";
import CancelDialog from "./CancelDialog";

const STAGES = [["ready", "active"], ["delivered", "done"]].map(([id, kind]) => ({ id, name: id, name_en: null, kind, hidden: false })) as Stage[];
const PRICE = { id: "p1", amount: "650.00", currency: "EGP", state: "approved", purpose: "repair" } as TicketPrice;
const TICKET = {
  id: "t1", tracking_code: "MNT-1", customer_name: "منى سالم", customer_phone: "01012345678", device_label: "iPhone 13", stage: "ready", step_key: "ready", cancelled: false,
  moves: [{ id: "delivered", how: "forward" }], price: PRICE,
} as unknown as Ticket;
const OLD: HeldPayment = { id: "h1", amount: "300.00", left: "300.00", method: "before", paid_on: "2026-12-20", place: null, safe_id: null, at: "2026-12-29T10:00:00Z", by: "وائل", by_id: "other" };
const CASH: HeldPayment = { ...OLD, id: "h2", amount: "100.00", left: "100.00", method: "cash", paid_on: null, by: "منى", by_id: "me" };
const HELD = { total: "400.00", left: "250.00", over: null, payments: [OLD, CASH] };
const BILL: TicketBill = {
  parts: [], parts_total: "0.00", labour: "650.00", inspection: null, over_by: null, branch_id: null, adds: true, bills: true, can_change: true, can_bill: true,
  invoice: null, held: { total: "0.00", left: "650.00", over: null, payments: [] }, takes_deposit: true, agreed_inspection: null,
};
const DESK = ["repairs:manage", "repairs:bill"], OWNER = [...DESK, "finance", "customers", "sales:return"];
const calls = { writeBefore: vi.fn(), correctBefore: vi.fn(), giveBack: vi.fn(), invoice: vi.fn(), bill: vi.fn(), cancel: vi.fn() };
const api = calls as unknown as RepairsClient;
const onBill = vi.fn();
const SAFES = [{ id: "s1", name: "الخزنة الرئيسية", safe_type: "main" }, { id: "s2", name: "خزنة المكتب", safe_type: "permanent" }, { id: "k1", name: "بنك مصر", safe_type: "bank" }];

const inApp = (ui: React.ReactNode) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>
);
function open(bill: Partial<TicketBill> = {}, can = OWNER, manager = false, ticket: Partial<Ticket> = {}) {
  Object.assign(who, { can, manager });
  render(inApp(<BillCard ticket={{ ...TICKET, ...ticket }} prices={[]} bill={{ ...BILL, ...bill }} stages={STAGES} next={null} api={api} onBill={onBill} onBilled={vi.fn()} onPriced={vi.fn()} />));
}
const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>("button", { name });
const dialog = async () => within(await screen.findByRole("dialog"));
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

beforeEach(() => erp.get.mockImplementation(async (path: string) => (path === "/safes" ? SAFES : path === "/customers/known" ? { customers: [] } : [])));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

describe("money paid before the shop had Mizan", () => {
  it("is offered to the manager or who holds finance, beside the deposit", () => {
    for (const [can, manager, offered] of [[DESK, false, false], [DESK, true, true], [OWNER, false, true]] as const) {
      open({}, [...can], manager);
      expect(!!screen.queryByRole("button", { name: "مدفوع قبل ميزان" })).toBe(offered);
      expect(button("استلم مقدم")).toBeTruthy();
      cleanup();
    }
  });

  it("asks how much and which day before today, and says it is in no drawer", async () => {
    calls.writeBefore.mockResolvedValue({ payment_id: "h1", bill: BILL });
    open();
    fireEvent.click(button("مدفوع قبل ميزان"));
    const d = await dialog();
    expect(d.getByText(/مش بتدخل الدرج/)).toBeTruthy();
    expect(d.getByText(/رصيد العميل القديم/)).toBeTruthy();
    type("المبلغ", "300");
    fireEvent.click(d.getByRole("button", { name: "اكتب 300 ج.م" }));
    expect(d.getByRole("alert").textContent).toBe("اختار اليوم اللي دفع فيه.");
    fireEvent.click(screen.getByLabelText("اتدفعت يوم"));
    const grid = await screen.findByRole("grid");
    fireEvent.keyDown(document.activeElement!, { key: "Enter" });
    fireEvent.click(document.activeElement!);
    await waitFor(() => expect(grid.isConnected).toBe(false));
    fireEvent.click(d.getByRole("button", { name: "اكتب 300 ج.م" }));
    await waitFor(() => expect(calls.writeBefore).toHaveBeenCalled());
    const [, draft] = calls.writeBefore.mock.calls[0];
    expect(draft).toEqual({ request_id: expect.any(String), amount: "300", paid_on: expect.any(String), warehouse_id: "b1" });
    expect(draft.paid_on < today()).toBe(true);
    expect((await screen.findByRole("status")).textContent).toBe("اتكتب 300 ج.م مدفوع قبل ميزان.");
  });

  it("warns when the customer with that number already has money on his account", async () => {
    erp.get.mockImplementation(async (path: string, q?: { phone: string }) => (path === "/customers/known" && q?.phone === "01012345678" ? { customers: [{ id: "c1", name: "منى سالم", balance: "-300.00" }] } : []));
    open();
    fireEvent.click(button("مدفوع قبل ميزان"));
    expect((await (await dialog()).findByText(/في حسابه عندك/)).textContent).toMatch(/منى سالم.*300 ج\.م.*ماتكتبهاش هنا تاني/);
  });

  it("is listed with the day it was paid, and is put right or taken off by who may write it", async () => {
    calls.correctBefore.mockResolvedValue({ payment_id: "h3", bill: BILL });
    const correct = async () => {
      open({ held: { ...HELD, payments: [OLD] } });
      expect(within(screen.getByRole("region", { name: "مدفوع قبل الفاتورة" })).getByRole("listitem").textContent).toMatch(/300 ج\.م.*مدفوع قبل ميزان.*20 ديسمبر 2026.*كتبها.*وائل/);
      fireEvent.click(button("إجراءات 300 ج.م"));
      fireEvent.click(await screen.findByRole("menuitem", { name: "صحّح المبلغ أو اليوم" }));
      return dialog();
    };
    let d = await correct();
    type("المبلغ", "200");
    fireEvent.click(d.getByRole("button", { name: "احفظ التصحيح" }));
    expect(d.getByRole("alert").textContent).toBe("اكتب سبب التصحيح.");
    type("السبب", "كتبت 300 بدل 200");
    fireEvent.click(d.getByRole("button", { name: "احفظ التصحيح" }));
    await waitFor(() => expect(calls.correctBefore).toHaveBeenCalledWith("t1", "h1", { request_id: expect.any(String), amount: "200", paid_on: "2026-12-20", reason: "كتبت 300 بدل 200" }));
    cleanup();
    d = await correct();
    fireEvent.click(d.getByRole("button", { name: "شيلها، ماكانش دافع" }));
    expect(d.getByRole("alert").textContent).toBe("اكتب سبب التصحيح.");
    type("السبب", "ماكانش دافع");
    fireEvent.click(d.getByRole("button", { name: "شيلها، ماكانش دافع" }));
    await waitFor(() => expect(calls.correctBefore).toHaveBeenLastCalledWith("t1", "h1", { request_id: expect.any(String), reason: "ماكانش دافع" }));
    cleanup();
    open({ held: { ...HELD, payments: [OLD] } }, DESK);
    fireEvent.click(button("إجراءات 300 ج.م"));
    expect((await screen.findAllByRole("menuitem")).map((m) => m.textContent)).toEqual(["اطبع الإيصال"]);
  });

  it("goes back last, and asks where from only when some of it does", async () => {
    calls.giveBack.mockResolvedValue(BILL);
    open({ held: HELD });
    fireEvent.click(button("رجّع فلوس للعميل"));
    const d = await dialog();
    type("المبلغ", "100");
    expect(d.queryByText(/تطلع منين/)).toBeNull();
    type("المبلغ", "350");
    expect(d.getByText("250 ج.م مدفوعة قبل ميزان، فمش في درج ولا حساب هنا. تطلع منين؟")).toBeTruthy();
    type("السبب", "العميل غيّر رأيه");
    // Nothing is chosen for them.
    expect(["درج الكاشير", "خزنة", "محفظة", "حساب بنكي"].map((name) => d.getByRole("button", { name }).getAttribute("aria-pressed"))).toEqual(Array(4).fill("false"));
    fireEvent.click(d.getByRole("button", { name: "رجّع 350 ج.م" }));
    expect(d.getByRole("alert").textContent).toBe("اختار الفلوس هتطلع منين.");
    expect(calls.giveBack).not.toHaveBeenCalled();
    fireEvent.click(d.getByRole("button", { name: "خزنة" }));
    await d.findByRole("option", { name: "خزنة المكتب" });
    expect(d.queryByRole("option", { name: "بنك مصر" })).toBeNull();
    fireEvent.click(d.getByRole("button", { name: "رجّع 350 ج.م" }));
    expect(d.getByRole("alert").textContent).toBe("اختار الفلوس هتطلع منين.");
    fireEvent.change(d.getByLabelText("خزنة"), { target: { value: "safe:s2" } });
    fireEvent.click(d.getByRole("button", { name: "رجّع 350 ج.م" }));
    await waitFor(() => expect(calls.giveBack).toHaveBeenCalledWith("t1", {
      request_id: expect.any(String), amount: "350", before_from: { method: "cash", safe_id: "s2", wallet_id: null }, warehouse_id: "b1", reason: "العميل غيّر رأيه" }));
  });

  it("is asked about where a bill leaves some of it, and where a ticket is cancelled over it", async () => {
    const drawer = { method: "cash", safe_id: null, wallet_id: null };
    calls.invoice.mockResolvedValue({ bill: BILL, item: TICKET });
    open({ held: { ...HELD, left: "0.00", over: "150.00" } }, OWNER, false, { price: { ...PRICE, amount: "250.00" } });
    fireEvent.click(button("اعمل الفاتورة"));
    let d = await dialog();
    fireEvent.click(d.getByRole("button", { name: "رجّعهم دلوقتي" }));
    expect(d.getByText(/^50 ج\.م مدفوعة قبل ميزان/)).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "اعمل الفاتورة" }));
    expect(d.getByRole("alert").textContent).toBe("اختار الفلوس هتطلع منين.");
    expect(calls.invoice).not.toHaveBeenCalled();
    fireEvent.click(d.getByRole("button", { name: "درج الكاشير" }));
    fireEvent.click(d.getByRole("button", { name: "اعمل الفاتورة" }));
    await waitFor(() => expect(calls.invoice).toHaveBeenCalledWith("t1", expect.objectContaining({ rest: "back", before_from: drawer })));
    cleanup();

    calls.bill.mockResolvedValue({ ...BILL, held: { ...HELD, payments: [OLD], total: "300.00" } });
    calls.cancel.mockResolvedValue({ item: TICKET });
    render(inApp(<CancelDialog ticket={TICKET} stages={STAGES} api={api} onSaved={vi.fn()} onClose={vi.fn()} />));
    d = await dialog();
    fireEvent.click(await d.findByRole("radio", { name: /^رجّع 300/ }));
    expect(d.queryByText("بنفس الطريقة اللي اتدفعت بيها.")).toBeNull();
    expect(d.getByText(/تطلع منين/)).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "رجّعها والغِ التذكرة" }));
    expect(d.getByRole("alert").textContent).toBe("اختار الفلوس هتطلع منين.");
    expect(calls.cancel).not.toHaveBeenCalled();
    fireEvent.click(d.getByRole("button", { name: "درج الكاشير" }));
    fireEvent.click(d.getByRole("button", { name: "رجّعها والغِ التذكرة" }));
    await waitFor(() => expect(calls.cancel).toHaveBeenCalledWith("t1", { held: "back", request_id: expect.any(String), warehouse_id: "b1", before_from: drawer }));
  });

  it("counts what of it goes back", () => {
    expect([beforeIn(HELD, "100"), beforeIn(HELD, "100.50"), beforeIn(HELD, "400"), beforeIn({ ...HELD, payments: [CASH] }, "100")]).toEqual([null, "0.50", "300.00", null]);
  });
});
