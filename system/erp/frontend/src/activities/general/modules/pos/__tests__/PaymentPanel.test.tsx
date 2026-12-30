// @vitest-environment jsdom
// The payment panel, whoever's bill it is: what it hands to `save`, and what it does when something goes wrong.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { type ComponentProps, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const world = vi.hoisted(() => ({ shift: { data: { id: "s" }, isPending: false, isError: false } as Record<string, unknown>, must: false, buyerFrom: null as string | null, wallets: [] as Record<string, unknown>[], banks: [] as Record<string, unknown>[] | null }));
const sent = vi.hoisted(() => ({ post: vi.fn() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api: { post: sent.post } }));
vi.mock("@app/lib/connection", () => ({
  REMEMBERED: {}, useConnection: (pick: (s: { reachable: boolean }) => unknown) => pick({ reachable: true }), isReachable: () => true, deviceKey: (k: string) => k,
  remembered: async (path: string) => (path === "/wallets" ? world.wallets : path === "/safes" ? world.banks ?? Promise.reject(new Error("off"))
    : [{ id: "m", name: "مكتبة أحمد", phone: "0100 555 0177", balance: "50.00", credit_limit: "500.00" }, { id: "n", name: "نهى", phone: null, balance: "-20.00", credit_limit: null }]),
}));
vi.mock("../api", () => ({ useCurrentShift: () => world.shift, useDiscountLimit: () => "50", usePosSettings: () => ({ requireActiveShift: world.must, buyerDetailsFrom: world.buyerFrom }) }));

import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import { AnswerLost } from "../answerLost";
import type { Discount } from "../lib";
import { D } from "@/lib/format";
import { type PayBill, PaymentPanel, type Payment, type Saved } from "../components/PaymentPanel";
import type { Choice } from "../paying";

const bill = (over: Partial<PayBill> = {}): PayBill => ({
  key: "k", warehouseId: "w", total: "270.00", lines: [{ id: "1", name: "شاي", qty: "6", amount: "270.00", off: "0" }], ...over });
const save = vi.fn<(p: Payment) => Promise<Saved>>();
const onSaved = vi.fn();
const show = (b: PayBill, more: Partial<ComponentProps<typeof PaymentPanel>> = {}) => {
  const q = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const at = (x: PayBill) => <QueryClientProvider client={q}><PaymentPanel bill={x} save={save} onSaved={onSaved} {...more} /></QueryClientProvider>;
  const view = render(at(b));
  return { again: (x: PayBill) => view.rerender(at(x)) };
};
const press = async (name: string | RegExp, role = "button") => { const el = await screen.findByRole(role, { name }); await act(async () => { fireEvent.click(el); }); };
const received = () => screen.getByLabelText("استلمت") as HTMLInputElement;
const type = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });
const confirm = () => screen.getByRole("button", { name: /^(تم الدفع|سجّل على الحساب|التحويل وصل|اختار العميل)/ }) as HTMLButtonElement;

