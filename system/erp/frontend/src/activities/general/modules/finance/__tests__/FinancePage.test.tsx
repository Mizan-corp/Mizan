// @vitest-environment jsdom
// Money taken out of a safe isn't an expense; if it was spent on the shop, the form leads to where it is one.
import { act, cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", () => ({ api, ApiError: class extends Error { constructor(public status: number, m: string, public body?: unknown) { super(m); } }, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn() }));
const me = vi.hoisted(() => ({ id: "u1", is_manager: true, all_branches: true }));
vi.mock("@/stores/auth", () => {
  const state = () => ({ user: me, tenant: null, can: () => true });
  return { useAuth: Object.assign((sel?: (s: ReturnType<typeof state>) => unknown) => (sel ? sel(state()) : state()), { getState: state }) };
});

import FinancePage from "../FinancePage";
import { ToastProvider } from "@/components/ui";
import { ApiError } from "@/lib/api";

// A busy machine draws the page in more than the usual second.
configure({ asyncUtilTimeout: 10_000 });
afterEach(() => { cleanup(); me.all_branches = true; api.post.mockReset(); vi.useRealTimers(); });

it("takes a withdrawal that was spent on the shop to the expense form, with what was typed", async () => {
  const safe = { id: "s1", name: "الخزينة الرئيسية", balance: 5000, is_active: true, safe_type: "permanent", location: null };
  api.get.mockImplementation(async (path: string) =>
    path === "/safes" ? [safe] : path === "/expenses" ? { data: [], total: 0, page: 1, page_size: 25 } : path.startsWith("/reports") || path === "/financial-ledger" ? {} : []);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><FinancePage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "الخزائن والمحافظ النقدية" }));
  fireEvent.click(await screen.findByRole("button", { name: "سحب" }));
  expect(screen.queryByText(/أشخاص/), "nobody holds cash: no section, and the total says nothing of it").toBeNull();
  fireEvent.change(screen.getByLabelText(/^المبلغ/), { target: { value: "350" } });
  fireEvent.change(screen.getByLabelText("البيان"), { target: { value: "تصليح التكييف" } });
  expect(screen.getByText(/السحب مش بيقلّل الربح/).textContent).toBe("السحب مش بيقلّل الربح. لو الفلوس دي اتصرفت على المحل، اختار «مصروف».");
  fireEvent.click(screen.getByRole("button", { name: "«مصروف»" }));

  await screen.findByText("تسجيل مصروف جديد", { selector: "h1, h2, h3" });
  const typed = [...document.querySelectorAll<HTMLInputElement | HTMLSelectElement>("[role=dialog] input, [role=dialog] select")].map((e) => e.value);
  expect(typed).toEqual(expect.arrayContaining(["350", "تصليح التكييف", "safe:s1"]));
  expect(api.post).not.toHaveBeenCalled();
});

