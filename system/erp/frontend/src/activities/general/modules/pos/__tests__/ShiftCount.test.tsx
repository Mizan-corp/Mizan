// @vitest-environment jsdom
// A shift the system closed said «مطابق», though nobody had counted its drawer.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const { api, auth } = vi.hoisted(() => ({ api: { post: vi.fn() }, auth: { perms: [] as string[] } }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api }));
vi.mock("@/stores/auth", () => ({ useAuth: (sel: (s: unknown) => unknown) => sel({ user: { id: "u" }, can: (p: string) => auth.perms.includes(p) }) }));

import { ToastProvider } from "@/components/ui";
import { ShiftBadge, ShiftCount } from "../components/ShiftCount";
import type { Shift, ShiftSummary } from "../components/ShiftDialogs";
import { UNREAD } from "../money";

const shift = { id: "s", status: "closed", closing_balance: null } as Shift;
const s = (over: Partial<ShiftSummary> = {}) => ({ expected_balance: "1100.00", closing_balance: null, variance: null, ...over }) as ShiftSummary;
const show = (summary: ShiftSummary, onCounted = vi.fn()) => {
  render(<QueryClientProvider client={new QueryClient()}><ToastProvider><ShiftCount shift={shift} s={summary} onCounted={onCounted} /></ToastProvider></QueryClientProvider>);
  return onCounted;
};
beforeEach(() => { auth.perms = []; api.post.mockReset(); });
afterEach(cleanup);

it("is named for what it is, not closed like the others", () => {
  render(<><ShiftBadge shift={shift} /><ShiftBadge shift={{ status: "closed", closing_balance: "0.00" }} /></>);
  expect(screen.getByText("اتقفلت من غير عدّ")).toBeTruthy();
  expect(screen.getByText("مغلقة")).toBeTruthy();
});

it("lets a manager enter the count and see the difference first; a cashier only reads why", async () => {
  show(s());
  expect(screen.getByText(/لا فرق مسجَّل حتى يُدخل المدير العدّ/)).toBeTruthy();
  expect(screen.queryByRole("textbox")).toBeNull();
  cleanup();
  auth.perms = ["supervise"];
  api.post.mockResolvedValueOnce({});
  const counted = show(s());
  fireEvent.change(screen.getByLabelText("النقدية المعدودة"), { target: { value: "1090" } });
  expect(screen.getByText("عجز 10.00 ج.م")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "تسجيل العدّ" }));
  await waitFor(() => expect(counted).toHaveBeenCalledOnce());
  expect(api.post).toHaveBeenCalledWith("/shifts/s/count", { closing_balance: "1090" });
});

it("sends the amount it read, and says under the box what it can't", async () => {
  auth.perms = ["supervise"];
  api.post.mockResolvedValueOnce({});
  const counted = show(s());
  const box = screen.getByLabelText("النقدية المعدودة"), save = screen.getByRole("button", { name: "تسجيل العدّ" });
  fireEvent.click(save);
  expect(screen.getByRole("alert").textContent).toContain("لو فاضي اكتب 0");
  fireEvent.change(box, { target: { value: "10,9,0" } });
  fireEvent.click(save);
  expect(screen.getByRole("alert").textContent).toContain(UNREAD);
  expect(api.post).not.toHaveBeenCalled();
  fireEvent.change(box, { target: { value: "1090,5" } });
  expect(screen.getByText("عجز 9.50 ج.م")).toBeTruthy();
  fireEvent.click(save);
  await waitFor(() => expect(counted).toHaveBeenCalledOnce());
  expect(api.post).toHaveBeenCalledWith("/shifts/s/count", { closing_balance: "1090.5" });
});

it("says who counted it later, and nothing of a shift counted when it closed", () => {
  show(s({ closing_balance: "1090", counted_at: "2026-12-28T10:00:00Z", counted_by_name: "منى" }));
  expect(document.body.textContent).toContain("وعدّها منى لاحقًا");
  cleanup();
  show(s({ closing_balance: "1100" }));
  expect(document.body.textContent).not.toContain("من غير عدّ");
});