const MISR = { id: "k", name: "بنك مصر", safe_type: "bank" }, CIB = { id: "c", name: "CIB", safe_type: "bank" };
beforeEach(() => { world.banks = [{ id: "s1", name: "الخزنة", safe_type: "permanent" }, MISR]; world.wallets = [{ id: "v", name: "فودافون" }, { id: "i", name: "إنستاباي" }]; world.shift = { data: { id: "s" }, isPending: false, isError: false }; world.must = false; world.buyerFrom = null; save.mockResolvedValue({ id: "x", number: "INV-1" }); });
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("cash", () => {
  it("one press for the exact amount; F2 does the same", async () => {
    show(bill());
    await press(/^تم الدفع/);
    expect(save).toHaveBeenCalledWith({ parts: [{ method: "cash", amount: "270.00" }], onAccount: "0.00", rounding: "0.00", customerId: null });
    expect(onSaved).toHaveBeenCalledWith({ id: "x", number: "INV-1" }, expect.anything());
    await act(async () => { fireEvent.keyDown(window, { key: "F2" }); });
    expect(save).toHaveBeenCalledTimes(2);
  });

  it("300 for 270: the change, in notes, and what was handed over goes along; Arabic digits too", async () => {
    show(bill());
    type(received(), "٣٠٠");
    expect(document.body.textContent).toContain("الباقي للعميل30.00");
    expect(document.body.textContent).toContain("20 + 10");
    await press(/^تم الدفع/);
    expect(save.mock.calls[0][0].parts).toEqual([{ method: "cash", amount: "270.00", received: "300.00" }]);
  });

  it.each([["ar", "كاش", "تم الدفع"], ["ar", "بنك", "التحويل وصل"], ["en", "Cash", "Paid"], ["en", "Bank", "Transfer arrived"]] as const)(
    "an answer that never came asks for the button by its own name: %s, %s", async (locale, way, name) => {
      useI18nStore.setState({ locale });
      save.mockRejectedValueOnce(new AnswerLost());
      show(bill());
      await press(way, "radio");
      const button = await screen.findByRole("button", { name: new RegExp(`^${name}`) });
      await act(async () => { fireEvent.click(button); });
      const [, said] = (await screen.findByText(locale === "ar" ? /النت قطع/ : /connection dropped/)).textContent!.match(/[«“](.+)[»”]/)!;
      expect(button.querySelector("span")!.textContent).toBe(said);
      await press(locale === "ar" ? "آجل" : "Credit", "radio"); // another button: it isn't asked for by that name any more
      expect(screen.queryByText(new RegExp(`[«“]${said}[»”]`))).toBeNull();
      useI18nStore.setState({ locale: "ar" });
    });

  it("the ready amounts give their place to the keypad while the amount is typed on it", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener: () => {}, removeEventListener: () => {} }));  // a touch screen
    Element.prototype.scrollIntoView ??= () => {};
    show(bill());
    expect(screen.getByRole("button", { name: "بالظبط" })).toBeTruthy();
    act(() => received().focus());
    expect(screen.queryByRole("button", { name: "بالظبط" })).toBeNull();
    await press("3"); await press("0"); await press("0");
    expect(document.body.textContent).toContain("الباقي للعميل30.00");
    vi.unstubAllGlobals();
  });

  it("less than the bill can't be confirmed, by hand or by key", async () => {
    show(bill());
    type(received(), "200");
    expect(confirm().disabled).toBe(true);
    await act(async () => { fireEvent.keyDown(window, { key: "F2" }); });
    expect(save).not.toHaveBeenCalled();
  });
});

describe("credit", () => {
  it("asks whose account, says what he will owe, and nothing is paid", async () => {
    show(bill());
    await press(/آجل/, "radio");
    type(screen.getByLabelText("اسم العميل أو رقمه"), "احمد");
    expect(screen.queryByText("نهى")).toBeNull();
    await press(/مكتبة أحمد.*عليه 50\.00/);
    expect(document.body.textContent).toContain("هيبقى عليه320.00");
    await press(/^سجّل على الحساب/);
    expect(save).toHaveBeenCalledWith({ parts: [], onAccount: "270.00", rounding: "0.00", customerId: "m" });
  });

  it("going back without choosing keeps the bill waiting for him, and money of his says «ليه»", async () => {
    show(bill());
    await press(/آجل/, "radio");
    type(await screen.findByLabelText("اسم العميل أو رقمه"), "5550177");
    await screen.findByText("مكتبة أحمد");
    await press("ارجع");
    await press(/^اختار العميل/);
    expect(save).not.toHaveBeenCalled();
    await press(/نهى.*ليه 20\.00/);
    expect(document.body.textContent).toContain("ليه من قبل20.00");
  });

  it("over his limit: says by how much, and waits", async () => {
    show(bill({ total: "480.00", customer: { id: "m", name: "مكتبة أحمد", balance: "50.00", credit_limit: "500.00" } }));
    await press(/آجل/, "radio");
    expect(screen.getByRole("alert").textContent).toContain("30.00");
    expect(confirm().disabled).toBe(true);
  });

  it("what was handed over stays paid, and the rest goes on his account", async () => {
    show(bill({ customer: { id: "m", name: "مكتبة أحمد", balance: "50.00" } }));
    type(received(), "200");
    await press("سجّل الباقي آجل");
    await press(/^تم الدفع/);
    expect(save.mock.calls[0][0]).toMatchObject({ parts: [{ method: "cash", amount: "200.00", received: "200.00" }], onAccount: "70.00", customerId: "m" });
  });
});

