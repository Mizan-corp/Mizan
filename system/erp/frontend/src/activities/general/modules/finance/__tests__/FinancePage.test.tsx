// @vitest-environment jsdom
// Money taken out of a safe isn't an expense; if it was spent on the shop, the form leads to where it is one.
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", () => ({ api, ApiError: class extends Error { constructor(public status: number, m: string, public body?: unknown) { super(m); } }, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn() }));
vi.mock("@/stores/auth", () => {
  const state = () => ({ user: { id: "u1", is_manager: true }, tenant: null, can: () => true });
  return { useAuth: Object.assign((sel?: (s: ReturnType<typeof state>) => unknown) => (sel ? sel(state()) : state()), { getState: state }) };
});

import FinancePage from "../FinancePage";
import { ToastProvider } from "@/components/ui";
import { ApiError } from "@/lib/api";

// A busy machine draws the page in more than the usual second.
configure({ asyncUtilTimeout: 10_000 });
afterEach(() => { cleanup(); api.post.mockReset(); });

it("takes a withdrawal that was spent on the shop to the expense form, with what was typed", async () => {
  const safe = { id: "s1", name: "الخزينة الرئيسية", balance: 5000, is_active: true, safe_type: "permanent", location: null };
  api.get.mockImplementation(async (path: string) =>
    path === "/safes" ? [safe] : path === "/expenses" ? { data: [], total: 0, page: 1, page_size: 25 } : path.startsWith("/reports") || path === "/financial-ledger" ? {} : []);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><FinancePage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "الخزائن والمحافظ النقدية" }));
  fireEvent.click(await screen.findByRole("button", { name: "سحب" }));
  fireEvent.change(screen.getByLabelText(/^المبلغ/), { target: { value: "350" } });
  fireEvent.change(screen.getByLabelText("البيان"), { target: { value: "تصليح التكييف" } });
  expect(screen.getByText(/السحب مش بيقلّل الربح/).textContent).toBe("السحب مش بيقلّل الربح. لو الفلوس دي اتصرفت على المحل، اختار «مصروف».");
  fireEvent.click(screen.getByRole("button", { name: "«مصروف»" }));

  await screen.findByText("تسجيل مصروف جديد", { selector: "h1, h2, h3" });
  const typed = [...document.querySelectorAll<HTMLInputElement | HTMLSelectElement>("[role=dialog] input, [role=dialog] select")].map((e) => e.value);
  expect(typed).toEqual(expect.arrayContaining(["350", "تصليح التكييف", "safe:s1"]));
  expect(api.post).not.toHaveBeenCalled();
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
  await vi.waitFor(() => expect(api.post).toHaveBeenCalledWith("/expenses", expect.objectContaining({ amount: "33.50" })));
});

it("records a draft of a closed month as of today, from the refusal itself", async () => {
  const refused = "المصروف «إيجار» من شهر 2026-11، وهو مغلق، فمش هيتعتمد بتاريخه. سجّله بتاريخ النهارده، وتاريخه الأصلي هيفضل مكتوب في الملاحظات.";
  const draft = (id: string, description: string) => ({ id, description, date: "2026-11-25", amount: 500, tax_amount: 0, status: "draft",
    payment_method: "safe", safe_id: "s1", is_recurring: false });
  api.get.mockImplementation(async (path: string) =>
    path === "/safes" ? [{ id: "s1", name: "الخزينة الرئيسية", balance: 5000, is_active: true, safe_type: "permanent", location: null }]
      : path === "/expenses" ? { data: [draft("e1", "إيجار"), draft("e2", "كهربا")], total: 2, page: 1, page_size: 25 }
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
