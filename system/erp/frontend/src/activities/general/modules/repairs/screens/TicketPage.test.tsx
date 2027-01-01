// @vitest-environment jsdom
// One repair ticket's page: what it shows of the ticket, in both languages; who may move or cancel it;
// and a ticket that isn't there.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";

const state = vi.hoisted(() => ({ manage: true, price: true, setPrice: vi.fn(), services: vi.fn(), answerPrice: vi.fn(), get: vi.fn(), bill: vi.fn(), correctCustomer: vi.fn(), history: vi.fn(), setStage: vi.fn(), cancel: vi.fn(), messages: vi.fn(), messageOpened: vi.fn(), print: vi.fn() }));
vi.mock("@app/lib/samples", () => ({ useIsSample: () => (id: string) => id === "sample" }));
vi.mock("@app/lib/documents", () => ({ printDocument: state.print }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "b1", warehouses: [] }) }));
vi.mock("@/stores/auth", () => ({
  useAuth: (sel: (s: { can: (p: string) => boolean }) => unknown) => sel({ can: (p) => (p === "repairs:manage" ? state.manage : p === "repairs:price" ? state.price : true) }),
}));
vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), createRepairsClient: () => state }));

import { SiteApiError } from "@app/platform/site/studio/sitePages";
import { useI18nStore } from "@/i18n";
import { getUILang } from "@app/platform/site/studio/uiStrings";
import { RepairsError } from "../api";
import TicketPage from "./TicketPage";

const EGYPT = { cc: "20", trunk: "0", length: 10, starts: ["10", "11", "12", "15"], wrong: { ar: "اكتب رقم التليفون كامل، زي 01012345678.", en: "Enter the whole phone number, like 01012345678." } };
const ITEM = {
  id: "t1", tracking_code: "MNT-7K3Q9X2M", customer_name: "Sara Ali", customer_phone: "01001234567", device_label: "Lenovo IdeaPad 3",
  fault: "Broken screen", stage: "waiting_parts", step: 2, step_key: "waiting_parts", public_note: "The screen arrives Sunday", internal_note: "Ordered",
  extra: { brand: "Lenovo", accessories: ["charger"] }, moves: [{ id: "repairing", how: "forward" }, { id: "cancelled", how: "cancel" }],
  cancelled: false, created_at: "2026-12-20T09:00:00+00:00", updated_at: "2026-12-21T09:00:00+00:00",
};
const stage = (id: string, name: string, name_en: string, kind: string) => ({ id, name, name_en, kind, hidden: false });
const DETAIL = {
  item: ITEM, label_from: [],
  stages: [stage("received", "تم الاستلام", "Received", "open"), stage("waiting_parts", "بانتظار قطع غيار", "Waiting for parts", "waiting"),
    stage("repairing", "جارٍ الإصلاح", "Repairing", "active"), stage("cancelled", "ملغي", "Cancelled", "cancelled")],
  fields: [{ key: "brand", label: "الماركة", label_en: "Brand", type: "text" },
    { key: "accessories", label: "المستلم", label_en: "Received with it", type: "multi_choice", options: [{ value: "charger", label: "شاحن", label_en: "Charger" }] }],
};
const MESSAGES = {
  whatsapp: "201001234567", lang: "en", suggested: "repair.update", consent: null,
  items: [{ id: "repair.update", name: "وصل لفين", name_en: "Where it is now", text: "دلوقتي: بانتظار قطع غيار", text_en: "Now: Waiting for parts" },
    { id: "repair.received", name: "استلمنا الجهاز", name_en: "We received it", text: "استلمنا جهازك", text_en: "We received your device" }, { id: "repair.general", name: "رسالة عامة", name_en: "General message", text: "بخصوص جهازك", text_en: "About your device" }],
};
const open = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/repairs/tickets/t1"]}>
      <Routes><Route path="/repairs/tickets/:ticketId" element={<TicketPage />} /></Routes>
    </MemoryRouter>
  </QueryClientProvider>);

