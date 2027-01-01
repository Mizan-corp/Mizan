// @vitest-environment jsdom
// The message under «للعميل» is the one true of the ticket on the screen: each press that changes its money, its price, its
// stage or what the customer is told brings the message again, and WhatsApp can't be opened with the words before it.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const shop = vi.hoisted(() => ({ api: {} as Record<string, unknown> }));
vi.mock("@app/lib/samples", () => ({ useIsSample: () => () => false }));
vi.mock("@app/lib/documents", () => ({ printDocument: vi.fn() }));
vi.mock("@app/lib/saleSync", () => ({ shiftHere: async () => ({ id: "sh1" }) }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "b1", warehouses: [{ id: "b1", name: "الفرع" }] }) }));
vi.mock("@/stores/auth", () => ({ useAuth: (sel: (s: object) => unknown) => sel({ user: { id: "me" }, can: () => true }) }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get: async (path: string) => (path === "/customers/known" ? { customers: [] } : []) } }));
vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), createRepairsClient: () => shop.api }));

import { useI18nStore } from "@/i18n";
import TicketPage from "./TicketPage";

const AT = "2026-12-31T10:00:00+00:00";
const PRICE = { id: "p1", amount: "1400.00", currency: "EGP", purpose: "repair", inspection: null, note: null, state: "approved", set_by: "وائل", set_at: AT, answered_via: "phone", answered_by: "وائل", answered_at: AT };
const PART = { id: "x1", product_id: "s1", name: "شاشة", name_en: null, unit: "قطعة", qty: "1", list_price: "500.00", price: "500.00", total: "500.00" };
const STAGES = [["received", "open"], ["ready", "active"], ["delivered", "done"]].map(([id, kind]) => ({ id, name: id, name_en: null, kind, hidden: false }));

/** The ticket as the server has it, and the message it writes for it. */
let db: { price: typeof PRICE; paid: { id: string; amount: number; method: string }[]; parts: (typeof PART)[]; stage: string; note: string | null; invoice: boolean; at: number };
const sum = () => db.paid.reduce((s, p) => s + p.amount, 0);
const words = () => `${db.stage} ${db.price.state} ${db.price.amount} دفعت ${sum()} قطع ${db.parts.map((p) => p.price).join()} ${db.note ?? ""} ${db.invoice ? "بفاتورة" : ""}`.trim();
/** The message that fits: an asked price is theirs to approve. */
const fits = () => (db.price.state === "asked" ? `موافق؟ ${words()}` : words());
const item = () => ({
  id: "t1", tracking_code: "MNT-1", customer_name: "منى سالم", customer_phone: "01012345678", device_label: "iPhone 13", fault: "شاشة", stage: db.stage, step_key: db.stage, step: 1,
  public_note: db.note, internal_note: null, extra: {}, cancelled: false, created_at: AT, updated_at: `${AT}#${db.at}`, price: db.price,
  moves: db.stage === "delivered" ? [] : [{ id: "delivered", how: "forward" }],
});
const bill = () => ({
  parts: db.parts, parts_total: "0.00", labour: "900.00", inspection: null, over_by: null, branch_id: "b1", adds: true, bills: true, can_change: !db.invoice, can_bill: !db.invoice, agreed_inspection: null,
  invoice: db.invoice ? { id: "i1", number: "INV-1", at: AT, total: db.price.amount, paid: db.price.amount, returned: "0.00" } : null, takes_deposit: !db.invoice,
  held: { total: sum().toFixed(2), left: (Number(db.price.amount) - sum()).toFixed(2), over: null,
    payments: db.paid.map((p) => ({ ...p, amount: p.amount.toFixed(2), left: p.amount.toFixed(2), paid_on: p.method === "before" ? "2026-12-20" : null, place: null, safe_id: null, at: AT, by: "منى", by_id: "me" })) },
});
const messages = vi.fn();
const ready = () => ({
  whatsapp: "201012345678", lang: "ar", suggested: db.price.state === "asked" ? "repair.price" : `repair.${db.stage}`, consent: null,
  items: [...(db.price.state === "asked" ? [{ id: "repair.price", name: "موافقته على السعر", name_en: "Price", text: fits(), text_en: "" }] : []), { id: `repair.${db.stage}`, name: "الجهاز جاهز", name_en: "Ready", text: words(), text_en: words() }, { id: "repair.general", name: "رسالة عامة", name_en: "General", text: `عامة ${words()}`, text_en: "" }],
});
const press = (change: () => void, answer: () => unknown) => async () => { change(); db.at++; return answer(); };
const paying = (change: () => void) => press(change, () => ({ payment_id: "h9", bill: bill() }));

