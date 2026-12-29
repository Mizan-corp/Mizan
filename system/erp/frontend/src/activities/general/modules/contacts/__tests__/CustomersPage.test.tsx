// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import CustomersPage from "../screens/CustomersPage";

const customer = (id: string, name: string, balance: string, more = {}) =>
  ({ id, name, phone: "01000000031", address: null, balance, credit_limit: null, is_active: true, ...more });
const ALL = [customer("1", "شركة النصر للمقاولات العمومية", "48250.75"), customer("2", "مدام هناء", "0"), customer("3", "الحاج سيد", "-350.00")];
const SUMMARY = { total: 3, debtors: 1, total_due: "48250.75", over_limit: 0, inactive_with_balance: 0, inactive_balance: "0" };

const get = vi.fn(async (path: string, q: Record<string, unknown> = {}) => {
  if (path === "/customers") return q.search ? [ALL[1]] : ALL;
  if (path === "/customers/summary") return q.search ? { ...SUMMARY, total: 1, debtors: 0, total_due: "0" } : SUMMARY;
  return [];
});
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: (p: string, q?: Record<string, unknown>) => get(p, q) } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: () => true, user: { is_manager: true } }) }));

// A busy machine draws the first screen in more than the usual second.
configure({ asyncUtilTimeout: 10_000 });
vi.setConfig({ testTimeout: 30_000 });

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ToastProvider><MemoryRouter><CustomersPage /></MemoryRouter></ToastProvider>
    </QueryClientProvider>,
  );
const onAPhone = () => vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358);

describe("the customers screen", () => {
  beforeEach(() => get.mockClear());
  afterEach(() => { cleanup(); vi.restoreAllMocks(); });

  it("keeps the totals of all the customers while a search narrows the list", async () => {
    show();
    await screen.findByText("مدام هناء");
    const due = screen.getAllByText("إجمالي المديونيات").at(-1)!.parentElement!.parentElement!;
    expect(due.textContent).toContain("48,250.75");
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "هناء" } });
    await waitFor(() => expect(screen.queryByText("شركة النصر للمقاولات العمومية")).toBeNull());
    expect(due.textContent).toContain("48,250.75");
  });

  it("gives each customer on a phone the name, the balance and collecting in one tap", async () => {
    onAPhone();
    show();
    const list = await screen.findByRole("list", { name: "العملاء" });
    expect(screen.queryByRole("table")).toBeNull();
    const [owing, settled, credit] = within(list).getAllByRole("listitem");
    expect(owing.textContent).toContain("شركة النصر للمقاولات العمومية");
    expect(owing.textContent).toContain("48,250.75");
    fireEvent.click(within(owing).getByRole("button", { name: "تحصيل دفعة من شركة النصر للمقاولات العمومية" }));
    expect(await screen.findByLabelText(/المبلغ المحصّل/)).toHaveProperty("value", "48250.75");
    expect(settled.textContent).toContain("خالص");
    expect(settled.textContent).not.toContain("0.00");
    expect(within(settled).queryByRole("button", { name: /تحصيل/ })).toBeNull();
    expect(credit.textContent).toContain("ليه عندك");
    expect(credit.textContent).not.toContain("-");
  });
});