beforeEach(() => {
  state.manage = true;
  state.price = true;
  state.get.mockResolvedValue(DETAIL);
  state.messages.mockResolvedValue(MESSAGES);
  state.services.mockResolvedValue({ items: [] });
  state.history.mockResolvedValue({ items: [{ from: "received", to: "waiting_parts", name: "x", name_en: null, public_note: null, internal_note: null, user_name: "Omar", at: ITEM.updated_at }] });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

describe("a repair ticket's page", () => {
  it("shows the ticket, its fields, notes and moves, all in English on an English screen", async () => {
    useI18nStore.setState({ locale: "en" }); // the Studio was last used in Arabic
    expect(getUILang()).toBe("ar");
    document.documentElement.lang = "en"; // the ERP sets both from its locale
    open();
    await screen.findByRole("heading", { name: "Lenovo IdeaPad 3" });
    expect(state.get).toHaveBeenCalledWith("t1");
    for (const text of ["MNT-7K3Q9X2M", "Sara Ali", "Broken screen", "The screen arrives Sunday", "Ordered", "Brand", "Lenovo", "Received with it", "Charger"]) {
      expect(screen.getAllByText(text).length, text).toBeGreaterThan(0);
    }
    await screen.findByText(/Omar/);
    await screen.findByText("Now: Waiting for parts");
    expect((document.body.textContent ?? "").replace("عربي", "").match(/[\u0600-\u06FF]+/g)).toBeNull();
  });

  it("moves it, and shows the new stage and its history again", async () => {
    const moved = { ...ITEM, stage: "repairing", updated_at: "2026-12-22T09:00:00+00:00" };
    state.setStage.mockResolvedValue({ ok: true, item: moved });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "تغيير المرحلة" }));
    state.get.mockResolvedValue({ ...DETAIL, item: moved });
    fireEvent.click(await screen.findByRole("radio", { name: "جارٍ الإصلاح" }));
    fireEvent.click(screen.getByRole("button", { name: "حفظ المرحلة" }));
    await waitFor(() => expect(state.setStage).toHaveBeenCalledWith("t1", { stage: "repairing", public_note: "The screen arrives Sunday", internal_note: "Ordered" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getAllByText("جارٍ الإصلاح").length).toBeGreaterThan(0);
  });

  it("says why a stage out of reach is, when it is pressed", async () => {
    const closed = [stage("ready", "جاهز للاستلام", "Ready for pickup", "active"), stage("delivered", "تم التسليم", "Delivered", "done")];
    const at = (id: string, moves: { id: string; how: string }[]) => state.get.mockResolvedValue({ ...DETAIL, item: { ...ITEM, stage: id, moves }, stages: [...DETAIL.stages, ...closed] });
    const press = async (label: string) => {
      fireEvent.click(await screen.findByRole("button", { name: "تغيير المرحلة" }));
      const choice = await screen.findByRole<HTMLInputElement>("radio", { name: label });
      expect(choice.disabled && choice.closest("label")?.dataset.off).toBe("true");
      fireEvent.click(screen.getByText(label, { selector: "label span" }));
      expect(choice.checked).toBe(false);
    };
    const shown = vi.fn();
    Element.prototype.scrollIntoView = shown; // jsdom has none
    at("delivered", [{ id: "ready", how: "back" }]);
    open();
    await press("جارٍ الإصلاح");
    fireEvent.click(screen.getByText("جارٍ الإصلاح", { selector: "label span" }));
    expect(shown.mock.contexts.map((e) => (e as Element).getAttribute("role"))).toEqual(["alert", "alert"]); // brought into view, each time
    expect((await screen.findByRole("alert")).textContent).toBe("من هنا تقدر ترجع لمرحلة «جاهز للاستلام» بس.");
    fireEvent.click(screen.getByRole("radio", { name: "جاهز للاستلام" }));
    expect(screen.queryByRole("alert")).toBeNull();
    cleanup();
    at("repairing", [{ id: "waiting_parts", how: "back" }, { id: "ready", how: "forward" }]);
    open();
    await press("تم الاستلام");
    expect((await screen.findByRole("alert")).textContent).toBe("من هنا تقدر ترجع لمرحلة «بانتظار قطع غيار» بس، أو تكمّل لقدام.");
  });

  it("asks before a device whose price was agreed goes with no invoice: the invoice, back, or why without it", async () => {
    const done = stage("delivered", "تم التسليم", "Delivered", "done");
    const ready = { ...ITEM, stage: "repairing", moves: [{ id: "delivered", how: "forward" }] };
    state.get.mockResolvedValue({ ...DETAIL, item: ready, stages: [...DETAIL.stages, done] });
    state.setStage.mockRejectedValue(new RepairsError(409, "ولسه مفيش فاتورة", "not_billed"));
    open();
    fireEvent.click(await screen.findByRole("button", { name: "تغيير المرحلة" }));
    fireEvent.click(await screen.findByRole("radio", { name: "تم التسليم" }));
    fireEvent.click(screen.getByRole("button", { name: "حفظ المرحلة" }));
    expect((await screen.findByRole("alert")).textContent).toBe("ولسه مفيش فاتورة");
    expect(screen.queryByRole("button", { name: "اعمل الفاتورة" })).toBeNull(); // nothing to make one of, in this shop
    fireEvent.click(screen.getByRole("button", { name: "رجوع" }));
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "تم التسليم" }).checked).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "حفظ المرحلة" }));
    state.setStage.mockResolvedValue({ ok: true, item: { ...ready, stage: "delivered" } });
    fireEvent.click(await screen.findByRole("button", { name: "كمّل من غير فاتورة" }));
    await screen.findByText("اكتب السبب عشان تكمّل من غير فاتورة.");
    fireEvent.change(screen.getByLabelText("ليه من غير فاتورة؟"), { target: { value: " دفع لصاحب المحل " } });
    fireEvent.click(screen.getByRole("button", { name: "كمّل من غير فاتورة" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(state.setStage.mock.calls.map((c) => c[1].unbilled_reason)).toEqual([undefined, undefined, "دفع لصاحب المحل"]);
  });

  it("asks why a repaired device with no price goes, and offers no invoice there is nothing to make of", async () => {
    const done = stage("delivered", "تم التسليم", "Delivered", "done");
    const ready = { ...ITEM, stage: "repairing", moves: [{ id: "delivered", how: "forward" }], returned: { id: "t0", tracking_code: "MNT-FIRST", covered: true } };
    state.get.mockResolvedValue({ ...DETAIL, item: ready, stages: [...DETAIL.stages, done] });
    state.setStage.mockRejectedValueOnce(new RepairsError(409, "من غير سعر متفق عليه ولا فاتورة", "not_priced")).mockResolvedValueOnce({ ok: true, item: { ...ready, stage: "delivered" } });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "تغيير المرحلة" }));
    fireEvent.click(await screen.findByRole("radio", { name: "تم التسليم" }));
    fireEvent.click(screen.getByRole("button", { name: "حفظ المرحلة" }));
    expect((await screen.findByRole("alert")).textContent).toBe("من غير سعر متفق عليه ولا فاتورة");
    expect(screen.queryByRole("button", { name: "اعمل الفاتورة" })).toBeNull();
    expect(screen.getByLabelText<HTMLTextAreaElement>("ليه من غير فاتورة؟").value).toMatch(/^ضمان .*MNT-FIRST/); // back under its warranty: that is why
    fireEvent.click(screen.getByRole("button", { name: "كمّل من غير فاتورة" }));
    await waitFor(() => expect(state.setStage.mock.calls.at(-1)![1].unbilled_reason).toMatch(/MNT-FIRST/));
  });

  it("has one button in the main colour, the next step, and follows it", async () => {
    const main = () => [...document.querySelectorAll('[class~="bg-primary"]')].filter((e) => /^(A|BUTTON)$/.test(e.tagName)).map((e) => e.textContent);
    const asked = { id: "p1", amount: "1850.00", currency: "EGP", note: null, state: "asked", set_at: ITEM.updated_at, set_by: "Omar", answered_at: null, answered_via: null, answered_by: null };
    open();
    await screen.findByRole("link", { name: "افتح واتساب" });
    expect(main()).toEqual(["حدد السعر"]);

    cleanup();
    state.get.mockResolvedValue({ ...DETAIL, item: { ...ITEM, price: asked }, prices: [asked], message_waiting: true });
    open();
    fireEvent.click(await screen.findByRole("link", { name: "افتح واتساب" }));
    await waitFor(() => expect(main()).toEqual(["العميل وافق"]));  // it was opened, so it no longer waits

    cleanup();
    const agreed = { ...asked, state: "approved", answered_via: "phone", answered_at: ITEM.updated_at };
    state.get.mockResolvedValue({ ...DETAIL, item: { ...ITEM, price: agreed }, prices: [agreed], message_waiting: false });
    open();
    await screen.findByRole("link", { name: "افتح واتساب" });
    expect(main()).toEqual(["تغيير المرحلة"]);
  });

  it("offers no change to a role that only reads tickets", async () => {
    state.manage = false;
    open();
    await screen.findByRole("heading", { name: "Lenovo IdeaPad 3" });
    expect(screen.queryByRole("button", { name: "تغيير المرحلة" })).toBeNull();
    expect(screen.queryByRole("button", { name: "إلغاء التذكرة" })).toBeNull();
  });

  it("says when there is no such ticket", async () => {
    state.get.mockRejectedValue(new SiteApiError(404, "التذكرة غير موجودة"));
    open();
    await screen.findByText("التذكرة مش موجودة");
  });

  it("writes the message that fits the stage, in the customer's language or the other, and prints the receipt in it", async () => {
    open();
    const href = async () => decodeURIComponent((await screen.findByRole("link", { name: "افتح واتساب" })).getAttribute("href") ?? "");
    expect(await href()).toBe("https://wa.me/201001234567?text=Now: Waiting for parts");
    fireEvent.click(screen.getByRole("button", { name: "تغيير" }));
    fireEvent.click(screen.getByRole("button", { name: "عربي" }));
    fireEvent.click(screen.getByRole("button", { name: "استلمنا الجهاز" }));
    expect(await href()).toBe("https://wa.me/201001234567?text=استلمنا جهازك");
    state.messageOpened.mockResolvedValue({ ok: true });
    fireEvent.click(screen.getByRole("link", { name: "افتح واتساب" }));
    expect(state.messageOpened).toHaveBeenCalledWith("t1", "repair.received", "ar");
    fireEvent.click(screen.getByRole("button", { name: "اطبع إيصال الاستلام" }));
    expect(state.print).toHaveBeenCalledWith("/repairs/tickets/t1/receipt", { lang: "ar" });
  });

  it("opens no chat and calls no one from a sample: its number may be somebody's", async () => {
    state.get.mockResolvedValue({ ...DETAIL, item: { ...ITEM, id: "sample" } });
    state.messages.mockResolvedValueOnce({ ...MESSAGES, whatsapp: null, sample: true });
    open();
    await screen.findByText("دي بيانات تجريبية، فمفيش رسالة بتتبعت منها.");
    expect(screen.getByText("(رقم تجريبي)")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "افتح واتساب" })).toBeNull();
    expect(document.querySelector('a[href^="tel:"]')).toBeNull();
    expect(screen.queryByText("موافق يوصله رسايل على واتساب.")).toBeNull();
    expect(screen.getByRole("button", { name: "اطبع إيصال الاستلام" })).toBeTruthy();
  });

  it("still prints without a WhatsApp number, or when the messages can't be fetched", async () => {
    state.messages.mockResolvedValueOnce({ ...MESSAGES, whatsapp: null });
    open();
    await screen.findByText(/مش رقم واتساب كامل/);
    expect(screen.queryByRole("link", { name: "افتح واتساب" })).toBeNull();
    cleanup();
    state.messages.mockRejectedValueOnce(new Error("x"));
    open();
    await screen.findByText(/مقدرناش نجهّز الرسايل/);
    fireEvent.click(screen.getByRole("button", { name: "اطبع إيصال الاستلام" }));
    expect(state.print).toHaveBeenCalledWith("/repairs/tickets/t1/receipt", { lang: undefined });
    fireEvent.click(screen.getByRole("button", { name: "جرّب تاني" }));
    await screen.findByRole("link", { name: "افتح واتساب" });
  });

  it("prints the handover receipt once the device is handed over, and the intake one for a cancelled ticket", async () => {
    const ended = { ...DETAIL, stages: [...DETAIL.stages, stage("delivered", "تم التسليم", "Delivered", "done")] };
    state.get.mockResolvedValue({ ...ended, item: { ...ITEM, stage: "delivered", step_key: "delivered", moves: [] } });
    open();
    await screen.findByRole("link", { name: "افتح واتساب" }); // the card is drawn again when the message comes
    fireEvent.click(screen.getByRole("button", { name: "اطبع إيصال التسليم" }));
    expect(state.print).toHaveBeenCalledWith("/repairs/tickets/t1/receipt", expect.anything());
    expect(screen.queryByRole("button", { name: "اطبع إيصال الاستلام" })).toBeNull();
    cleanup();
    state.get.mockResolvedValue({ ...ended, item: { ...ITEM, stage: "cancelled", step_key: "cancelled", cancelled: true, moves: [] } });
    open();
    await screen.findByRole("button", { name: "اطبع إيصال الاستلام" });
  });

  it("handed back unrepaired and never priced: says it cost nothing, and waits for no invoice", async () => {
    const stages = [...DETAIL.stages, stage("delivered", "تم التسليم", "Delivered", "done"), stage("returned_unrepaired", "تم التسليم دون إصلاح", "Returned unrepaired", "done")];
    const at = (key: string, more = {}) => ({ ...DETAIL, stages, has_bill: true, item: { ...ITEM, stage: key, step_key: key, moves: [], ...more } });
    const bill = { parts: [], parts_total: "0.00", labour: null, inspection: null, over_by: null, branch_id: null, adds: true, bills: true, can_change: false, can_bill: false, invoice: null };
    const free = "اتسلّم للعميل من غير تكلفة إصلاح.", unpriced = "لسه مفيش سعر للإصلاح.", later = "الفاتورة بتتعمل بعد ما تحدد السعر والعميل يوافق عليه.";
    state.get.mockResolvedValue(at("returned_unrepaired"));
    state.bill.mockResolvedValue(bill);
    open();
    await screen.findByText(free);
    await screen.findByText("مفيش قطع على التذكرة.");
    expect(screen.queryByText(unpriced) ?? screen.queryByText(later)).toBeNull();
    // Money was taken for it: nobody says it cost nothing.
    cleanup();
    const paid = { id: "h1", amount: "100.00", left: "100.00", method: "cash", place: null, safe_id: null, at: ITEM.updated_at, by: "Omar" };
    state.bill.mockResolvedValue({ ...bill, held: { total: "100.00", left: null, payments: [paid] } });
    open();
    await screen.findByText("مفيش قطع على التذكرة.");
    expect(screen.queryByText(free)).toBeNull();
    // Still in the shop: the price and the invoice are to come.
    cleanup();
    state.get.mockResolvedValue(at("repairing"));
    state.bill.mockResolvedValue(bill);
    open();
    await screen.findByText(later);
    expect(screen.getByText(unpriced)).toBeTruthy();
  });

  const ASKED = {
    id: "p1", amount: "1850.00", currency: "EGP", purpose: "repair", inspection: null, note: "Screen", state: "asked", set_by: "Omar", set_at: "2026-12-21T09:00:00+00:00",
    answered_via: null, answered_by: null, answered_at: null,
  };
  const withPrice = (...prices: object[]) => ({ ...DETAIL, item: { ...ITEM, price: prices[0] }, prices });

  it("gives the repair a price, typed as people type it", async () => {
    state.setPrice.mockResolvedValue({ ok: true, item: ITEM });
    open();
    await screen.findByText("لسه مفيش سعر للإصلاح.");
    fireEvent.click(screen.getByRole("button", { name: "حدد السعر" }));
    const save = screen.getByRole("button", { name: "احفظ السعر" });
    // The button is off, and the box says why.
    fireEvent.change(screen.getByLabelText("المبلغ"), { target: { value: "" } });
    expect(screen.getByText("اكتب المبلغ عشان تقدر تحفظ.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("المبلغ"), { target: { value: "0" } });
    expect(screen.getByText("اكتب رقم أكبر من صفر.")).toBeTruthy();
    expect((save as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("المبلغ"), { target: { value: "١٬٨٥٠٫٥" } });
    fireEvent.change(screen.getByLabelText(/بيشمل إيه/), { target: { value: " تغيير الشاشة " } });
    state.get.mockResolvedValue(withPrice(ASKED));
    fireEvent.click(save);
    await waitFor(() => expect(state.setPrice).toHaveBeenCalledWith("t1", { amount: "1850.5", purpose: "repair", inspection: null, note: "تغيير الشاشة", clear_public_note: true }));
    await screen.findByText("1,850 ج.م");
    expect(screen.getByText("مستني رد العميل")).toBeTruthy();
  });

  it("fills the price and what it covers from one of the shop's services, and sends which", async () => {
    state.setPrice.mockResolvedValue({ ok: true, item: ITEM });
    state.services.mockResolvedValue({ items: [
      { id: "s1", name: "تنضيف لابتوب", name_en: "Laptop cleaning", price: "80.00", price_from: true },
      { id: "s2", name: "تنزيل ويندوز", name_en: null, price: "150.00", price_from: false }] });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "حدد السعر" }));
    const cleaning = await screen.findByRole("button", { name: "تنضيف لابتوب · من 80 ج.م" });
    fireEvent.click(cleaning);
    expect(cleaning.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByLabelText<HTMLInputElement>("المبلغ").value).toBe("80");
    expect(screen.getByLabelText<HTMLInputElement>(/بيشمل إيه/).value).toBe("تنضيف لابتوب");
    // It costs more this time, and is still that service.
    fireEvent.change(screen.getByLabelText("المبلغ"), { target: { value: "120" } });
    fireEvent.click(screen.getByRole("button", { name: "احفظ السعر" }));
    await waitFor(() => expect(state.setPrice).toHaveBeenCalledWith("t1", expect.objectContaining({ amount: "120", note: "تنضيف لابتوب", offering_id: "s1" })));
    // For the inspection alone no service is offered.
    await waitFor(() => expect(screen.queryByRole("button", { name: "احفظ السعر" })).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "حدد السعر" }));
    fireEvent.click(await screen.findByRole("button", { name: "الكشف بس" }));
    expect(screen.queryByRole("button", { name: /تنضيف لابتوب/ })).toBeNull();
  });

  it("keeps the name of a service stopped since, until the price covers something else", async () => {
    state.setPrice.mockResolvedValue({ ok: true, item: ITEM });
    state.get.mockResolvedValue(withPrice({ ...ASKED, offering_id: "gone" }));
    for (const [note, sent] of [["Screen", "gone"], ["Battery", undefined]] as const) {
      open();
      fireEvent.click(await screen.findByRole("button", { name: "غيّر السعر" }));
      fireEvent.change(screen.getByLabelText("المبلغ"), { target: { value: "1900" } });
      fireEvent.change(screen.getByLabelText(/بيشمل إيه/), { target: { value: note } });
      fireEvent.click(screen.getByRole("button", { name: "احفظ السعر" }));
      await waitFor(() => expect(state.setPrice).toHaveBeenCalled());
      expect(state.setPrice.mock.lastCall![1].offering_id).toBe(sent);
      state.setPrice.mockClear();
      cleanup();
    }
  });

  it("takes a price for the inspection alone, and calls it that", async () => {
    state.setPrice.mockResolvedValue({ ok: true, item: ITEM });
    state.get.mockResolvedValue(withPrice({ ...ASKED, state: "declined" }));
    open();
    fireEvent.click(await screen.findByRole("button", { name: "غيّر السعر" }));
    expect(screen.getByRole("button", { name: "الإصلاح" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "الكشف بس" }));
    await screen.findByRole("heading", { name: "سعر الكشف" });
    fireEvent.change(screen.getByLabelText("المبلغ"), { target: { value: "100" } });
    fireEvent.change(screen.getByLabelText(/بيشمل إيه/), { target: { value: "" } });
    const priced = withPrice({ ...ASKED, id: "p2", amount: "100.00", purpose: "inspection", note: null }, { ...ASKED, state: "declined" });
    state.get.mockResolvedValue(priced);
    fireEvent.click(screen.getByRole("button", { name: "احفظ السعر" }));
    await waitFor(() => expect(state.setPrice).toHaveBeenCalledWith("t1", { amount: "100", purpose: "inspection", inspection: null, note: null, clear_public_note: true }));
    await screen.findByText("سعر الكشف بس");
    cleanup();
    useI18nStore.setState({ locale: "en" });
    document.documentElement.lang = "en";
    open();
    await screen.findByText("For the inspection only");
  });

  it("asks once whether an agreed inspection comes off the repair, and never assumes it", async () => {
    const inspected = { ...ASKED, id: "i1", amount: "100.00", purpose: "inspection", note: null, state: "approved" };
    state.setPrice.mockResolvedValue({ ok: true, item: ITEM });
    state.get.mockResolvedValue(withPrice(inspected));
    open();
    const change = async () => fireEvent.click(await screen.findByRole("button", { name: "غيّر السعر" }));
    const save = () => screen.getByRole<HTMLButtonElement>("button", { name: "احفظ السعر" });
    await change();
    expect(screen.queryByText(/هيتحسب إزاي/)).toBeNull(); // it is still the inspection's price
    fireEvent.click(screen.getByRole("button", { name: "الإصلاح" }));
    await screen.findByText("العميل وافق على كشف بـ 100 ج.م. هيتحسب إزاي؟");
    expect((screen.getByLabelText("المبلغ") as HTMLInputElement).value).toBe(""); // not the inspection's amount
    fireEvent.change(screen.getByLabelText("المبلغ"), { target: { value: "1850" } });
    expect(save().disabled).toBe(true);
    expect(screen.getByText("اختار عشان تقدر تحفظ.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "يتخصم من الإصلاح" }));
    await screen.findByText("العميل هيدفع 1,850 ج.م للإصلاح والكشف مع بعض.");
    fireEvent.click(screen.getByRole("button", { name: "يتدفع فوق الإصلاح" }));
    await screen.findByText("العميل هيدفع 1,950 ج.م للإصلاح والكشف مع بعض.");
    state.get.mockResolvedValue(withPrice({ ...ASKED, id: "p2", amount: "1950.00", inspection: "100.00" }, inspected));
    fireEvent.click(save());
    await waitFor(() => expect(state.setPrice).toHaveBeenCalledWith("t1", expect.objectContaining({ amount: "1850", purpose: "repair", inspection: { price_id: "i1", off: false } })));
    await screen.findByText("الإصلاح 1,850 ج.م والكشف 100 ج.م");
    // Answered on this ticket: another price for the repair keeps it, and it can still be changed.
    await change();
    expect((screen.getByLabelText("المبلغ") as HTMLInputElement).value).toBe("1850");
    expect(screen.getByRole("button", { name: "يتدفع فوق الإصلاح" }).getAttribute("aria-pressed")).toBe("true");
    expect(save().disabled).toBe(false);
  });

  it("says an inspection's invoice is made last, and what to do once it was made", async () => {
    const inspected = { ...ASKED, id: "i1", amount: "100.00", purpose: "inspection", note: null, state: "approved" };
    const bill = { parts: [], parts_total: "0.00", labour: "100.00", inspection: null, over_by: null, branch_id: null, adds: true, bills: true, can_change: true, can_bill: true, invoice: null };
    const LAST = "تقدر تستلم فلوس الكشف دلوقتي من غير فاتورة. فاتورته بتتعمل في الآخر.";
    state.get.mockResolvedValue({ ...withPrice(inspected), has_bill: true });
    state.bill.mockResolvedValue(bill);
    open();
    // A repair may still follow, so its invoice waits: the money is what is taken now (Deposits.test.tsx).
    await screen.findByText("فاتورة الكشف بتتعمل مع تسليم الجهاز، أو لما العميل يرفض الإصلاح.");
    expect(screen.queryByRole("button", { name: "اعمل الفاتورة" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "غيّر السعر" }));
    await screen.findByText(LAST);
    cleanup();

    state.bill.mockResolvedValue({ ...bill, can_bill: false, can_change: false, invoice: { id: "s9", number: "INV-9", total: "100.00", paid: "100.00", returned: "0.00", over_credit_limit: null, at: ITEM.updated_at } });
    open();
    const said = await screen.findByText(/الكشف اتعمله فاتورة\. رجّعها الأول عشان تحدد سعر الإصلاح/);
    expect(said.querySelector("a")!.getAttribute("href")).toMatch(/\/sales\?sale=s9$/);
    expect(said.textContent).toContain("INV-9");
    for (const name of ["غيّر السعر", "العميل رفض"]) expect(screen.queryByRole("button", { name })).toBeNull();
    cleanup();

    // A shop that makes no invoices isn't told about them.
    state.get.mockResolvedValue(withPrice(inspected));
    open();
    fireEvent.click(await screen.findByRole("button", { name: "غيّر السعر" }));
    await screen.findByRole("heading", { name: "سعر الكشف" });
    expect(screen.queryByText(LAST)).toBeNull();
  });

  it("writes down the answer to the exact price on the screen, and how it came", async () => {
    state.get.mockResolvedValue(withPrice(ASKED));
    state.answerPrice.mockResolvedValue({ ok: true, item: ITEM });
    open();
    fireEvent.click(await screen.findByRole("button", { name: "العميل وافق" }));
    fireEvent.click(await screen.findByRole("radio", { name: "بالتليفون أو واتساب" }));
    fireEvent.click(screen.getByRole("button", { name: "سجّل موافقته على 1,850 ج.م" }));
    await waitFor(() => expect(state.answerPrice).toHaveBeenCalledWith("t1", { price_id: "p1", answer: "approved", via: "phone" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("keeps the old amount in front of the clerk when the price changed, and shows the new one behind", async () => {
    state.get.mockResolvedValueOnce(withPrice(ASKED)).mockResolvedValue(withPrice({ ...ASKED, id: "p2", amount: "2400.00" }, ASKED));
    state.answerPrice.mockRejectedValue(new SiteApiError(409, "السعر اتغيّر من ساعة ما فتحت التذكرة."));
    open();
    fireEvent.click(await screen.findByRole("button", { name: "العميل وافق" }));
    fireEvent.click(await screen.findByRole("button", { name: "سجّل موافقته على 1,850 ج.م" }));
    await screen.findByText(/السعر اتغيّر من ساعة/);
    await screen.findByText("2,400 ج.م");
    expect(screen.getByRole("button", { name: "سجّل موافقته على 1,850 ج.م" })).toBeTruthy();
  });

  it("warns that a change drops the approval, and lists the earlier prices, all in English", async () => {
    useI18nStore.setState({ locale: "en" }); // the Studio was last used in Arabic
    expect(getUILang()).toBe("ar");
    document.documentElement.lang = "en";
    const approved = { ...ASKED, state: "approved", answered_via: "site", answered_at: "2026-12-22T09:00:00+00:00" };
    state.get.mockResolvedValue(withPrice(approved, { ...ASKED, id: "p0", amount: "2000.00" }));
    open();
    await screen.findByText(/Customer approved on the tracking page/);
    expect(screen.queryByRole("button", { name: "Customer approved" })).toBeNull();
    expect(screen.getByText("Earlier prices (1)")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Change the price" }));
    await screen.findByText(/that approval no longer counts/);
    await screen.findByText("Now: Waiting for parts");
    expect((document.body.textContent ?? "").replace("عربي", "").match(/[\u0600-\u06FF]+/g)).toBeNull();
  });

  it("offers the price only to who may give it, and nothing once the ticket is closed", async () => {
    state.price = false;
    state.get.mockResolvedValue(withPrice(ASKED));
    open();
    await screen.findByRole("button", { name: "العميل وافق" });
    expect(screen.queryByRole("button", { name: "غيّر السعر" })).toBeNull();
    cleanup();
    state.price = true;
    state.get.mockResolvedValue({ ...withPrice(ASKED), item: { ...ITEM, price: ASKED, stage: "cancelled", cancelled: true } });
    open();
    await screen.findByText("1,850 ج.م");
    for (const name of ["العميل وافق", "العميل رفض", "غيّر السعر"]) expect(screen.queryByRole("button", { name })).toBeNull();
  });

  it("puts the customer's name and number right, and marks a number nobody can call", async () => {
    state.get.mockResolvedValue({ ...DETAIL, phone: EGYPT, item: { ...ITEM, customer_phone: "abc" } });
    state.correctCustomer.mockResolvedValue({ ok: true, item: { ...ITEM, customer_name: "Sara Aly" } });
    open();
    await screen.findByText("(مش رقم كامل)");
    expect(screen.queryByRole("link", { name: "abc" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "صحّح الاسم أو الرقم" }));
    const save = screen.getByRole<HTMLButtonElement>("button", { name: "حفظ" });
    expect(save.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("اسم العميل"), { target: { value: " Sara Aly " } });
    fireEvent.change(screen.getByLabelText("رقم التليفون"), { target: { value: "010 0123 4567" } });
    fireEvent.click(save);
    await waitFor(() => expect(state.correctCustomer).toHaveBeenCalledWith("t1", { customer_name: "Sara Aly", customer_phone: "010 0123 4567" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("has its parts and invoice only where the server has them, and is whole without them", async () => {
    const bill = { parts: [], parts_total: "0.00", labour: "1850.00", over_by: null, branch_id: null, adds: true, bills: true, can_change: true, can_bill: true, invoice: null };
    const price = { id: "p1", amount: "1850.00", currency: "EGP", note: null, state: "approved", set_at: ITEM.updated_at, set_by: "Omar", answered_at: null, answered_via: null, answered_by: null };
    const ready = { ...DETAIL, stages: [...DETAIL.stages, stage("delivered", "تم التسليم", "Delivered", "done")],
      item: { ...ITEM, stage: "repairing", step_key: "repairing", moves: [{ id: "delivered", how: "forward" }], price } };
    state.get.mockResolvedValue(ready);
    open();
    await screen.findByRole("heading", { name: "Lenovo IdeaPad 3" });
    expect(state.bill).not.toHaveBeenCalled();
    expect(screen.queryByText("القطع والفاتورة")).toBeNull();
    cleanup();

    state.get.mockResolvedValue({ ...ready, has_bill: true });
    state.bill.mockRejectedValueOnce(new Error("")).mockResolvedValue(bill);
    open();
    fireEvent.click(await screen.findByRole("button", { name: "جرّب تاني" }));
    // Its device is ready to go: the invoice is the one main button, and hands it over.
    expect((await screen.findByRole("button", { name: "اعمل الفاتورة" })).className).toMatch(/(^| )bg-primary( |$)/);
    expect(screen.getByRole("button", { name: "تغيير المرحلة" }).className).not.toMatch(/(^| )bg-primary( |$)/);
  });
});