beforeEach(() => {
  db = { price: PRICE, paid: [{ id: "h1", amount: 150, method: "cash" }], parts: [PART], stage: "ready", note: null, invoice: false, at: 0 };
  messages.mockImplementation(async () => ready());
  shop.api = {
    get: async () => ({ item: item(), stages: STAGES, fields: [], prices: [db.price], has_bill: true, label_from: [] }),
    bill: async () => bill(), messages, messageOpened: async () => ({ ok: true }), history: async () => ({ items: [] }),
    takeDeposit: paying(() => db.paid.push({ id: "h2", amount: 400, method: "cash" })),
    correctDeposit: paying(() => { db.paid = [{ id: "h3", amount: 250, method: "cash" }]; }),
    giveBack: press(() => { db.paid = []; }, bill),
    correctBefore: paying(() => { db.paid = []; }),
    lowerPart: press(() => { db.parts = [{ ...PART, price: "450.00" }]; }, bill),
    writeBefore: paying(() => db.paid.push({ id: "h4", amount: 250, method: "before" })),
    removePart: press(() => { db.parts = []; }, bill),
    setPrice: press(() => { db.price = { ...PRICE, id: "p2", amount: "1600.00", state: "asked" }; }, () => ({ ok: true, item: item() })),
    answerPrice: press(() => { db.price = { ...PRICE, state: "declined" }; }, () => ({ ok: true, item: item() })),
    setStage: press(() => { db.stage = "delivered"; db.note = "شكراً"; }, () => ({ ok: true, item: item() })),
    invoice: press(() => { db.invoice = true; db.stage = "delivered"; }, () => ({ item: item(), bill: bill(), payments: [], already_recorded: false })),
  };
});
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

const open = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/repairs/tickets/t1"]}><Routes><Route path="/repairs/tickets/:ticketId" element={<TicketPage />} /></Routes></MemoryRouter>
  </QueryClientProvider>);
const link = () => screen.queryByRole("link", { name: "افتح واتساب", hidden: true });
const sends = () => new URL(link()!.getAttribute("href")!).searchParams.get("text");
const dialog = async () => within(await screen.findByRole("dialog"));
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const menu = async (of: string, name: string) => { click(`إجراءات ${of}`); fireEvent.click(await screen.findByRole("menuitem", { name })); };
const take = async () => {
  click("استلم مقدم");
  const d = await dialog();
  type("المبلغ", "400");
  fireEvent.click(d.getByRole("button", { name: "استلم 400 ج.م" }));
};

const PRESSES: [string, () => Promise<unknown>][] = [
  ["money taken before the invoice", take],
  ["money taken, put right", async () => {
    await menu("150 ج.م", "صحّح المبلغ أو طريقة الدفع");
    const d = await dialog();
    type("المبلغ", "250"); type("السبب", "غلطة");
    fireEvent.click(d.getByRole("button", { name: "احفظ التصحيح" }));
  }],
  ["money given back", async () => {
    click("رجّع فلوس للعميل");
    const d = await dialog();
    type("المبلغ", "150"); type("السبب", "غيّر رأيه");
    fireEvent.click(d.getByRole("button", { name: "رجّع 150 ج.م" }));
  }],
  ["money written as paid before Mizan", async () => {
    click("مدفوع قبل ميزان");
    const d = await dialog();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText("المبلغ"))); // a frame later: it would take it from the calendar
    type("المبلغ", "250");
    fireEvent.click(screen.getByLabelText("اتدفعت يوم"));
    await screen.findByRole("grid");
    fireEvent.keyDown(document.activeElement!, { key: "Enter" });
    fireEvent.click(document.activeElement!);
    await waitFor(() => expect(screen.queryByRole("grid")).toBeNull());
    fireEvent.click(d.getByRole("button", { name: "اكتب 250 ج.م" }));
  }],
  ["a part taken off", () => menu("شاشة", "شيلها ورجّعها المخزون")],
  ["a part's price lowered", async () => {
    await menu("شاشة", "قلّل السعر");
    const d = await dialog();
    fireEvent.change(d.getByRole("textbox"), { target: { value: "450" } });
    fireEvent.submit(d.getByRole("textbox").closest("form")!);
  }],
  ["another price", async () => {
    click("غيّر السعر");
    await dialog();
    type("المبلغ", "1600");
    click("احفظ السعر");
  }],
  ["another stage", async () => {
    click("تغيير المرحلة");
    const d = await dialog();
    fireEvent.click(d.getByRole("radio", { name: /delivered/ }));
    fireEvent.submit(d.getByRole("radio", { name: /delivered/ }).closest("form")!);
  }],
  ["the invoice and the handover in one press", async () => {
    click("اعمل الفاتورة");
    fireEvent.click((await dialog()).getByRole("button", { name: "اعمل الفاتورة" }));
  }],
];

