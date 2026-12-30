// @vitest-environment jsdom
// Closing a shift that leaves less than was counted asks where the rest went, and closes without an answer too.
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api }));
vi.mock("../components/SavedSales", () => ({ UnsentNotice: () => null, useUnsentSales: () => ({ sends: true, unsent: [], later: [], refused: [] }) }));
vi.mock("../components/TillAway", () => ({ TillAway: () => null, useTillAway: () => null }));

import { renderWithQuery } from "@app/testing/renderWithQuery";
import { CloseShiftModal, type Shift, type ShiftSummary } from "../components/ShiftDialogs";
import { RestLine } from "../components/RestOfDrawer";

const PEOPLE = { approvers: [{ id: "m", full_name: "أحمد" }], receivers: [], safes: [{ id: "s1", name: "الخزنة" }], takers: [{ id: "m", full_name: "أحمد" }] };
const SHIFT = { id: "sh", warehouse_id: "w", cashier_id: "u", status: "open", initial_amount: "0" } as Shift;
const SUMMARY = { expected_balance: "90", payment_breakdown: [], wallet_tx_breakdown: [] } as unknown as ShiftSummary;
const sent = () => api.post.mock.calls.at(-1)?.[1];
const type = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const close = () => fireEvent.click(screen.getByRole("button", { name: "إغلاق الوردية" }));

beforeEach(() => {
  api.get.mockResolvedValue(PEOPLE);
  api.post.mockResolvedValue({ variance: 0 });
  renderWithQuery(<CloseShiftModal shift={SHIFT} summary={SUMMARY} onClose={vi.fn()} />);
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("isn't asked while all of it stays, and is as soon as less is left", async () => {
  type(/النقدية المعدودة/, "90");
  expect(screen.queryByRole("group", { name: "الباقي راح فين؟" })).toBeNull();
  type(/يُترك في الدرج/, "20");
  expect(screen.getByText("عدّيت 90.00 وهتسيب 20.00. الـ 70.00 راحت فين؟")).toBeTruthy();
  fireEvent.click(await screen.findByRole("radio", { name: /الخزنة/ }));
  close();
  await waitFor(() => expect(sent()).toMatchObject({ closing_balance: "90", next_day_drawer: "20", rest: { to: "safe", id: "s1" } }));
});

it("closes with no answer, after saying that it will be written", async () => {
  type(/النقدية المعدودة/, "90");
  type(/يُترك في الدرج/, "0");
  expect(screen.getByText(/ممكن تقفل من غير ما تختار/)).toBeTruthy();
  await screen.findByRole("radio", { name: /أحمد/ });
  expect(screen.getAllByRole("radio").filter((r) => (r as HTMLInputElement).checked)).toHaveLength(0);
  close();
  await waitFor(() => expect(sent()).toMatchObject({ rest: null }));
});

it("with a manager and one safe that safe is chosen, and another answer can take its place", async () => {
  type(/النقدية المعدودة/, "90");
  type(/يُترك في الدرج/, "0");
  fireEvent.click(screen.getByRole("checkbox"));
  await waitFor(() => expect((screen.getByRole("radio", { name: /الخزنة/ }) as HTMLInputElement).checked).toBe(true));
  fireEvent.click(screen.getByRole("radio", { name: "لسه في الدرج" }));
  type(/^المدير المعتمِد/, "m");
  type(/^كلمة سر المدير/, "secret");
  close();
  await waitFor(() => expect(sent()).toMatchObject({ manager_id: "m", rest: { to: "drawer" } }));
});

it("with a manager, no answer means it is with him, and the window says so", async () => {
  cleanup();
  api.get.mockResolvedValue({ ...PEOPLE, safes: [...PEOPLE.safes, { id: "s2", name: "خزنة المكتب" }] });
  renderWithQuery(<CloseShiftModal shift={SHIFT} summary={SUMMARY} onClose={vi.fn()} />);
  type(/النقدية المعدودة/, "90");
  type(/يُترك في الدرج/, "0");
  expect(screen.getByText(/ما اتقالش راحت فين/)).toBeTruthy();
  fireEvent.click(screen.getByRole("checkbox"));
  expect(await screen.findByText(/إنها مع المدير اللي اعتمد/)).toBeTruthy();
  expect(screen.queryByText(/ما اتقالش راحت فين/)).toBeNull();
});

it("a closed shift says it, and one closed before it was asked says nothing", () => {
  cleanup();
  const { container } = renderWithQuery(<><RestLine rest={null} /><RestLine rest={{ left: "20", amount: "70", to: null, name: null }} /></>);
  expect(container.querySelectorAll("p")).toHaveLength(1);
  expect(container.textContent).toContain("اتساب في الدرج 20.00 ج.م والباقي 70.00 ج.م ما اتقالش راح فين");
});