it("clears the cash somebody holds for the shop: into the safe in one step, or as an expense paid from it", async () => {
  const main = { id: "s1", name: "الخزينة الرئيسية", balance: "5000.00", is_active: true, safe_type: "permanent", location: null, created_at: "2026-03-01T08:00:00Z" };
  const bank = { ...main, id: "s2", name: "البنك الأهلي", safe_type: "bank", created_at: "2026-01-01T08:00:00Z" }, branch = { ...main, id: "s3", name: "خزنة الفرع", created_at: "2026-09-01T08:00:00Z" };
  const held = { id: "p1", name: "أحمد سمير", balance: "350.00", is_active: true, safe_type: "person" }, settled = { ...held, id: "p2", name: "هالة فؤاد", balance: "0.00" };
  api.get.mockImplementation(async (path: string, query?: { people?: string }) =>
    path === "/safes" ? [bank, branch, main, ...(query?.people ? [held, settled] : [])] : path === "/expenses" ? { data: [], total: 0, page: 1, page_size: 25 }
      : path.startsWith("/reports") || path === "/financial-ledger" ? {} : []);
  api.post.mockResolvedValue({ ok: true });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><FinancePage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "الخزائن والمحافظ النقدية" }));
  const people = (await screen.findByRole("heading", { name: "فلوس مع أشخاص" })).closest("section")!;
  expect(within(people).getByText("أحمد سمير")).toBeTruthy();
  expect(within(people).queryByRole("button", { name: "إيداع" })).toBeNull();
  expect(screen.getByText("3 خزائن")).toBeTruthy();
  expect(screen.queryByText("هالة فؤاد"), "who holds nothing").toBeNull();
  fireEvent.click(screen.getByRole("checkbox", { name: "إظهار الخزائن والمحافظ الموقوفة" }));
  expect(await screen.findByRole("button", { name: "سجل هالة فؤاد" })).toBeTruthy();

  const card = () => screen.getByRole("button", { name: "سجل أحمد سمير" }).closest("section")!;
  fireEvent.click(within(card()).getByRole("button", { name: "انقل لخزنة" }));
  expect([...screen.getByLabelText<HTMLSelectElement>("بتروح فين *").options].map((o) => o.text)).toEqual(["— اختر المكان —", "الخزينة الرئيسية", "خزنة الفرع", "البنك الأهلي", "هالة فؤاد"]);
  fireEvent.click(await screen.findByRole("button", { name: "تأكيد العملية" }));
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/safes/p1/move", expect.objectContaining({ to_safe_id: "s1", amount: "350.00" })));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  fireEvent.click(within(card()).getByRole("button", { name: "خدها المالك" }));
  expect((await screen.findByRole("dialog")).textContent).toContain("اللي خده المالك مش مصروف، ومش بيقلّل الربح.");
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  fireEvent.click(within(card()).getByRole("button", { name: "مصروف" }));
  await waitFor(() => expect(document.querySelector<HTMLSelectElement>("#ex-source")?.selectedOptions[0]?.textContent).toContain("أحمد سمير"));
});

it("gives a safe a branch only in a shop of several, and says whose each one is", async () => {
  const main = { id: "s1", name: "الخزينة الرئيسية", balance: "10.00", is_active: true, safe_type: "permanent", location: null, warehouse_id: null, branch: null };
  const nasr = { ...main, id: "s2", name: "خزنة مدينة نصر", balance: "50.00", warehouse_id: "w1", branch: "مدينة نصر" };
  let branches = [{ id: "w1", name: "مدينة نصر" }, { id: "w2", name: "المعادي" }];
  api.get.mockImplementation(async (path: string) =>
    path === "/safes" ? [main, nasr] : path === "/stock/warehouses" ? branches : path === "/expenses" ? { data: [], total: 0, page: 1, page_size: 25 }
      : path.startsWith("/reports") || path === "/financial-ledger" ? {} : []);
  api.post.mockResolvedValue({});
  const open = async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><ToastProvider><FinancePage /></ToastProvider></MemoryRouter></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "الخزائن والمحافظ النقدية" }));
    fireEvent.click(await screen.findByRole("button", { name: "خزنة أو حساب بنكي" }));
  };
  await open();
  expect(screen.getByText("فرع مدينة نصر", { selector: "p" })).toBeTruthy();
  const box = await screen.findByLabelText<HTMLSelectElement>("الفرع");
  expect([...box.options].map((o) => o.text)).toEqual(["كل الشركة", "فرع مدينة نصر", "فرع المعادي"]);
  fireEvent.change(screen.getByLabelText("الاسم *"), { target: { value: "خزنة المعادي" } });
  fireEvent.change(box, { target: { value: "w2" } });
  fireEvent.click(screen.getByRole("button", { name: "حفظ" }));
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/safes", { name: "خزنة المعادي", location: null, safe_type: "permanent", warehouse_id: "w2" }));
  cleanup();
  localStorage.clear();
  branches = branches.slice(0, 1);
  api.get.mockClear();
  await open();
  await waitFor(() => expect(api.get.mock.calls.map(([path]) => path)).toContain("/stock/warehouses"));
  await act(async () => { await Promise.all(api.get.mock.results.map((r) => r.value)); });
  expect(screen.queryByLabelText("الفرع")).toBeNull();
});

