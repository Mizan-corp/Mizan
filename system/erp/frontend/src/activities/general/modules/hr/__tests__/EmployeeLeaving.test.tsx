// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { EmployeesTab } from "../components/EmployeesTab";
import { currentMonth, lastDayOf, today } from "../lib";

configure({ asyncUtilTimeout: 5000 });
vi.setConfig({ testTimeout: 30_000 });

const person = (id: string, name: string, more = {}) => ({
  id, emp_code: null, name, position: "بائع", monthly_salary: "6000.00", shift_schedule: null, shift_id: null, hire_date: "2025-01-10",
  left_on: null, is_active: true, ignore_lateness: false, max_lateness_before_overtime_cancellation: null, ...more,
});
let basis = "full";
let items: object[] = [];
const served = async (path: string): Promise<unknown> =>
  path === "/hr/employees/accounts" ? { items: [], counts_from: "2026-11-01" } : path === "/hr/employees" ? { items, total: items.length } : path === "/hr/payroll/period" ? { basis } : path === "/hr/settings" ? {} : [];
const send = vi.fn(async (..._sent: unknown[]) => ({}));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: (p: string) => served(p), put: (p: string, b: unknown) => send(p, b), del: (p: string) => send(p) } }));

const show = (address = "/hr?tab=employees") => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <ToastProvider><MemoryRouter initialEntries={[address]}><EmployeesTab /></MemoryRouter></ToastProvider>
  </QueryClientProvider>,
);
const stop = async (name = "إيقاف محمد") => {
  fireEvent.click(await screen.findByRole("button", { name }));
  return within(await screen.findByRole("dialog"));
};