it("closed and opened again, it is paid the way that was chosen: never cash because it was closed", async () => {
  const heard = vi.fn();
  const at = (start: Choice | null) => (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PaymentPanel bill={bill()} save={save} onSaved={onSaved} start={start} onChoice={heard} /></QueryClientProvider>
  );
  const first = render(at(null));
  type(await screen.findByLabelText("استلمت"), "100");
  await press("سجّل الباقي آجل");
  const chosen = heard.mock.lastCall![0] as Choice;
  expect(chosen).toMatchObject({ way: "split", split: { cash: "100" }, rest: true });
  first.unmount();
  render(at(chosen));
  await press(/^اختار العميل/); await press(/مكتبة أحمد/);
  await press(/^(تم الدفع|سجّل على الحساب)/);
  expect(save).toHaveBeenCalledWith(expect.objectContaining({ onAccount: "170.00", customerId: "m" }));
});

it("split: a way pressed by its name gives way to what is typed after it, and to the next one pressed", async () => {
  show(bill());
  await press("قسّم الدفع");
  await press("كاش");
  const box = (name: string) => screen.getByLabelText<HTMLInputElement>(name, { selector: "input" }).value;
  expect(box("كاش")).toBe("270.00");
  type(screen.getByLabelText("فودافون"), "100");
  expect(box("كاش")).toBe("170.00");
  type(screen.getByLabelText("فودافون"), "270");
  expect([box("كاش"), screen.queryByText("الباقي للعميل")]).toEqual(["", null]);
  type(screen.getByLabelText("فودافون"), "");
  await press("بنك مصر");
  expect([box("كاش"), box("بنك مصر")]).toEqual(["", "270.00"]);
  await press("كاش");
  type(screen.getByLabelText("كاش", { selector: "input" }), "300"); // now it is what he was handed
  expect(screen.getByText("الباقي للعميل").parentElement!.textContent).toContain("30");
  type(screen.getByLabelText("فودافون"), "20");
  await press(/^تم الدفع/);
  expect(save.mock.calls[0][0].parts).toEqual([{ method: "cash", amount: "250.00", received: "300.00" }, { method: "wallet", amount: "20.00", wallet_id: "v" }]);
});

it("split: pressing a way's name takes what the others leave", async () => {
  show(bill());
  await press("قسّم الدفع");
  type(await screen.findByLabelText("فودافون"), "100");
  expect(confirm().disabled).toBe(true);
  await press("كاش");
  await press(/^تم الدفع/);
  expect(save.mock.calls[0][0].parts).toEqual([{ method: "cash", amount: "170.00", received: "170.00" }, { method: "wallet", amount: "100.00", wallet_id: "v" }]);
});

describe("a share of a bill, held before there is one", () => {
  it("in cash, by wallet or bank: nothing on account, nobody asked for, and it has no invoice number", async () => {
    world.buyerFrom = "200";
    save.mockResolvedValue({ taken: true, id: "h" });
    show(bill({ customer: { id: "m", name: "مكتبة أحمد", phone: null, balance: "50.00", credit_limit: null } }), { held: true });
    expect(screen.getAllByRole("radio").map((r) => r.textContent)).toEqual(["كاش", "محفظة", "بنك"]);
    expect(screen.queryByText("مكتبة أحمد")).toBeNull();
    await act(async () => { fireEvent.keyDown(window, { key: "F3" }); });
    expect(screen.getByRole("radio", { name: "كاش" }).getAttribute("aria-checked")).toBe("true");
    type(received(), "300");
    expect(document.body.textContent).toContain("الباقي للعميل30.00");
    await act(async () => { fireEvent.keyDown(window, { key: "F2" }); });
    expect(save.mock.calls[0][0]).toMatchObject({ parts: [{ method: "cash", amount: "270.00", received: "300.00" }], onAccount: "0.00", rounding: "0.00" });
    expect(save.mock.calls[0][0]).not.toHaveProperty("buyer");
    expect(onSaved).toHaveBeenCalledWith({ taken: true, id: "h" }, expect.anything());
  });

  it("short by piastres is short, and nothing is offered for what is missing", async () => {
    show(bill({ discount: null, setDiscount: vi.fn() }), { held: true });
    type(received(), "269.50");
    expect(document.body.textContent).toContain("لسه ناقص0.50");
    expect(confirm().disabled).toBe(true);
    type(received(), "200");
    expect(document.body.textContent).toContain("لسه ناقص70.00");
    for (const name of ["سجّل الباقي آجل", "اعمل الفرق خصم"]) expect(screen.queryByRole("button", { name })).toBeNull();
  });

  it("in two ways at once, by those the server holds", async () => {
    show(bill(), { held: true });
    await press("قسّم الدفع");
    expect(await screen.findByLabelText("فودافون")).toBeTruthy();
    expect(screen.queryByLabelText("شيك")).toBeNull();
    expect(screen.queryByRole("button", { name: "سجّل الباقي آجل" })).toBeNull();
    type(screen.getByLabelText("فودافون"), "100");
    await press("كاش"); await press(/^تم الدفع/);
    expect(save.mock.calls[0][0]).toMatchObject({ parts: [{ method: "cash", amount: "170.00" }, { method: "wallet", amount: "100.00", wallet_id: "v" }], onAccount: "0.00", rounding: "0.00" });
  });

  it("by bank in a shop with two accounts: it waits for the one it went into, and names it", async () => {
    world.banks = [MISR, CIB];
    show(bill(), { held: true });
    await press("بنك", "radio");
    await screen.findByRole("radio", { name: "CIB" });
    expect(confirm().disabled).toBe(true);
    await press("CIB", "radio");
    await press(/^التحويل وصل/);
    expect(save.mock.calls[0][0].parts).toEqual([{ method: "bank", amount: "270.00", safe_id: "c" }]);
  });
});

