// @vitest-environment jsdom
// On a phone each advance, deduction or bonus is whole in its row, with the way to cancel it in sight.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { AdvancesTab } from "../components/AdvancesTab";

configure({ asyncUtilTimeout: 10_000 });
const advance = (id: string, emp_name: string, more = {}) => ({ id, employee_id: id, emp_name, amount: "150.00", date: "2026-11-10", note: null, record_type: "خصم",
  status: "active", carried_from_period_id: null, shift_id: null, collected_month: null, settled_reason: null, cancel_reason: null, ...more });
const items = [advance("a1", "نورهان", { note: "كسر شاشة" }), advance("a2", "كريم", { record_type: "مكافأة", collected_month: "2026-11" }),
  advance("a3", "منى", { shift_id: "s1", due_month: "2026-11", note: "عجز وردية السبت 21 نوفمبر" }), advance("a4", "سعاد", { shift_id: "s2", due_month: "2026-12", record_type: "مكافأة" }),
  advance("a5", "هدى", { shift_id: "s3", collected_month: "2026-12", record_type: "مكافأة" }), advance("a6", "سلمى", { shift_id: "s4", collected_month: "2026-11" })];
const { send } = vi.hoisted(() => ({ send: vi.fn(async (..._sent: unknown[]) => ({})) }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: {
  get: async (path: string) => (path.startsWith("/hr/advances") ? { items, total: 6 } : []), post: (p: string, b: unknown) => send(p, b) } }));

beforeEach(() => { vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("shows each whole, and cancels one from its row", async () => {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ToastProvider><MemoryRouter><AdvancesTab /></MemoryRouter></ToastProvider>
    </QueryClientProvider>,
  );
  const list = await screen.findByRole("list", { name: "السلف والخصومات والمكافآت" });
  expect(screen.queryByRole("table")).toBeNull();
  const said = within(list).getAllByRole("listitem").map((row) => row.textContent!.replace(/[\u2066-\u2069]/g, ""));
  expect(within(list).getByText("نورهان").className).toContain("line-clamp-3");
  expect(said[0]).toMatch(/^نورهان.*150\.00.*خصم · 10 نوفمبر 2026 · كسر شاشة/);
  expect(said[1]).toMatch(/^كريم.*مكافأة.*في مرتبات 2026-11$/);
  // A shift's shortage isn't cancelled from here, so it has no button that could only refuse.
  expect(said[2]).toMatch(/^منى.*عجز وردية السبت 21 نوفمبر.*القرار فيه من صفحة المرتبات$/);
  expect(within(list).getByRole("link", { name: "المرتبات" }).getAttribute("href")).toMatch(/\/hr\/payroll\?month=2026-11$/);
  expect(said.slice(3).map((x) => x.match(/2026(\D.*)$/)![1])).toEqual(["هيرجع مع مرتب ديسمبر", "رجع مع مرتب ديسمبر", "في مرتبات 2026-11"]);
  expect(within(list).getAllByRole("button")).toHaveLength(1);
  fireEvent.click(within(list).getByRole("button", { name: "إلغاء خصم: نورهان" }));
  fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "أكّد الإلغاء" }));
  await waitFor(() => expect(send).toHaveBeenCalledWith("/hr/advances/a1/cancel", { reason: null }));
});