it("says why an expense isn't cancelled, and leaves neither the refusal nor the reason on the next one", async () => {
  const refused = "المصروف «إيجار» من شهر 2026-11، وهو مغلق، فمش هيتلغي. لو فلوسه رجعت، سجّلها إيراد من الوردية، وهتتسجل بتاريخ النهارده.";
  const expense = (id: string, description: string, date: string) => ({
    id, description, date, amount: 500, tax_amount: 0, status: "approved", payment_method: "safe", is_recurring: false });
  const rows = [expense("e1", "إيجار", "2026-11-05"), expense("e2", "كهربا", "2026-12-05")];
  api.get.mockImplementation(async (path: string) =>
    path === "/expenses" ? { data: rows, total: 2, page: 1, page_size: 25 } : path.startsWith("/reports") || path === "/financial-ledger" || path === "/expenses/summary" ? {} : []);
  api.post.mockRejectedValue(new Error(refused));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><FinancePage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "مصادقات وسجل المصروفات" }));
  const open = async (description: string) => {
    const row = (await screen.findAllByText(description)).map((e) => e.closest("tr")).find(Boolean)!;
    fireEvent.click(within(row).getByRole("button", { name: "إلغاء" }));
    return screen.findByRole("dialog");
  };
  let dialog = await open("إيجار");
  fireEvent.change(within(dialog).getByLabelText("سبب الإلغاء"), { target: { value: "اتسجل غلط" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "تأكيد الإلغاء وإرجاع المبلغ" }));
  await within(dialog).findByText(refused);
  fireEvent.keyDown(dialog, { key: "Escape" });

  dialog = await open("كهربا");
  expect(within(dialog).queryByText(refused)).toBeNull();
  expect(within(dialog).getByLabelText<HTMLInputElement>("سبب الإلغاء").value).toBe("");
});

it("records the expense that was typed, 33,5 as 33.50, and waits for an amount or a tax it can't read", async () => {
  api.get.mockImplementation(async (path: string) =>
    path === "/safes" ? [{ id: "s1", name: "الخزينة الرئيسية", balance: 5000, is_active: true, safe_type: "permanent", location: null }]
      : path === "/expenses" ? { data: [], total: 0, page: 1, page_size: 25 } : path.startsWith("/reports") || path === "/financial-ledger" ? {} : []);
  api.post.mockResolvedValue({});
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><FinancePage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: /مصادقات وسجل المصروفات/ }));
  fireEvent.click((await screen.findAllByRole("button", { name: /مصروف جديد|تسجيل مصروف/ }))[0]);
  fireEvent.change(screen.getByLabelText(/^البيان/), { target: { value: "كهرباء" } });
  const amount = document.querySelector<HTMLInputElement>("#ex-amount")!;
  const save = () => document.querySelector<HTMLButtonElement>("[role=dialog] button[type=submit]")!;
  fireEvent.change(amount, { target: { value: "abc" } });
  expect(screen.getByRole("alert").textContent).toBe("اكتبه بالأرقام، 33.50 مثلًا.");
  expect([amount.value, save().disabled]).toEqual(["abc", true]);
  fireEvent.change(amount, { target: { value: "33,5" } });
  fireEvent.click(save());
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/expenses", expect.objectContaining({ amount: "33.50" })));
});