it("the last share of a bill: the buyer is asked for by the whole invoice, and only what is left is paid", async () => {
  world.buyerFrom = "50000";
  show(bill({ invoiceTotal: "60000.00" }));
  await press(/^تم الدفع/);
  expect(save).not.toHaveBeenCalled();
  expect(document.body.textContent).toContain("60,000.00");
  await press("هكمّلها بعدين");
  expect(save.mock.calls[0][0].parts).toEqual([{ method: "cash", amount: "270.00" }]);
});

describe("a wallet", () => {
  it("offers the branch's and the company's; the only one is already chosen", async () => {
    const [of, other] = [{ warehouse_id: "w", branch: "مدينة نصر" }, { warehouse_id: "w2", branch: "المعادي" }];
    world.wallets = [{ id: "c", name: "الشركة", warehouse_id: null }, { id: "a", name: "المعادي", ...other }, { id: "b", name: "مدينة نصر", ...of }];
    show(bill());
    await press("محفظة", "radio");
    expect((await screen.findAllByRole("radio", { name: /الشركة|المعادي|مدينة نصر/ })).map((r) => r.textContent)).toEqual(["مدينة نصر", "الشركة"]);
    cleanup();
    world.wallets = [{ id: "a", name: "المعادي", ...other }, { id: "b", name: "مدينة نصر", ...of }];
    show(bill());
    await press("محفظة", "radio");
    await press(/^التحويل وصل/);
    expect(save.mock.calls[0][0].parts).toEqual([{ method: "wallet", amount: "270.00", wallet_id: "b" }]);
    cleanup();
    world.wallets = [{ id: "a", name: "المعادي", ...other }];
    show(bill());
    await press("محفظة", "radio");
    expect(await screen.findByText(/^مفيش محفظة لسه تدخل فيها الفلوس/)).toBeTruthy();
    expect(confirm().disabled).toBe(true);
  });
});

