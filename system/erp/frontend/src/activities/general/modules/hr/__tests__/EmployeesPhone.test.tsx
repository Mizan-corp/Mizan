// @vitest-environment jsdom
// The employees list on a phone: names slid out of view, and a stopped employee's row was too faint to read (29 Dec 2026).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { EmployeesTab } from "../components/EmployeesTab";
import { currentMonth } from "../lib";

configure({ asyncUtilTimeout: 5000 });
vi.setConfig({ testTimeout: 30_000 });

const person = (id: string, name: string, more = {}) => ({
  id, emp_code: "104", name, position: "بائع", monthly_salary: "6000.00", shift_schedule: null, shift_id: null, hire_date: "2025-01-10",
  left_on: null, is_active: true, ignore_lateness: false, max_lateness_before_overtime_cancellation: null, ...more,
});
const items = [person("e1", "محمد"), person("e2", "سارة", { is_active: false, left_on: "2025-02-14" }), person("e3", "علي", { is_active: false })];
const served = async (path: string): Promise<unknown> => (path === "/hr/employees/accounts" ? { items: [], counts_from: "2026-11-01" } : path === "/hr/employees" ? { items, total: 3 } : path === "/hr/settings" ? {} : []);
const { send, print } = vi.hoisted(() => ({ send: vi.fn(async (..._sent: unknown[]) => ({})), print: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: (p: string) => served(p), put: (p: string, b: unknown) => send(p, b), del: (p: string) => send(p) } }));
vi.mock("@app/lib/documents", async (original) => ({ ...(await original<object>()), printDocument: print }));

const show = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ToastProvider><MemoryRouter><EmployeesTab /></MemoryRouter></ToastProvider>
  </QueryClientProvider>,
);
const open = async (name: string) => {
  fireEvent.click(await screen.findByRole("button", { name }));
  return within(await screen.findByRole("dialog"));
};

beforeEach(() => { vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); send.mockClear(); print.mockClear(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

it("shows each employee whole, with who stopped and when in words", async () => {
  show();
  const list = await screen.findByRole("list", { name: "الموظفون" });
  expect(screen.queryByRole("table")).toBeNull();
  const said = within(list).getAllByRole("listitem").map((row) => row.textContent!.replace(/[\u2066-\u2069]/g, ""));
  expect(said[0]).toMatch(/^محمد.*6,000\.00.*بائع · 104$/);
  expect(said[1]).toMatch(/آخر يوم 14 فبراير 2025$/);
  expect(said[2]).toMatch(/موقوف$/);
  expect(list.querySelector("[class*=opacity]")).toBeNull();
});

it("cuts neither a long name nor the code after a long job", async () => {
  show();
  const list = await screen.findByRole("list", { name: "الموظفون" });
  expect(within(list).getByText("محمد").className).toContain("line-clamp-3");
  const code = within(within(list).getAllByRole("listitem")[0]).getByText("104");
  expect(code.closest(".whitespace-normal")).not.toBeNull();
  expect(code.closest(".inline-block")).not.toBeNull();
});

it("prints the payslip and stops someone from their own details", async () => {
  show();
  let dialog = await open("بيانات محمد");
  fireEvent.click(dialog.getByRole("button", { name: "إيصال المرتب والتقرير" }));
  dialog = within(await screen.findByRole("dialog", { name: "تقرير محمد" }));
  fireEvent.click(dialog.getByRole("button", { name: "إيصال المرتب" }));
  expect(print).toHaveBeenCalledWith("/hr/payroll/report/employee/e1", { month: currentMonth(), report_type: "ticket", lang: "ar" });
  fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

  dialog = await open("بيانات محمد");
  fireEvent.click(dialog.getByRole("button", { name: "إيقاف" }));
  expect(await screen.findByRole("dialog", { name: "إيقاف محمد" })).toBeTruthy();
});

it("brings someone back, but not while a change waits to be saved", async () => {
  useI18nStore.setState({ locale: "en" });
  show();
  const dialog = await open("Details of سارة");
  const back = () => dialog.getByRole<HTMLButtonElement>("button", { name: "Bring back" });
  fireEvent.change(dialog.getByLabelText("Job"), { target: { value: "Cashier" } });
  expect(back().disabled).toBe(true);
  fireEvent.change(dialog.getByLabelText("Job"), { target: { value: "بائع" } });
  fireEvent.click(back());
  await waitFor(() => expect(send).toHaveBeenCalledWith("/hr/employees/e2", { is_active: true }));
});