it("records a draft of a closed month as of today, from the refusal itself", async () => {
  const refused = "المصروف «إيجار» من شهر 2026-11، وهو مغلق، فمش هيتعتمد بتاريخه. سجّله بتاريخ النهارده، وتاريخه الأصلي هيفضل مكتوب في الملاحظات.";
  const draft = (id: string, description: string) => ({ id, description, date: "2026-11-25", amount: 500, tax_amount: 0, status: "draft",
    payment_method: "safe", safe_id: "s1", is_recurring: false });
  api.get.mockImplementation(async (path: string) =>
    path === "/safes" ? [{ id: "s1", name: "الخزينة الرئيسية", balance: 5000, is_active: true, safe_type: "permanent", location: null }]
      : path === "/expenses" ? { data: [draft("e1", "إيجار"), draft("e2", "كهربا")], total: 2, page: 1, page_size: 25, within_balance: true }
        : path.startsWith("/reports") || path === "/financial-ledger" || path === "/expenses/summary" ? {} : []);
  api.post.mockRejectedValueOnce(new ApiError(400, refused, { detail: refused, can_date_today: true })).mockResolvedValue({});
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><FinancePage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "مصادقات وسجل المصروفات" }));
  const open = async (description: string) => {
    const row = (await screen.findAllByText(description)).map((e) => e.closest("tr")).find(Boolean)!;
    fireEvent.click(within(row).getByRole("button", { name: "اعتماد" }));
    return screen.findByRole("dialog");
  };
  let dialog = await open("إيجار");
  within(dialog).getByText("مش هينفع تصرف أكتر من اللي في الخزنة.");
  fireEvent.click(within(dialog).getByRole("button", { name: "اعتماد وصرف المبلغ" }));
  await within(dialog).findByText(refused);
  fireEvent.keyDown(dialog, { key: "Escape" });
  dialog = await open("كهربا");
  expect(within(dialog).queryByRole("button", { name: "سجّله بتاريخ النهارده" })).toBeNull();
  fireEvent.keyDown(dialog, { key: "Escape" });

  api.post.mockRejectedValueOnce(new ApiError(400, refused, { detail: refused, can_date_today: true }));
  dialog = await open("إيجار");
  fireEvent.click(within(dialog).getByRole("button", { name: "اعتماد وصرف المبلغ" }));
  fireEvent.click(await within(dialog).findByRole("button", { name: "سجّله بتاريخ النهارده" }));
  await waitFor(() => expect(api.post).toHaveBeenLastCalledWith("/expenses/e1/approve", { approved: true, safe_id: "s1", wallet_id: null, date_today: true }));
  await screen.findByText("اعتُمد المصروف بتاريخ النهارده وصُرف المبلغ");
});

it("opens on the expense a link names, and says whose it is before anything is done with it", async () => {
  const owed = { id: "e9", description: "رد خصم عجز وردية", date: "2026-12-29", amount: 350.5, tax_amount: 0, status: "draft", payment_method: null, safe_id: null,
    is_recurring: false, correction_id: "r1", owed_to: "محمد علي", owed_for: "أحمد سمير" };
  let row: object = owed;
  api.get.mockImplementation(async (path: string) =>
    path === "/safes" ? [{ id: "s1", name: "الخزينة الرئيسية", balance: 5000, is_active: true, safe_type: "permanent", location: null }]
      : path === "/expenses" ? { data: [row], total: 1, page: 1, page_size: 25 } : path.startsWith("/reports") || path === "/financial-ledger" ? {} : []);
  api.post.mockResolvedValue({});
  api.put.mockResolvedValue({});
  const mount = (to: string) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={[to]}><ToastProvider><FinancePage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  const his = "ده حق محمد علي من تصحيح دفعة أحمد سمير";
  mount("/finance?expense=e9");
  let dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText(`${his}. اعتمده لما تسلّمهوله.`)).toBeTruthy();
  expect(within(dialog).queryByText(/مش هينفع تصرف/), "the safe may go below zero in this shop").toBeNull();
  expect(api.get).toHaveBeenCalledWith("/expenses", expect.objectContaining({ expense_id: "e9" }));
  fireEvent.keyDown(dialog, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  const press = async (name: string) => { fireEvent.click(screen.getByRole("button", { name })); return screen.findByRole("dialog"); };
  const back = async () => { fireEvent.keyDown(dialog, { key: "Escape" }); await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull()); };
  dialog = await press("رفض");
  expect(within(dialog).getByText(`${his}.`)).toBeTruthy();
  await back();
  dialog = await press("حذف رد خصم عجز وردية");
  expect(dialog.textContent).toContain(`${his}.`);
  await back();
  dialog = await press("تعديل رد خصم عجز وردية");
  expect(within(dialog).queryByLabelText(/^المبلغ/)).toBeNull();
  expect(within(dialog).queryByRole("checkbox")).toBeNull();
  fireEvent.change(within(dialog).getByLabelText("ملاحظات"), { target: { value: "هييجي الخميس" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "حفظ التعديل" }));
  await waitFor(() => expect(api.put).toHaveBeenCalledWith("/expenses/e9", { notes: "هييجي الخميس" }));

  cleanup();
  row = { ...owed, status: "approved", safe_id: "s1", payment_method: "cash" };
  mount("/finance?expense=e9");
  await screen.findAllByText("رد خصم عجز وردية");
  expect(screen.queryByRole("dialog")).toBeNull();
  dialog = await press("إلغاء");
  expect(within(dialog).getByText(`${his}، فهيتسجّل تاني مصروف مسودة لحد ما ياخده.`)).toBeTruthy();
});

