// @vitest-environment jsdom
// Money taken out of a safe isn't an expense; if it was spent on the shop, the form leads to where it is one.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", () => ({ api, ApiError: class extends Error {}, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn() }));
vi.mock("@/stores/auth", () => {
  const state = () => ({ user: { id: "u1", is_manager: true }, tenant: null, can: () => true });
  return { useAuth: Object.assign((sel?: (s: ReturnType<typeof state>) => unknown) => (sel ? sel(state()) : state()), { getState: state }) };
});

import FinancePage from "../FinancePage";
import { ToastProvider } from "@/components/ui";

afterEach(cleanup);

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