beforeEach(() => { basis = "full"; items = [person("e1", "محمد")]; send.mockClear(); });
afterEach(() => { cleanup(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

it("stops someone with their last day worked, today unless changed", async () => {
  show();
  const dialog = await stop();
  const day = dialog.getByLabelText("آخر يوم شغل") as HTMLInputElement;
  expect([day.value, day.min, day.max]).toEqual([today(), "2025-01-10", lastDayOf(currentMonth())]);
  expect(await dialog.findByText("آخر مرتب بيتحسب بالأيام لحد اليوم ده.")).toBeTruthy();
  fireEvent.change(day, { target: { value: "" } });
  expect(dialog.getByRole("button", { name: "إيقاف" })).toHaveProperty("disabled", true);
  fireEvent.change(day, { target: { value: "2025-02-14" } });
  fireEvent.click(dialog.getByRole("button", { name: "إيقاف" }));
  await waitFor(() => expect(send).toHaveBeenCalledWith("/hr/employees/e1?last_day=2025-02-14"));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("promises no pay by days to a shop that pays by attendance, and says what to do first", async () => {
  basis = "attendance";
  show();
  const dialog = await stop();
  expect(await dialog.findByText(/احسب الشهر قبل ما توقفه/)).toBeTruthy();
  expect(dialog.queryByText(/بيتحسب بالأيام/)).toBeNull();
});

it("keeps the dialog open with the reason when the day is refused", async () => {
  send.mockRejectedValueOnce(new Error("آخر يوم شغل قبل تاريخ التعيين"));
  show();
  const dialog = await stop();
  fireEvent.click(dialog.getByRole("button", { name: "إيقاف" }));
  expect(await dialog.findByText("آخر يوم شغل قبل تاريخ التعيين")).toBeTruthy();
});

it("shows and corrects the last day of someone who left, and has none for who still works", async () => {
  items = [person("e1", "محمد"), person("e2", "سارة", { is_active: false, left_on: "2025-02-14" })];
  show();
  expect((await screen.findByText(/^آخر يوم /)).textContent).toMatch(/2025/);
  fireEvent.click(screen.getByRole("button", { name: "تعديل محمد" }));
  expect(within(await screen.findByRole("dialog")).queryByLabelText("آخر يوم شغل")).toBeNull();
  fireEvent.keyDown(document, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  fireEvent.click(screen.getByRole("button", { name: "تعديل سارة" }));
  const form = within(await screen.findByRole("dialog"));
  fireEvent.change(form.getByLabelText("آخر يوم شغل"), { target: { value: "2025-02-20" } });
  fireEvent.click(form.getByRole("button", { name: "حفظ" }));
  await waitFor(() => expect(send).toHaveBeenCalledWith("/hr/employees/e2", expect.objectContaining({ left_on: "2025-02-20" })));
});

it("opens at the last day from the payroll page, and saves someone without one as they were", async () => {
  items = [person("e2", "سارة", { is_active: false })];
  show("/hr?tab=employees&q=سارة&employee=e2&at=last-day");
  const form = within(await screen.findByRole("dialog"));
  await waitFor(() => expect(document.activeElement).toBe(form.getByLabelText("آخر يوم شغل")));
  fireEvent.click(form.getByRole("button", { name: "حفظ" }));
  await waitFor(() => expect(send).toHaveBeenCalled());
  expect(send.mock.calls[0][1]).not.toHaveProperty("left_on"); // nobody wrote it: never guessed
});

it("is in English in the English system", async () => {
  useI18nStore.setState({ locale: "en" });
  document.documentElement.lang = "en";
  items = [person("e1", "Omar", { position: "Seller" }), person("e2", "Sara", { position: null, is_active: false, left_on: "2025-02-14" })];
  show();
  const arabic = () => (document.body.textContent ?? "").match(/[\u0600-\u06ff]+/g);
  await screen.findByText("Omar");
  expect(arabic()).toBeNull();
  const dialog = await stop("Stop Omar");
  expect(await dialog.findByText("Their last salary is paid by days, up to this day.")).toBeTruthy();
  expect(arabic()).toBeNull();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  fireEvent.click(screen.getByRole("button", { name: "Edit Sara" }));
  await screen.findByLabelText("Last day worked");
  expect(arabic()).toBeNull();
});

it("says under the box what is wrong with a last day, and sends nothing", async () => {
  items = [person("e2", "سارة", { is_active: false, left_on: "2025-02-14" })];
  show();
  fireEvent.click(await screen.findByRole("button", { name: "تعديل سارة" }));
  const form = within(await screen.findByRole("dialog")), day = form.getByLabelText("آخر يوم شغل"), save = form.getByRole("button", { name: "حفظ" });
  const type = (value: string) => fireEvent.change(day, { target: { value } });
  type("");
  expect(form.queryByRole("alert"), "not while it is being typed").toBeNull();
  fireEvent.click(save);
  expect(form.getByRole("alert").textContent).toBe("اكتب آخر يوم شغل. لو رجع الشغل، دوس «تفعيل» فوق.");
  expect([document.activeElement, day.getAttribute("aria-describedby")]).toEqual([day, "emp-left-wrong"]);
  expect(form.getByRole("button", { name: "تفعيل" })).toHaveProperty("disabled", false);
  type("2025-01-09");
  expect(form.getByRole("alert").textContent).toBe("آخر يوم شغل قبل تاريخ التعيين.");
  type("2999-01-01");
  expect(form.getByRole("alert").textContent).toBe("آخر يوم شغل مايزيدش عن آخر الشهر ده.");
  fireEvent.click(save);
  expect(send).not.toHaveBeenCalled();
  type("2025-02-20");
  expect(form.queryByRole("alert")).toBeNull();
  fireEvent.click(save);
  await waitFor(() => expect(send).toHaveBeenCalledWith("/hr/employees/e2", expect.objectContaining({ left_on: "2025-02-20" })));
});

it("says it when someone is being stopped too, in the reader's language", async () => {
  useI18nStore.setState({ locale: "en" });
  show();
  const dialog = await stop("Stop محمد");
  const day = dialog.getByLabelText("Last day worked");
  fireEvent.change(day, { target: { value: "2025-01-09" } });
  fireEvent.blur(day);
  expect(dialog.getByRole("alert").textContent).toBe("The last day is before the start date.");
  fireEvent.click(dialog.getByRole("button", { name: "Stop" }));
  expect(send).not.toHaveBeenCalled();
});
