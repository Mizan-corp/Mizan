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
const EFFECT = { shortage: "100.00", corrected_before: false, over: "0.00", pays_back: "100.00", left: false, unsure: false, refusal: null };
const answers = (effect: Partial<typeof EFFECT> | { refusal: string } = {}) =>
  calls.get.mockImplementation((url: string) => Promise.resolve(url.endsWith("/never-taken") ? { ...EFFECT, ...effect } : WAYS));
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

  it("says what is corrected when the money was never taken, and asks for no safe", async () => {
    answers();
    mount();
    fireEvent.click(screen.getByLabelText("الفلوس ما اتاخدتش أصلًا"));
    expect(await screen.findByText("100.00 ج.م ترجع على حساب العميل، ويرجع للكاشير 100.00 ج.م في أول مرتب لسه ما اتعتمدش. أرقام الوردية المقفولة ما بتتغيرش.")).toBeTruthy();
    expect(screen.queryByLabelText("طلعت منين؟ *")).toBeNull();
    expect((button("إلغاء الدفعة") as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("السبب *"), { target: { value: "اتسجلت مرتين" } });
    fireEvent.click(button("إلغاء الدفعة")!);
    await waitFor(() => expect(calls.post).toHaveBeenCalledWith("/customers/payments/p1/reverse", { reason: "اتسجلت مرتين", never_taken: true }));
    await waitFor(() => expect(done).toHaveBeenCalled());
  });

  it("names what the cashier really gets back, and says nothing of him when it is nothing", async () => {
    answers({ pays_back: "40.00" });
    mount();
    fireEvent.click(screen.getByLabelText("الفلوس ما اتاخدتش أصلًا"));
    expect(await screen.findByText(/ويرجع للكاشير 40\.00 ج\.م في أول مرتب/)).toBeTruthy();
    cleanup();
    answers({ pays_back: "0.00" });
    mount();
    fireEvent.click(screen.getByLabelText("الفلوس ما اتاخدتش أصلًا"));
    expect(await screen.findByText("100.00 ج.م ترجع على حساب العميل. أرقام الوردية المقفولة ما بتتغيرش.")).toBeTruthy();
    expect(document.body.textContent).not.toContain("للكاشير");
  });

  it("warns, with both numbers, when the shortage was smaller than the payment", async () => {
    answers({ shortage: "5.00", over: "95.00", pays_back: "5.00" });
    mount();
    fireEvent.click(screen.getByLabelText("الفلوس ما اتاخدتش أصلًا"));
    expect((await screen.findByRole("status")).textContent).toBe("عجز الوردية كان 5.00 ج.م بس. لو كمّلت، 95.00 ج.م هيتسجّلوا فلوس زيادة في الدرج.");
    expect(button("إلغاء الدفعة")).toBeTruthy();
    cleanup();
    answers({ shortage: "5.00", over: "95.00", corrected_before: true });
    mount();
    fireEvent.click(screen.getByLabelText("الفلوس ما اتاخدتش أصلًا"));
    expect((await screen.findByRole("status")).textContent).toContain("الباقي من عجز الوردية 5.00 ج.م بس.");
  });

  it("says a deduction is put right in payroll when it can't tell which is this shift's", async () => {
    answers({ shortage: "60.00", over: "40.00", pays_back: "0.00", unsure: true });
    mount();
    fireEvent.click(screen.getByLabelText("الفلوس ما اتاخدتش أصلًا"));
    expect(await screen.findByText("مش واضح أنهي خصم في المرتبات بتاع الوردية دي، فالكاشير مش هيرجعله حاجة لوحدها. راجع خصوماته، ولو العجز ده اتخصم منه، سجّله مكافأة بـ 60.00 ج.م.")).toBeTruthy();
    expect(screen.getByText("100.00 ج.م ترجع على حساب العميل. أرقام الوردية المقفولة ما بتتغيرش.")).toBeTruthy();
    expect(button("إلغاء الدفعة")).toBeTruthy();
  });

  it("records what a cashier who left is owed as a draft, and goes straight to it", async () => {
    answers({ pays_back: "80.00", left: true });
    calls.post.mockResolvedValue({ id: "r1", expense_id: "e9" });
    mount();
    fireEvent.click(screen.getByLabelText("الفلوس ما اتاخدتش أصلًا"));
    expect(await screen.findByText("الكاشير ساب الشغل. الـ 80.00 ج.م اللي ليه هتتسجّل مصروف مسودة باسمه، ولما تسلّمهاله اعتمد المصروف من الخزنة اللي طلعت منها.")).toBeTruthy();
    expect(document.body.textContent).not.toContain("مرتب");
    fireEvent.change(screen.getByLabelText("السبب *"), { target: { value: "اتسجلت مرتين" } });
    fireEvent.click(button("إلغاء الدفعة")!);
    const to = await screen.findByRole("link", { name: "افتح المصروف" });
    expect(to.getAttribute("href")).toMatch(/\/finance\?expense=e9$/);
    expect(screen.getByRole("status").textContent).toContain("80.00 ج.م");
    expect(button("إلغاء الدفعة")).toBeNull();
    expect(done).not.toHaveBeenCalled();
    fireEvent.click(button("رجوع")!);
    expect(done).toHaveBeenCalled();
  });

  it("shows why it can't be, with its way out, and writes nothing", async () => {
    answers({ refusal: "الوردية دي اتقفلت من غير ما حد يعدّ درجها. سجّل العدّ من شاشة الورديات، وبعدها الغي الدفعة من هنا." });
    mount();
    fireEvent.click(screen.getByLabelText("الفلوس ما اتاخدتش أصلًا"));
    expect((await screen.findByRole("status")).textContent).toContain("سجّل العدّ من شاشة الورديات");
    expect(screen.queryByLabelText("السبب *")).toBeNull();
    expect(button("إلغاء الدفعة")).toBeNull();
    fireEvent.submit(screen.getByRole("status").closest("form")!);
    fireEvent.click(screen.getByLabelText("الفلوس رجعت للعميل"));
    expect(await screen.findByLabelText("طلعت منين؟ *")).toBeTruthy();
    expect(calls.post).not.toHaveBeenCalled();
  });

  it("sends who approves at the counter to who has the finance permission", () => {
    auth.perms = ["supervise"];
    mount();
    fireEvent.click(screen.getByLabelText("الفلوس رجعت للعميل"));
    expect(screen.getByRole("status").textContent).toContain("صلاحية المالية");
    expect(button("سجّل رجوع الفلوس")).toBeNull();
    fireEvent.click(screen.getByLabelText("الفلوس ما اتاخدتش أصلًا"));
    expect(screen.getByRole("status").textContent).toContain("صلاحية المالية");
    expect(button("إلغاء الدفعة")).toBeNull();
    expect(calls.get).not.toHaveBeenCalled();
  });

  it("is in English in English mode", async () => {
    const ways = { ...WAYS, safes: [{ id: "s1", name: "Main", balance: "900.00" }], drawers: [{ id: "d1", branch: "Maadi", cashier: "Sara", cash: "150.00" }] };
    const from = "لو كانت من عميل تاني، اختار «الفلوس رجعت للعميل» من خزنة، وبعدها سجّلها على حساب العميل الصح في نفس الخزنة.";
    useI18nStore.getState().setLocale("en");
    for (const effect of [{ over: "95.00" }, { over: "95.00", corrected_before: true }, { pays_back: "0" }, { left: true }, { pays_back: "0", unsure: true },
      ...[`الوردية دي اتقفلت من غير عجز، يعني الفلوس كانت في الدرج. ${from}`, `عجز الوردية دي اتصحّح كله بدفعة قبل دي، يعني الفلوس دي كانت في الدرج. ${from}`,
        "الوردية دي اتقفلت من غير ما حد يعدّ درجها. سجّل العدّ من شاشة الورديات، وبعدها الغي الدفعة من هنا.",
        "دي ورديتك إنت، وإلغاء الدفعة دي هيقلّل العجز اللي عليك. خلّي صاحب المحل أو حد تاني معاه صلاحية المالية يعملها من هنا."].map((refusal) => ({ refusal }))]) {
      answers(effect);
      mount();
      fireEvent.click(screen.getByLabelText("The money was never taken"));
      expect((await screen.findAllByText(/shift/, { selector: "p" })).length).toBeGreaterThan(0);
      await waitFor(() => expect(screen.queryByRole("status") ?? button("Cancel the payment")).toBeTruthy());
      expect(arabicShown()).toEqual([]);
      cleanup();
    }
    calls.get.mockReset();
    calls.get.mockResolvedValue(ways);
    mount();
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
