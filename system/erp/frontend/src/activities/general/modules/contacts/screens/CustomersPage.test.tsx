// @vitest-environment jsdom
// Collecting a payment on the Customers screen: what it settles, and a customer's own credit.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";

const calls = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: calls }));
vi.mock("@/stores/auth", () => {
  const me = { can: () => true, user: { id: "u", is_manager: true } };
  return { useAuth: Object.assign((pick: (s: unknown) => unknown) => pick(me), { getState: () => me }) };
});
vi.mock("@/lib/sound", async (real) => ({ ...(await real<object>()), sound: new Proxy({}, { get: () => () => {} }) }));

import CustomersPage from "./CustomersPage";

// The server sends a customer's balance as a number, and what is due on an invoice as a string.
const customer = (id: string, name: string, balance: number) => ({ id, name, balance, phone: null, address: null, credit_limit: null, is_active: true });
const line = (id: string, type: string, more: object) => ({
  id, type, ref: "1", note: null, date: "2026-12-01T10:00:00Z", debit: 0, credit: 0, balance: 0, can_reverse: false, remaining: null, ...more });

const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "main", name: "الفرع الرئيسي", mine: true }, { id: "maadi", name: "فرع المعادي", mine: true }],
  "/shifts/current": { id: "shift" },
  "/safes": [{ id: "s", name: "الخزنة", safe_type: "cash" }],
  "/customers": [customer("a", "أحمد", 300), customer("m", "منى", -150)],
  "/customers/summary": { total: 2, debtors: 1, total_due: "300.00", over_limit: 0, inactive_with_balance: 0, inactive_balance: "0" },
  "/customers/a/open-invoices": [
    { id: "s1", invoice_number: "INV-1", created_at: "2026-12-01T10:00:00Z", total: "100.00", due: "100.00" },
    { id: "s2", invoice_number: "INV-2", created_at: "2026-12-05T10:00:00Z", total: "200.00", due: "200.00" }],
  "/customers/m/open-invoices": [],
  "/customers/a/ledger": { total: 3, page: 1, pages: 1, items: [
    line("p", "payment", { credit: 170, settled: [{ invoice: null, kind: "opening", amount: 20 }, { invoice: "INV-1", kind: "invoice", amount: 100 }], left: 50, balance: -50 }),
    line("i1", "invoice", { ref: "INV-1", debit: 100, remaining: 0 }),
    line("i2", "invoice", { ref: "INV-2", debit: 200, remaining: 150 })] },
};

const mount = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><CustomersPage /></ToastProvider></MemoryRouter>
  </QueryClientProvider>);
/** The payment window knows the drawer: nothing is recorded before. */
const drawerNamed = () => screen.findByText(/الكاش هيدخل درج ورديتك المفتوحة في/);
const row = async (name: string) => within((await screen.findByText(name)).closest("tr")!);

beforeEach(() => {
  calls.get.mockImplementation(async (path: string) => ANSWERS[path] ?? []);
  calls.post.mockResolvedValue({ settled: [{ invoice: "INV-1", kind: "invoice", amount: 100 }], left: 50 });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); localStorage.clear(); });

