// @vitest-environment jsdom
// Undoing a customer's payment once the shift that took it is closed: what happened to the money is asked, and only one answer writes.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";

const calls = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
const auth = vi.hoisted(() => ({ perms: ["finance"] }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: calls }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: (s: unknown) => unknown) => pick({ can: (p: string) => auth.perms.includes(p), user: { is_manager: false } }) }));
vi.mock("@/lib/sound", () => ({ sound: new Proxy({}, { get: () => () => {} }) }));

import { ReversePaymentDialog, type PaymentLine } from "../components/ReversePaymentDialog";

const LINE: PaymentLine = { id: "p1", credit: 100, method: "cash", in_drawer: true, shift_closed: true };
const WAYS = { strict: true, safes: [{ id: "s1", name: "الخزنة", balance: "900.00" }, { id: "s2", name: "الصغيرة", balance: "40.00" }],
  drawers: [{ id: "d1", branch: "المعادي", cashier: "سارة", cash: "150.00" }] };
const done = vi.fn(), close = vi.fn();
const mount = (line: Partial<PaymentLine> = {}) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ToastProvider><ReversePaymentDialog line={{ ...LINE, ...line }} onClose={close} onDone={done} /></ToastProvider></MemoryRouter>
  </QueryClientProvider>);
const button = (name: string) => screen.queryByRole("button", { name });

beforeEach(() => {
  auth.perms = ["finance"];
  useI18nStore.getState().setLocale("ar");
  calls.get.mockResolvedValue(WAYS);
  calls.post.mockResolvedValue({});
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("a payment whose shift is closed", () => {
  it("asks first, then records what was given back, from the safe or the open drawer chosen", async () => {
    mount();
    expect(button("سجّل رجوع الفلوس")).toBeNull();
    expect(screen.queryByLabelText("السبب *")).toBeNull();
    fireEvent.click(screen.getByLabelText("الفلوس رجعت للعميل"));
    const from = await screen.findByLabelText<HTMLSelectElement>("طلعت منين؟ *");
    await within(from).findByRole("option", { name: "المعادي · سارة: 150.00 ج.م" });
    expect(within(from).getByRole<HTMLOptionElement>("option", { name: "الصغيرة: 40.00 ج.م، مش كفاية" }).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("السبب *"), { target: { value: "رجّع المقدم" } });
    expect((button("سجّل رجوع الفلوس") as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(from, { target: { value: "drawer:d1" } });
    fireEvent.click(button("سجّل رجوع الفلوس")!);
    await waitFor(() => expect(calls.post).toHaveBeenCalledWith("/customers/payments/p1/reverse", { reason: "رجّع المقدم", shift_id: "d1" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
  });

  it("lets a safe go below zero only where the shop allows it", async () => {
    calls.get.mockResolvedValue({ ...WAYS, strict: false });
    mount();
    fireEvent.click(screen.getByLabelText("الفلوس رجعت للعميل"));
    expect((await screen.findByRole<HTMLOptionElement>("option", { name: "الصغيرة: 40.00 ج.م" })).disabled).toBe(false);
    fireEvent.change(screen.getByLabelText("طلعت منين؟ *"), { target: { value: "safe:s2" } });
    fireEvent.change(screen.getByLabelText("السبب *"), { target: { value: "رجّع المقدم" } });
    fireEvent.click(button("سجّل رجوع الفلوس")!);
    await waitFor(() => expect(calls.post).toHaveBeenCalledWith("/customers/payments/p1/reverse", { reason: "رجّع المقدم", safe_id: "s2" }));
  });

  it("says what it can't do yet when the money was never taken, and writes nothing", async () => {
    mount();
    fireEvent.click(screen.getByLabelText("الفلوس ما اتاخدتش أصلًا"));
    expect(screen.getByRole("status").textContent).toContain("ميزان لسه ما بيعملش ده");
    expect(screen.queryByLabelText("السبب *")).toBeNull();
    fireEvent.submit(screen.getByRole("status").closest("form")!);
    fireEvent.click(button("رجوع")!);
    expect(close).toHaveBeenCalled();
    expect(calls.post).not.toHaveBeenCalled();
  });

  it("sends who approves at the counter to who has the finance permission", () => {
    auth.perms = ["supervise"];
    mount();
    fireEvent.click(screen.getByLabelText("الفلوس رجعت للعميل"));
    expect(screen.getByRole("status").textContent).toContain("صلاحية المالية");
    expect(button("سجّل رجوع الفلوس")).toBeNull();
    expect(calls.get).not.toHaveBeenCalled();
  });

  it("is in English in English mode", async () => {
    calls.get.mockResolvedValue({ ...WAYS, safes: [{ id: "s1", name: "Main", balance: "900.00" }], drawers: [{ id: "d1", branch: "Maadi", cashier: "Sara", cash: "150.00" }] });
    useI18nStore.getState().setLocale("en");
    mount();
    fireEvent.click(screen.getByLabelText("The money was never taken"));
    expect(arabicShown()).toEqual([]);
    fireEvent.click(screen.getByLabelText("The money was given back to the customer"));
    await screen.findByRole("option", { name: /Maadi/ });
    expect(arabicShown()).toEqual([]);
  });
});

it("asks nothing about a wallet's: it goes back out of the wallet", async () => {
  mount({ method: "wallet" });
  expect(screen.queryByRole("radio")).toBeNull();
  fireEvent.change(screen.getByLabelText("السبب *"), { target: { value: "العميل الغلط" } });
  fireEvent.click(button("إلغاء الدفعة")!);
  await waitFor(() => expect(calls.post).toHaveBeenCalledWith("/customers/payments/p1/reverse", { reason: "العميل الغلط" }));
});