it("puts the movements' totals in one short summary on a phone, the period's sales and profit under them", async () => {
  api.get.mockImplementation(async (path: string) =>
    path === "/safes" ? [{ id: "s1", name: "الخزينة الرئيسية", balance: "5000.00", is_active: true, safe_type: "permanent", location: null },
      { id: "p1", name: "أحمد سمير", balance: "350.00", is_active: true, safe_type: "person" }]
      : path === "/wallets" ? [{ id: "w1", name: "فودافون كاش", balance: "750.25", is_active: true }]
      : path === "/periods" ? [{ month: "2026-12", status: "open", current: true }]
      : path === "/financial-ledger" ? { total_income: "12900.00", total_expense: "1850.50", net: "11049.50", categories: [] }
      : path === "/reports/profit" ? { net_revenue: "48250.75", gross_profit: "20100.00", net_profit: "-9300.25", source: "ledger" } : []);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><FinancePage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  await screen.findAllByText(/48,250\.75/);
  const plain = (e: Element) => e.textContent!.replace(/[\u2066\u2069]/g, "");
  const [cash, summary] = [...document.querySelectorAll("dl")].map((dl) => dl.parentElement!);
  expect(plain(cash)).toBe("كل الفلوس المتاحة6,100.25ج.مفي الخزن والبنك 5,000.00ج.م · في المحافظ 750.25ج.م · مع أشخاص 350.00ج.م");
  expect([...summary.querySelectorAll("dl > div")].map(plain)).toEqual(["إجمالي الوارد12,900.00ج.م", "إجمالي المنصرف1,850.50ج.م", "الصافي11,049.50ج.م"]);
  expect(plain(summary.querySelector("p")!)).toBe("صافي إيرادات الفترة 48,250.75ج.م · مجمل الربح 20,100.00ج.م · صافي الربح -9,300.25ج.م · من القيود المحاسبية");
  expect(screen.getByText("الشهر الحالي:").parentElement!.textContent).toMatch(/ديسمبر 2026.*مفتوح$/);
  // The tall cards are the computer's.
  for (const label of ["إجمالي الوارد", "مجمل الربح"]) {
    const card = screen.getAllByText(label).find((e) => !summary.contains(e))!;
    expect(card.closest(".grid")!.className).toContain("max-md:hidden");
  }
});

it("shows on a phone what each movement moved and which way, for the drawers and for a safe", async () => {
  const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358);
  const at = "2026-12-28T12:00:00Z";
  api.get.mockImplementation(async (path: string) =>
    path === "/safes" ? [{ id: "s1", name: "الخزينة الرئيسية", balance: 5000, is_active: true, safe_type: "permanent", location: null }]
      : path === "/safes/s1/history" ? [
        { id: "m1", tx_type: "adjustment", amount: "-75.50", note: "فرق جرد الخزنة", created_at: at, user_name: "منى" },
        { id: "m2", tx_type: "deposit", amount: "12500.00", note: null, created_at: at }]
      : path === "/financial-ledger" ? { total_income: 900, total_expense: 350.5, net: 549.5, categories: [{ name: "x", entries: [
        { id: "c1", type: "expense", amount: 350.5, note: "كهربا المحل", created_at: at, category_name: "مرافق", warehouse_name: "الفرع الرئيسي", cashier_name: null },
        { id: "c2", type: "deposit", amount: 900, note: null, created_at: at, category_name: null, warehouse_name: null, cashier_name: null }] }] }
      : path.startsWith("/reports") ? {} : []);
  try {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><ToastProvider><FinancePage /></ToastProvider></MemoryRouter></QueryClientProvider>);
    const words = (list: HTMLElement) => within(list).getAllByRole("listitem").map((li) => li.textContent!.replace(/[\u2066\u2069]/g, ""));
    const drawers = words(await screen.findByRole("list", { name: "حركة الخزينة والمصروفات" }));
    expect(drawers[0]).toMatch(/كهربا المحل.*−350\.50.*مرافق · الفرع الرئيسي.*مصروف/);
    expect(drawers[1]).toMatch(/إيداع.*\+900\.00/);

    fireEvent.click(screen.getByRole("button", { name: "الخزائن والمحافظ النقدية" }));
    fireEvent.click(await screen.findByRole("button", { name: "سجل الخزينة الرئيسية" }));
    const safe = words(await within(await screen.findByRole("dialog")).findByRole("list"));
    expect(safe[0]).toMatch(/فرق جرد الخزنة.*−75\.50.*منى.*تسوية/);
    expect(safe[1]).toMatch(/إيداع.*\+12,500\.00/);
  } finally { width.mockRestore(); }
});