describe("collecting a payment", () => {
  it("settles the oldest first unless an invoice is chosen, and says what it settled", async () => {
    mount();
    fireEvent.click((await row("أحمد")).getByRole("button", { name: /تحصيل دفعة/ }));
    await drawerNamed();
    const invoice = await screen.findByLabelText<HTMLSelectElement>("تسدّد");
    await waitFor(() => expect(within(invoice).getAllByRole("option")).toHaveLength(3));
    expect(invoice.value).toBe("");
    const amount = screen.getByLabelText<HTMLInputElement>(/المبلغ المحصّل/);
    expect(amount.value).toBe("300.00");
    fireEvent.change(amount, { target: { value: "150" } });
    fireEvent.click(screen.getByRole("button", { name: "تأكيد تسجيل الدفعة" }));
    await waitFor(() => expect(calls.post).toHaveBeenCalledWith("/customers/a/payments", expect.objectContaining({ amount: "150.00", sale_id: null })));
    expect(await screen.findByText(/سُجّلت الدفعة\. سدّدت INV-\u20601 .*يبقى رصيداً له/)).toBeTruthy();
  });

  it("collects what was typed, 33,5 as 33.50, and says when it can't be read", async () => {
    mount();
    fireEvent.click((await row("أحمد")).getByRole("button", { name: /تحصيل دفعة/ }));
    await drawerNamed();
    const amount = await screen.findByLabelText<HTMLInputElement>(/المبلغ المحصّل/);
    const save = screen.getByRole<HTMLButtonElement>("button", { name: "تأكيد تسجيل الدفعة" });
    fireEvent.change(amount, { target: { value: "3x" } });
    expect(screen.getByText("اكتبه بالأرقام، 33.50 مثلًا.")).toBeTruthy();
    expect([amount.value, save.disabled]).toEqual(["3x", true]);
    fireEvent.change(amount, { target: { value: "33,5" } });
    fireEvent.click(save);
    await waitFor(() => expect(calls.post).toHaveBeenCalledWith("/customers/a/payments", expect.objectContaining({ amount: "33.50" })));
  });

  it("says which drawer the cash goes into, and sends the branch he works in", async () => {
    localStorage.setItem("mizan.branch", "maadi");
    mount();
    fireEvent.click((await row("أحمد")).getByRole("button", { name: /تحصيل دفعة/ }));
    expect(await screen.findByText(/الكاش هيدخل درج ورديتك المفتوحة في .*فرع المعادي/)).toBeTruthy();
    await waitFor(() => expect(calls.get).toHaveBeenCalledWith("/shifts/current", { warehouse_id: "maadi" }));
    expect(calls.get).not.toHaveBeenCalledWith("/shifts/current", { warehouse_id: "main" });
    fireEvent.click(screen.getByRole("button", { name: "تأكيد تسجيل الدفعة" }));
    await waitFor(() => expect(calls.post).toHaveBeenCalledWith("/customers/a/payments", expect.objectContaining({ warehouse_id: "maadi", safe_id: null, wallet_id: null })));
  });

  it("with no shift open in his branch, waits for a safe or a wallet", async () => {
    localStorage.setItem("mizan.branch", "maadi");
    calls.get.mockImplementation(async (path: string) => (path === "/shifts/current" ? null : ANSWERS[path] ?? []));
    mount();
    fireEvent.click((await row("أحمد")).getByRole("button", { name: /تحصيل دفعة/ }));
    expect(await screen.findByText(/مفيش وردية مفتوحة ليك في .*فرع المعادي/)).toBeTruthy();
    const save = screen.getByRole<HTMLButtonElement>("button", { name: "تأكيد تسجيل الدفعة" });
    expect(save.disabled).toBe(true);
    fireEvent.submit(save.closest("form")!);
    expect(calls.post).not.toHaveBeenCalled();
    expect(screen.getByText("عشان تكمّل: الخزنة أو المحفظة")).toBeTruthy();
    const where = screen.getByLabelText("استُلم المبلغ في");
    expect(within(where).queryByRole("option", { name: /درج/ })).toBeNull();
    await within(where).findByRole("option", { name: "الخزنة" });
    fireEvent.change(where, { target: { value: "safe:s" } });
    fireEvent.click(save);
    await waitFor(() => expect(calls.post).toHaveBeenCalledWith("/customers/a/payments", expect.objectContaining({ safe_id: "s" })));
  });

  it("never saves a credit limit it can't read as none, with Enter either", async () => {
    mount();
    fireEvent.click((await screen.findAllByRole("button", { name: /عميل جديد/ }))[0]);
    const limit = document.querySelector<HTMLInputElement>("#f-customer-credit_limit")!, form = limit.closest("form")!;
    fireEvent.change(form.querySelector("input")!, { target: { value: "منى" } });
    fireEvent.change(limit, { target: { value: "ألف" } });
    fireEvent.submit(form);
    expect(screen.getByText("عشان تكمّل: الحد الائتماني")).toBeTruthy();
    fireEvent.change(limit, { target: { value: "1,000" } });
    fireEvent.submit(form);
    await waitFor(() => expect(calls.post).toHaveBeenCalledWith("/customers", expect.objectContaining({ credit_limit: "1000.00" })));
    expect(calls.post).toHaveBeenCalledTimes(1);
  });

  it("puts it on the invoice chosen, for what is owed on it", async () => {
    mount();
    fireEvent.click((await row("أحمد")).getByRole("button", { name: /تحصيل دفعة/ }));
    await drawerNamed();
    const invoice = await screen.findByLabelText<HTMLSelectElement>("تسدّد");
    await waitFor(() => expect(within(invoice).getAllByRole("option")).toHaveLength(3));
    fireEvent.change(invoice, { target: { value: "s2" } });
    expect(screen.getByLabelText<HTMLInputElement>(/المبلغ المحصّل/).value).toBe("200.00");
    fireEvent.click(screen.getByRole("button", { name: "تأكيد تسجيل الدفعة" }));
    await waitFor(() => expect(calls.post).toHaveBeenCalledWith("/customers/a/payments", expect.objectContaining({ amount: "200.00", sale_id: "s2" })));
  });

  it("shows a customer's own credit as his, not as a settled account", async () => {
    mount();
    const mona = await row("منى");
    expect(mona.getByText("ليه عندك")).toBeTruthy();
    expect(mona.getByText(/^[^-\d]*150\.00$/)).toBeTruthy();
    fireEvent.click(mona.getByRole("button", { name: /دفعة مقدمة/ }));
    expect(await screen.findByText(/^ليه عندك 150\.00 /)).toBeTruthy();
    await waitFor(() => expect(screen.queryByLabelText("تسدّد")).toBeNull());  // no open invoice to choose
    expect(screen.getByText(/لا شيء عليه الآن\. المبلغ كله يبقى رصيداً له/)).toBeTruthy();
  });

  it("says on the statement what is left on each invoice and what each payment settled", async () => {
    const phone = vi.spyOn(HTMLElement.prototype, "clientWidth", "get");
    for (const [width, shape, open] of [[1200, "table", /كشف حساب/], [358, "list", /أحمد · كشف حساب/]] as const) {
      phone.mockReturnValue(width);
      mount();
      fireEvent.click(shape === "table" ? (await row("أحمد")).getByRole("button", { name: open }) : await screen.findByRole("button", { name: open }));
      const statement = await within(await screen.findByRole("dialog")).findByRole(shape);
      expect(statement.textContent).toMatch(/سدّدت رصيد قديم قبل ميزان .*INV-1 .*يبقى رصيداً له .*50/);
      expect(within(statement).getByText("لم يبق عليها شيء")).toBeTruthy();
      expect(within(statement).getByText(/متبقي عليها .*150/)).toBeTruthy();
      expect(within(statement).getByText(/^ليه عندك 50\.00 /)).toBeTruthy();
      cleanup();
    }
    phone.mockRestore();
  });

  it("reverses a payment that went into the open shift's drawer, saying where the money leaves from", async () => {
    const said = { drawer: /من درج الوردية المفتوحة/, safe: /من الخزنة أو المحفظة التي استلمته/ };
    calls.get.mockImplementation(async (path: string) => path !== "/customers/a/ledger" ? ANSWERS[path] ?? [] : { total: 3, page: 1, pages: 1, items: [
      line("d", "payment", { credit: 170, can_reverse: true, in_drawer: true, method: "cash" }),
      line("w", "payment", { credit: 80, can_reverse: true, in_drawer: true, method: "wallet" }),
      line("c", "payment", { credit: 60, in_drawer: true, method: "cash" })] });
    mount();
    fireEvent.click((await row("أحمد")).getByRole("button", { name: /كشف حساب/ }));
    const offered = () => screen.findAllByRole("button", { name: "إلغاء" });
    expect(await offered()).toHaveLength(2);
    fireEvent.click((await offered())[1]);
    await screen.findByText(said.safe);
    fireEvent.click(within(screen.getAllByRole("dialog").at(-1)!).getByRole("button", { name: "إغلاق النافذة" }));
    await waitFor(() => expect(screen.queryByText(said.safe)).toBeNull());
    fireEvent.click((await offered())[0]);
    await screen.findByText(said.drawer);
    fireEvent.change(screen.getByLabelText("السبب *"), { target: { value: "العميل الغلط" } });
    fireEvent.click(screen.getByRole("button", { name: "إلغاء الدفعة" }));
    await waitFor(() => expect(calls.post).toHaveBeenCalledWith("/customers/payments/d/reverse", { reason: "العميل الغلط" }));
  });

  it("leaves only the reason and the way back when a payment isn't reversed", async () => {
    const refused = "الدفعة دي اتلغت قبل كده";
    calls.get.mockImplementation(async (path: string) => path !== "/customers/a/ledger" ? ANSWERS[path] ?? []
      : { total: 1, page: 1, pages: 1, items: [line("d", "payment", { credit: 170, can_reverse: true, in_drawer: true, method: "cash" })] });
    calls.post.mockRejectedValue(new Error(refused));
    mount();
    fireEvent.click((await row("أحمد")).getByRole("button", { name: /كشف حساب/ }));
    fireEvent.click(await screen.findByRole("button", { name: "إلغاء" }));
    fireEvent.change(await screen.findByLabelText("السبب *"), { target: { value: "العميل الغلط" } });
    fireEvent.click(screen.getByRole("button", { name: "إلغاء الدفعة" }));
    await screen.findByText(refused);
    expect(screen.queryByRole("button", { name: "إلغاء الدفعة" })).toBeNull();
    expect(screen.queryByLabelText("السبب *")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "رجوع" }));
    await waitFor(() => expect(screen.queryByText(refused)).toBeNull());
  });

  it("never carries the invoice chosen for one customer to the next one's payment", async () => {
    mount();
    fireEvent.click((await row("أحمد")).getByRole("button", { name: /تحصيل دفعة/ }));
    const invoice = await screen.findByLabelText<HTMLSelectElement>("تسدّد");
    await waitFor(() => expect(within(invoice).getAllByRole("option")).toHaveLength(3));
    fireEvent.change(invoice, { target: { value: "s2" } });
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), { timeout: 10_000 });
    fireEvent.click((await row("منى")).getByRole("button", { name: /دفعة مقدمة/ }));
    await drawerNamed();
    fireEvent.change(await screen.findByLabelText(/المبلغ المحصّل/), { target: { value: "40" } });
    fireEvent.click(screen.getByRole("button", { name: "تأكيد تسجيل الدفعة" }));
    await waitFor(() => expect(calls.post).toHaveBeenCalledWith("/customers/m/payments", expect.objectContaining({ amount: "40.00", sale_id: null })));
  });

  it("says before it is recorded that the payment is more than he owes, or more than the invoice", async () => {
    mount();
    fireEvent.click((await row("أحمد")).getByRole("button", { name: /تحصيل دفعة/ }));
    await drawerNamed();
    const invoice = await screen.findByLabelText<HTMLSelectElement>("تسدّد");
    await waitFor(() => expect(within(invoice).getAllByRole("option")).toHaveLength(3));
    const amount = screen.getByLabelText(/المبلغ المحصّل/);
    const save = screen.getByRole<HTMLButtonElement>("button", { name: "تأكيد تسجيل الدفعة" });
    expect(screen.getByText("المبلغ يسدّد أقدم ما على العميل أولاً.")).toBeTruthy();
    fireEvent.change(amount, { target: { value: "350" } });
    expect(screen.getByText(/^يزيد 50\.00 .*عن كل ما عليه، ويبقى رصيداً له/)).toBeTruthy();
    expect(save.disabled).toBe(false);
    fireEvent.change(invoice, { target: { value: "s2" } });
    fireEvent.change(amount, { target: { value: "250" } });
    expect(screen.getByText(/^المتبقي على هذه الفاتورة 200\.00/)).toBeTruthy();
    expect(save.disabled).toBe(true);
    fireEvent.change(amount, { target: { value: "abc" } });
    expect(save.disabled).toBe(true);
  });

  it("speaks English in the payment and statement windows", async () => {
    useI18nStore.getState().setLocale("en");
    try {
      mount();
      fireEvent.click((await row("أحمد")).getByRole("button", { name: /Collect payment/ }));
      const pay = await screen.findByRole("dialog");
      await waitFor(() => expect(within(pay).getAllByRole("option", { name: /left/ })).toHaveLength(2));
      expect(await within(pay).findByText(/The cash goes into the drawer of your open shift in .*الفرع الرئيسي/)).toBeTruthy();
      expect(arabicShown(pay, ["أحمد"]).filter((x) => !x.includes("أحمد") && !x.includes("الفرع الرئيسي"))).toEqual([]);
      fireEvent.keyDown(window, { key: "Escape" });
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
      fireEvent.click((await row("أحمد")).getByRole("button", { name: /Statement/ }));
      const statement = await screen.findByRole("dialog");
      await within(statement).findByRole("table");
      expect(statement.textContent).toMatch(/Paid off Balance from before Mizan .*INV-1 .*stays as credit/);
      expect(arabicShown(statement, ["أحمد"]).filter((x) => !x.includes("أحمد"))).toEqual([]);
    } finally {
      useI18nStore.getState().setLocale("ar");
    }
  });
});