describe("when something goes wrong", () => {
  it("a refusal shows its message and keeps what was typed; one press at a time", async () => {
    let refuse: (e: Error) => void = () => undefined;
    save.mockImplementationOnce(() => new Promise((_, no) => { refuse = no; }));
    show(bill());
    type(received(), "300");
    await press(/^تم الدفع/);
    await act(async () => { fireEvent.keyDown(window, { key: "F2" }); });
    expect(save).toHaveBeenCalledTimes(1);
    await act(async () => refuse(new Error("المخزون غير كافي")));
    expect(document.body.textContent).toContain("المخزون غير كافي");
    expect(received().value).toBe("300");
    expect(onSaved).not.toHaveBeenCalled();
    await press(/^تم الدفع/);
    expect(onSaved).toHaveBeenCalledTimes(1);
  });

  it("the bill grows on another device: says from what to what, and waits until it is seen", async () => {
    const { again } = show(bill());
    again(bill({ total: "330.00" }));
    expect(screen.getByRole("alert").textContent).toContain("المطلوب كان 270.00 ج.م وبقى 330.00 ج.م.");
    expect(confirm().disabled).toBe(true);
    await press("تمام");
    await press(/^تم الدفع/);
    expect(save.mock.calls[0][0].parts[0].amount).toBe("330.00");
  });

  it("the gap as a discount: a refusal keeps what was typed; once taken, its new total isn't news, and it can be undone", async () => {
    const asked = vi.fn();
    function Table() {
      const [discount, setDiscount] = useState<Discount | null>(null);
      const q = useState(() => new QueryClient())[0];
      return (
        <QueryClientProvider client={q}><PaymentPanel save={save} onSaved={onSaved} bill={bill({
          discount, total: D("270").minus(discount?.value ?? 0).toFixed(2),
          setDiscount: async (d) => { await Promise.resolve(); if (asked.mock.calls.length === 0) { asked(); throw new Error("الفاتورة اتقفلت على جهاز تاني"); } setDiscount(d); },
        })} /></QueryClientProvider>);
    }
    render(<Table />);
    type(received(), "250");
    await press("اعمل الفرق خصم");
    expect(document.body.textContent).toContain("الفاتورة اتقفلت على جهاز تاني");
    expect(received().value).toBe("250");
    await press("اعمل الفرق خصم");
    expect(document.body.textContent).toContain("نزّلنا الفرق 20.00 ج.م من الفاتورة.");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(confirm().disabled).toBe(false);
    await press("رجّعه");
    expect(document.body.textContent).toContain("لسه ناقص20.00");
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("no shift: cash is off and the rest goes on; required, nothing does; not known isn't closed", async () => {
    world.shift = { data: null, isPending: false, isError: false };
    show(bill());
    expect((screen.getByRole("radio", { name: "كاش" }) as HTMLButtonElement).disabled).toBe(true);
    await press("فودافون", "radio");
    expect(confirm().disabled).toBe(false);
    cleanup();
    world.must = true;
    show(bill());
    await press("بنك", "radio");
    expect(confirm().disabled).toBe(true);
    expect(document.body.textContent).toContain("الوردية مقفولة");
    cleanup();
    world.shift = { data: undefined, isPending: false, isError: true, refetch: vi.fn() };
    show(bill());
    expect(document.body.textContent).toContain("مقدرناش نتأكد إن الوردية مفتوحة");
    expect(document.body.textContent).not.toContain("الوردية مقفولة");
    await waitFor(() => expect(confirm()).toBeTruthy());
  });
});

describe("who bought it, when the tax authority asks", () => {
  const ID = "29001011234567", id = () => screen.getByLabelText("الرقم القومي") as HTMLInputElement, name = () => screen.getByLabelText("الاسم زي البطاقة") as HTMLInputElement;
  const asked = () => screen.queryByLabelText("الرقم القومي") !== null;
  const buyer = () => save.mock.calls.at(-1)?.[0].buyer;

  it("not under the limit, nor in a shop it asks nothing of; at the limit, by its own figure", async () => {
    show(bill({ total: "150000.00" }));
    await press(/^تم الدفع/);
    expect(save).toHaveBeenCalledTimes(1);
    cleanup(); world.buyerFrom = "150000.00";
    const { again } = show(bill({ total: "149999.99" }));
    await press(/^تم الدفع/);
    expect(save).toHaveBeenCalledTimes(2);
    again(bill({ total: "150000.00" })); await press("تمام"); // the new total, seen
    await press(/^تم الدفع/);
    expect(asked()).toBe(true);
    expect(document.body.textContent).toContain("من 150,000 ج.م وطالع");
    expect(save).toHaveBeenCalledTimes(2);
  });

  it("starts with the customer's name; Arabic digits; it goes with the sale", async () => {
    world.buyerFrom = "200";
    show(bill({ customer: { id: "m", name: "مكتبة أحمد", balance: "0" } }));
    await press(/^تم الدفع/);
    expect(name().value).toBe("مكتبة أحمد");
    type(name(), "أحمد سمير "); type(id(), "٢٩٠٠١٠١ ١٢٣٤٥٦٧");
    expect(id().value).toBe(ID);
    await press(/^سجّل البيعة/);
    expect(buyer()).toEqual({ name: "أحمد سمير", national_id: ID });
  });

  it("a wrong number is said, and stays; «later» charges with nothing", async () => {
    world.buyerFrom = "200";
    show(bill());
    await press(/^تم الدفع/);
    type(id(), "1234");
    expect(document.body.textContent).toContain("الرقم القومي أوله 2 أو 3.");
    type(id(), "2900101123456");
    expect(document.body.textContent).toContain("13 من 14");
    await act(async () => { fireEvent.submit(id().form!); });
    expect(document.body.textContent).toContain("الرقم القومي 14 رقم، والمكتوب 13.");
    expect([save.mock.calls.length, id().value]).toEqual([0, "2900101123456"]);
    await press("هكمّلها بعدين");
    expect(save).toHaveBeenCalledTimes(1);
    expect(save.mock.calls[0][0]).not.toHaveProperty("buyer");
  });

  it("«تم الدفع» pressed twice doesn't skip it", async () => {
    world.buyerFrom = "200";
    show(bill());
    await press(/^تم الدفع/); await press(/^سجّل البيعة/);
    expect(save).not.toHaveBeenCalled();
    expect(document.body.textContent).toContain("اكتب الاسم أو الرقم، أو اختار «هكمّلها بعدين».");
  });

  it("only one of the two is fine", async () => {
    world.buyerFrom = "200";
    show(bill());
    await press(/^تم الدفع/);
    type(id(), ID);
    await press(/^سجّل البيعة/);
    expect(buyer()).toEqual({ name: null, national_id: ID });
  });

  it("a sale that fails comes back to the payment, and what was typed is still there", async () => {
    world.buyerFrom = "200";
    save.mockRejectedValueOnce(new Error("المخزون مش كفاية"));
    show(bill());
    await press(/^تم الدفع/); type(id(), ID); await press(/^سجّل البيعة/);
    expect(asked()).toBe(false);
    expect(document.body.textContent).toContain("المخزون مش كفاية");
    await press(/^تم الدفع/);
    expect(id().value).toBe(ID);
    await press(/^سجّل البيعة/);
    expect(save).toHaveBeenCalledTimes(2);
    await press(/^تم الدفع/); // the next bill in the same panel
    expect(id().value).toBe("");
  });

  it("the total falls under the limit: no longer asked", async () => {
    world.buyerFrom = "200";
    const { again } = show(bill());
    await press(/^تم الدفع/);
    again(bill({ total: "150.00" })); await press("تمام");
    expect(asked()).toBe(false);
    await press(/^تم الدفع/);
    expect(save.mock.calls[0][0]).not.toHaveProperty("buyer");
  });
});

describe("the bank account a transfer or a cheque goes into", () => {
  const parts = () => save.mock.calls[0][0].parts;
  const user = (permissions: string[], all_branches = true) => useAuth.setState({ token: "t", user: { id: "u", permissions, all_branches }, tenant: { id: "t" } } as never);

  it("the only one is chosen, and said", async () => {
    show(bill());
    await press("بنك", "radio");
    await screen.findByText("هتدخل «بنك مصر»، مش الدرج.");
    await press(/^التحويل وصل/);
    expect(parts()).toEqual([{ method: "bank", amount: "270.00", safe_id: "k" }]);
  });

  it("of several, it waits for one; another branch's isn't among them", async () => {
    world.banks = [MISR, CIB, { ...CIB, id: "z", name: "بنك فرع تاني", warehouse_id: "w2" }];
    show(bill());
    await press("بنك", "radio");
    await screen.findByRole("radio", { name: "CIB" });
    expect([confirm().disabled, screen.queryByRole("radio", { name: "بنك فرع تاني" })]).toEqual([true, null]);
    await press("CIB", "radio");
    await press(/^التحويل وصل/);
    expect(parts()).toEqual([{ method: "bank", amount: "270.00", safe_id: "c" }]);
  });

  it("none, and he runs the money: he adds one by its name and goes on", async () => {
    user(["pos", "finance"]);
    world.banks = [];
    sent.post.mockImplementation(async (_: string, body: object) => { world.banks = [{ ...body, id: "new" }]; });
    show(bill());
    await press("بنك", "radio");
    await screen.findByText("مفيش حساب بنكي لسه تدخل فيه الفلوس.");
    expect(confirm().disabled).toBe(true);
    await press("ضيفه وكمّل");
    expect([screen.getByRole("alert").textContent, sent.post.mock.calls.length]).toEqual(["اكتب اسم الحساب.", 0]);
    type(screen.getByLabelText("اسم الحساب البنكي"), " بنك مصر ");
    await press("ضيفه وكمّل");
    expect(sent.post).toHaveBeenCalledWith("/safes", { name: "بنك مصر", warehouse_id: null, safe_type: "bank" });
    await screen.findByText("هتدخل «بنك مصر»، مش الدرج.");
    await press(/^التحويل وصل/);
    expect(parts()).toEqual([{ method: "bank", amount: "270.00", safe_id: "new" }]);
  });

  it("no wallet either: he adds it the same way", async () => {
    user(["pos", "finance"]);
    world.wallets = [];
    sent.post.mockImplementation(async (_: string, body: object) => { world.wallets = [{ ...body, id: "new" }]; });
    show(bill());
    await press("محفظة", "radio");
    type(await screen.findByLabelText("اسم المحفظة"), "فودافون كاش");
    await press("ضيفها وكمّل");
    expect(sent.post).toHaveBeenCalledWith("/wallets", { name: "فودافون كاش", warehouse_id: null, type: "mobile" });
    await press(/^التحويل وصل/);
    expect(parts()).toEqual([{ method: "wallet", amount: "270.00", wallet_id: "new" }]);
  });

  it("none, and he works in one branch: the account is that branch's; refused, it says why and keeps the name", async () => {
    user(["pos", "finance"], false);
    world.banks = [];
    sent.post.mockRejectedValueOnce(new Error("فيه خزنة بالاسم ده"));
    show(bill());
    await press("بنك", "radio");
    type(await screen.findByLabelText("اسم الحساب البنكي"), "CIB");
    await press("ضيفه وكمّل");
    expect(sent.post).toHaveBeenCalledWith("/safes", { name: "CIB", warehouse_id: "w", safe_type: "bank" });
    expect(screen.getByRole("alert").textContent).toBe("فيه خزنة بالاسم ده");
    expect((screen.getByLabelText("اسم الحساب البنكي") as HTMLInputElement).value).toBe("CIB");
  });

  it("none, and he doesn't run the money: he is told who to ask, and cash goes on", async () => {
    user(["pos"]);
    world.banks = [];
    show(bill());
    await press("بنك", "radio");
    await screen.findByText(/اطلب من المدير يضيف حساب بنكي/);
    expect([confirm().disabled, screen.queryByLabelText("اسم الحساب البنكي")]).toEqual([true, null]);
    await press("كاش", "radio");
    expect(confirm().disabled).toBe(false);
    await press("قسّم الدفع");
    expect([screen.queryByLabelText("شيك", { selector: "input" }), screen.queryByLabelText("بنك", { selector: "input" })]).toEqual([null, null]);
    expect(screen.getByText(/اطلب من المدير يضيف حساب بنكي/)).toBeTruthy();
  });

  it("split over two accounts and a cheque: each says its own, and the cheque counts from today", async () => {
    world.banks = [MISR, CIB];
    show(bill());
    await press("قسّم الدفع");
    type(await screen.findByLabelText("بنك مصر", { selector: "input" }), "100");
    type(screen.getByLabelText("CIB", { selector: "input" }), "100");
    type(screen.getByLabelText("شيك", { selector: "input" }), "70");
    expect(confirm().disabled).toBe(true);
    await press("CIB", "radio");
    screen.getByText("الشيك محسوب في «CIB» من النهارده، ومحدش صرفه لسه.");
    await press(/^تم الدفع/);
    expect(parts()).toEqual([{ method: "bank", amount: "100.00", safe_id: "k" }, { method: "bank", amount: "100.00", safe_id: "c" }, { method: "cheque", amount: "70.00", safe_id: "c" }]);
  });

  it("not known on this device: the sale isn't stopped, and the server finds the account", async () => {
    world.banks = null;
    show(bill());
    await press("بنك", "radio");
    await screen.findByText("الفلوس تدخل حساب البنك، مش الدرج.");
    await press(/^التحويل وصل/);
    expect(parts()).toEqual([{ method: "bank", amount: "270.00" }]);
  });
});
