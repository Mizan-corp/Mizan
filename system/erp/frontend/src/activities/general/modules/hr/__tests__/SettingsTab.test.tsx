// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";

const api = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(async (_path: string, body: { settings: object }) => ({ ...SETTINGS, ...body.settings })) }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api }));

import { SettingsTab } from "../components/SettingsTab";

const SETTINGS = {
  records_attendance: true, days_in_month: null, paid_leave_days: null, grace_period_minutes: null, late_penalty_multiplier: null, missing_checkout_penalty_hours: null,
  apply_missing_checkout_penalty: false, overtime_enabled: false, weekend_paid: true, weekend_day: 4, day_start_hour: 0, default_shift_start_hour: null, default_shift_end_hour: null,
};
const draw = (settings: object) => {
  api.get.mockResolvedValue({ ...SETTINGS, ...settings });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider><SettingsTab /></ToastProvider></QueryClientProvider>);
};
const save = () => screen.getByRole<HTMLButtonElement>("button", { name: "حفظ الإعدادات" });
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("saves the rest while the month's days aren't answered, and leaves them to the payroll", async () => {
  draw({});
  fireEvent.change(await screen.findByLabelText("سماح التأخير (دقائق)"), { target: { value: "15" } });
  fireEvent.click(save());
  await waitFor(() => expect(api.put).toHaveBeenCalled());
  const sent = api.put.mock.calls[0]![1].settings;
  expect(sent).toMatchObject({ grace_period_minutes: 15 });
  expect(sent).not.toHaveProperty("days_in_month");
});

it("changes an answer, and won't empty it", async () => {
  draw({ days_in_month: 26, paid_leave_days: 0 });
  const days = await screen.findByLabelText("أيام العمل في الشهر");
  fireEvent.change(days, { target: { value: "" } });
  expect([save().disabled, !!screen.getByText("راجع: أيام العمل في الشهر")]).toEqual([true, true]);
  fireEvent.change(days, { target: { value: "٣٠" } });
  fireEvent.click(save());
  await waitFor(() => expect(api.put).toHaveBeenCalledWith("/hr/settings", { settings: expect.objectContaining({ days_in_month: 30, paid_leave_days: 0 }) }));
});