it("says on a phone which expense is approved and not paid yet, and opens it to be approved", async () => {
  const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358);
  const expense = (id: string, description: string, more: object) => ({ id, description, date: "2026-12-05", amount: "12850.50", tax_amount: 0, status: "approved",
    payment_method: "safe", safe_id: "s1", wallet_id: null, is_recurring: false, category_name: "مرافق", ...more });
  api.get.mockImplementation(async (path: string) => path === "/expenses" ? { total: 3, page: 1, page_size: 25, data: [
    expense("e1", "رواتب شهر نوفمبر", { payment_method: "payroll", safe_id: null }), expense("e2", "كهربا", {}), expense("e3", "إيجار", { status: "draft", notes: "عن ديسمبر" })] }
    : path.startsWith("/reports") || path === "/financial-ledger" || path === "/expenses/summary" ? {} : []);
  try {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><ToastProvider><FinancePage /></ToastProvider></MemoryRouter></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "مصادقات وسجل المصروفات" }));
    const rows = within(await screen.findByRole("list", { name: "المصروفات" })).getAllByRole("listitem");
    expect(rows[0].textContent).toMatch(/رواتب شهر نوفمبر.*12,850\.50.*معتمد، لسه ما اتصرفش/);
    expect(rows[1].textContent).not.toMatch(/معتمد/);  // paid, as most are
    expect(rows[2].textContent).toMatch(/إيجار.*مسودة بانتظار الاعتماد/);
    // The other filters wait behind one button; what is on is said under the search, with a way to clear it.
    fireEvent.change(document.querySelector("#exp-status")!, { target: { value: "draft" } });
    const clear = (await screen.findAllByRole("button", { name: "مسح الفلاتر" }))[0];
    expect(clear.parentElement!.textContent).toMatch(/مسودة بانتظار الاعتماد|معتمد/);
    screen.getByRole("button", { name: /\(1\)/ });
    fireEvent.click(clear);
    expect(document.querySelector<HTMLSelectElement>("#exp-status")!.value).toBe("");
    const [, , draft] = within(await screen.findByRole("list", { name: "المصروفات" })).getAllByRole("listitem");
    fireEvent.click(within(draft).getByRole("button"));
    const dialog = await screen.findByRole("dialog");
    within(dialog).getByText("عن ديسمبر");
    fireEvent.click(within(dialog).getByRole("button", { name: "اعتماد" }));
    await screen.findByRole("button", { name: "اعتماد وصرف المبلغ" });
  } finally { width.mockRestore(); }
});

it("works on the shop's own day just after midnight, and on the 1st on the new month", async () => {
  vi.useFakeTimers({ now: new Date("2026-12-31T22:30:00Z"), toFake: ["Date"] }); // 00:30 on 1 January in Cairo
  api.get.mockReset();
  api.get.mockImplementation(async (path: string) => (path.startsWith("/reports") || path === "/financial-ledger" ? {} : []));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><FinancePage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  const day = { from_date: "2027-01-01", to_date: "2027-01-01" };
  await waitFor(() => expect(api.get).toHaveBeenCalledWith("/financial-ledger", day));
  expect(api.get).toHaveBeenCalledWith("/reports/profit", day);
  expect(await screen.findByText(/يناير 2027/)).toBeTruthy();
});