describe("the message for the customer", () => {
  it.each(PRESSES)("is written again after %s", async (_, change) => {
    open();
    await waitFor(() => expect(link() && sends()).toBe(fits()));
    const before = words();
    await change();
    await waitFor(() => expect(words()).not.toBe(before));
    await waitFor(() => expect(link() && sends()).toBe(fits()));
    expect(screen.getByLabelText("الرسالة").textContent).toBe(fits());
  }, 30_000);

  it("is written again after money from before Mizan is taken off", async () => {
    db.paid = [{ id: "h1", amount: 150, method: "before" }];
    open();
    await waitFor(() => expect(link() && sends()).toBe(fits()));
    await menu("150 ج.م", "صحّح المبلغ أو اليوم");
    const d = await dialog();
    type("السبب", "ماكانش دافع");
    fireEvent.click(d.getByRole("button", { name: "شيلها، ماكانش دافع" }));
    await waitFor(() => expect(db.paid).toEqual([]));
    await waitFor(() => expect(link() && sends()).toBe(fits()));
  }, 30_000);

  it("is written again after the customer's answer to the price", async () => {
    db.price = { ...PRICE, state: "asked" };
    open();
    await waitFor(() => expect(link() && sends()).toBe(fits()));
    click("العميل رفض");
    fireEvent.click((await dialog()).getByRole("radio", { name: "بالتليفون أو واتساب" }));
    click(/^سجّل رفضه/);
    await waitFor(() => expect(db.price.state).toBe("declined"));
    await waitFor(() => expect(link() && sends()).toBe(fits()));
  }, 30_000);

  it("can't be sent from the press until the new one is here, nor when that can't be had", async () => {
    open();
    await waitFor(() => expect(link()).toBeTruthy());
    let arrive!: () => void;
    messages.mockImplementationOnce(() => new Promise((done) => { arrive = () => done(ready()); }));
    await take();
    await screen.findByText("استلمت 400 ج.م.");
    expect(link()).toBeNull();
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "افتح واتساب", hidden: true }).disabled).toBe(true);
    await act(async () => arrive());
    await waitFor(() => expect(link() && sends()).toBe(fits()));

    messages.mockRejectedValueOnce(new Error("offline"));
    await menu("شاشة", "شيلها ورجّعها المخزون");
    await screen.findByText("مقدرناش نجهّز الرسايل.");
    expect(link()).toBeNull();
    expect(screen.queryByLabelText("الرسالة")).toBeNull(); // the old words aren't there to be read out either
    click("جرّب تاني");
    await waitFor(() => expect(link() && sends()).toBe(fits()));
  }, 30_000);

  it("is never the one that was asked for before the last press, however late it comes", async () => {
    open();
    await waitFor(() => expect(link()).toBeTruthy());
    let late!: () => void;
    messages.mockImplementationOnce(() => { const old = ready(); return new Promise((done) => { late = () => done(old); }); });
    await take();
    await screen.findByText("استلمت 400 ج.م.");
    await menu("شاشة", "شيلها ورجّعها المخزون");
    await waitFor(() => expect(link() && sends()).toBe(fits()));
    await act(async () => late());
    expect(sends()).toBe(words());
  }, 30_000);

  it("stays the one they chose, with the new amounts, until another one fits", async () => {
    open();
    await waitFor(() => expect(link()).toBeTruthy());
    click("تغيير");
    click("رسالة عامة");
    expect(sends()).toBe(`عامة ${words()}`);
    await take();
    await waitFor(() => expect(sum()).toBe(550));
    await waitFor(() => expect(link() && sends()).toBe(`عامة ${words()}`));
    // A new price is theirs to approve: that is the message now.
    click("غيّر السعر");
    await dialog();
    type("المبلغ", "1600");
    click("احفظ السعر");
    await waitFor(() => expect(db.price.state).toBe("asked"));
    await waitFor(() => expect(link() && sends()).toBe(fits()));
  }, 30_000);

  it("says while it waits that it is being written again, in English too", async () => {
    useI18nStore.setState({ locale: "en" });
    open();
    await waitFor(() => expect(screen.queryByRole("link", { name: "Open WhatsApp" })).toBeTruthy());
    messages.mockImplementationOnce(() => new Promise(() => {}));
    fireEvent.click(screen.getByRole("button", { name: /^Actions for شاشة/ }));
    fireEvent.click(await screen.findByRole("menuitem", { name: /^Take it off/ }));
    expect(await screen.findByText("Something changed. Writing the message again…")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Open WhatsApp", hidden: true })).toBeNull();
  }, 30_000);
});