it("a branch's accountant runs its money, puts into the company's, and is told what the totals leave out", async () => {
  me.all_branches = false;
  const main = { id: "s1", name: "الخزينة الرئيسية", balance: null, theirs: false, is_active: true, safe_type: "permanent", location: null, warehouse_id: null };
  const own = { ...main, id: "s2", name: "الدرج الكبير", balance: "700.00", theirs: true, warehouse_id: "w1", branch: "المعادي" };
  const phone = { id: "v1", name: "فودافون الشركة", type: "vodafone_cash", balance: null, theirs: false, is_active: true };
  let answer = () => {};
  const late = new Promise<void>((done) => { answer = done; });
  api.get.mockImplementation(async (path: string) => {
    if (path === "/safes" || path === "/wallets") { await late; return path === "/safes" ? [own, main] : [phone]; }
    return path === "/expenses" ? { data: [], total: 0, page: 1, page_size: 25 } : path === "/stock/warehouses"
      ? [{ id: "w1", name: "المعادي", mine: true, seen: true }, { id: "w2", name: "الدقي", mine: false, seen: false }]
      : path.startsWith("/reports") || path === "/financial-ledger" ? {} : [];
  });
  api.post.mockResolvedValue({ id: "new" });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><FinancePage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  const total = screen.getAllByText("كل الفلوس المتاحة").map((e) => e.closest("div.rounded-xl")).find(Boolean)!;
  expect(total.textContent, "no figure before there is one").not.toMatch(/[0-9]/);
  await act(async () => answer());
  await waitFor(() => expect(total.textContent).toMatch(/700/));
  expect(screen.getAllByText(/من غير حسابات الشركة/), "each of the three, and the phone's one line").toHaveLength(4);
  expect(screen.getByText("خزنة واحدة")).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "الخزائن والمحافظ النقدية" }));
  const card = (name: string) => screen.getByText(name).closest("div.rounded-2xl") as HTMLElement;
  await screen.findByText("الخزينة الرئيسية");
  expect(within(card("الخزينة الرئيسية")).getAllByRole("button").map((b) => b.textContent)).toEqual(["إيداع"]);
  expect(within(card("الخزينة الرئيسية")).getByText(/للمدير العام/)).toBeTruthy();
  expect(within(card("فودافون الشركة")).queryByRole("button")).toBeNull();
  expect(within(card("الدرج الكبير")).getByRole("button", { name: "سحب" })).toBeTruthy();

  // What they add is their branch's: nothing asks them to choose the company or a branch that isn't theirs.
  fireEvent.click(screen.getByRole("button", { name: /خزنة أو حساب بنكي/ }));
  expect(within(await screen.findByRole("dialog")).getByLabelText("الفرع").textContent).toBe("فرع المعادي");
  fireEvent.change(screen.getByLabelText("الاسم *"), { target: { value: "درج صغير" } });
  fireEvent.click(screen.getByRole("button", { name: "حفظ" }));
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/safes", expect.objectContaining({ name: "درج صغير", warehouse_id: "w1" })));
  fireEvent.click(screen.getByRole("button", { name: "مصادقات وسجل المصروفات" }));
  fireEvent.click((await screen.findAllByRole("button", { name: "تسجيل مصروف" }))[0]);
  const branch = await screen.findByLabelText("الفرع") as HTMLSelectElement;
  await waitFor(() => expect(branch.value).toBe("w1"));
  expect([...branch.options].map((o) => o.text)).toEqual(["— اختار الفرع —", "المعادي"]);
  expect([...(screen.getByLabelText("يُصرف من") as HTMLSelectElement).querySelectorAll("optgroup option")].map((o) => (o as HTMLOptionElement).value)).toEqual(["safe:s2"]);
});

it.each([true, false])("a month is closed and opened again by who reaches every branch (%s), and read by who doesn't", async (all) => {
  me.all_branches = all;
  const month = { current: false, closes_with: [], closed_at: null, closed_by_name: null, reopened_at: null, reopened_by_name: null, reopen_reason: null };
  api.get.mockImplementation(async (path: string) => path === "/periods"
    ? [{ ...month, month: "2026-11", status: "open", can_close: true, can_reopen: false }, { ...month, month: "2026-10", status: "closed", can_close: false, can_reopen: true }]
    : path === "/expenses" ? { data: [], total: 0, page: 1, page_size: 25 } : path.startsWith("/reports") || path === "/financial-ledger" ? {} : []);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><FinancePage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "إقفال الفترات المالية" }));
  const row = (await screen.findByText("2026-11")).closest("table")!;
  expect(within(row).queryAllByRole("button").map((b) => b.textContent?.trim())).toEqual(all ? ["إقفال الشهر", "إعادة الفتح"] : []);
});
