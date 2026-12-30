// @vitest-environment jsdom
// Website tab orders section: lists site-origin orders, moves an order along its
// lifecycle through /site/orders, and keeps empty/error states explicit.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";

const state = vi.hoisted(() => ({
  listOrders: vi.fn(),
  updateStatus: vi.fn(),
  stockWarehouse: vi.fn(),
  setStockWarehouse: vi.fn(),
  history: vi.fn(),
  setConsent: vi.fn(),
  messageOpened: vi.fn(),
}));

vi.mock("./siteOrders", () => ({
  createSiteOrdersClient: () => ({
    listOrders: state.listOrders,
    updateStatus: state.updateStatus,
    stockWarehouse: state.stockWarehouse,
    setStockWarehouse: state.setStockWarehouse,
    history: state.history,
    setConsent: state.setConsent,
    messageOpened: state.messageOpened,
  }),
}));

import { historyStart } from "@app/framework/stages";
import WebsiteOrders, { deliveryLine, orderDate } from "./WebsiteOrders";
import { SiteApiError } from "@app/platform/site/studio/sitePages";
import { setUILang } from "@app/platform/site/studio/uiStrings";

const STATUSES = ["pending", "confirmed", "preparing", "out_for_delivery", "completed", "cancelled"];

const order = {
  id: "o1",
  order_number: "WEB-1001",
  customer_name: "عميل تجريبي",
  customer_phone: "01000000000",
  customer_email: null,
  delivery_type: "delivery",
  delivery_address: "عنوان",
  table_number: null,
  notes: null,
  subtotal: "100.00",
  delivery_fee: "30.00",
  discount_amount: "0.00",
  coupon_code: null,
  total_amount: "130.00",
  status: "pending",
  payment_method: "cod",
  payment_status: "unpaid",
  created_at: "2026-11-25T12:00:00+00:00",
  items: [{ product_name: "عصير", unit_price: "25.00", quantity: 2, total_price: "50.00", notes: null }],
  // As the server writes them (platform/site/order_messages.py).
  messages: {
    whatsapp: "201000000000", lang: "ar", suggested: "order.received", consent: null,
    items: [{ id: "order.received", name: "وصلنا الطلب", name_en: "We got it", text: "طلبك وصلنا", text_en: "We got your order" },
      { id: "order.about", name: "تواصل عادي", name_en: "Just get in touch", text: "بخصوص طلبك", text_en: "About your order" }],
  },
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("WebsiteOrders", () => {
  it("lists orders with customer, total and lifecycle select", async () => {
    state.listOrders.mockResolvedValue({ items: [order], page: 1, page_size: 50, statuses: STATUSES });
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    expect(await screen.findByText("WEB-1001")).toBeTruthy();
    expect(screen.getAllByText("عميل تجريبي").length).toBeGreaterThan(0);
    const select = screen.getByRole("combobox", { name: "حالة الطلب WEB-1001" }) as HTMLSelectElement;
    expect(select.value).toBe("pending");
    expect(within_options(select)).toEqual(STATUSES);
  });

  it("moves an order to a new status and reflects the server result", async () => {
    state.listOrders.mockResolvedValue({ items: [order], page: 1, page_size: 50, statuses: STATUSES });
    state.updateStatus.mockResolvedValue({ ok: true, status: "completed", payment_status: "paid" });
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    const select = (await screen.findByRole("combobox", { name: "حالة الطلب WEB-1001" })) as HTMLSelectElement;
    fireEvent.change(select, { target: { value: "completed" } });
    await waitFor(() => expect(state.updateStatus).toHaveBeenCalledWith("o1", "completed"));
    await waitFor(() => expect(select.value).toBe("completed"));
    expect((await screen.findAllByText("مدفوع")).length).toBeGreaterThan(0);
  });

  it("names each payment state the server keeps (E1-01: unpaid, awaiting payment, paid, refunded)", async () => {
    const states = { unpaid: "غير مدفوع", awaiting_payment: "مستني الدفع", paid: "مدفوع", refunded: "اترجع" };
    state.listOrders.mockResolvedValue({
      items: Object.keys(states).map((p, i) => ({ ...order, id: `o${i}`, order_number: `ORD-2612-000${i + 1}`, payment_status: p })),
      page: 1, page_size: 50, statuses: STATUSES,
    });
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    for (const [i, label] of Object.values(states).entries()) {
      const cell = (await screen.findByText(`ORD-2612-000${i + 1}`)).closest("td")!;
      expect(within(within(cell).getByTestId("order-phone-summary")).getByText(label)).toBeTruthy();
    }
  });

  it("reads on a phone: the number, who ordered, the total and the date in one cell beside the status (owner trial round 6)", async () => {
    state.listOrders.mockResolvedValue({ items: [order], page: 1, page_size: 50, statuses: STATUSES });
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    const number = await screen.findByText("WEB-1001");
    const cell = number.closest("td")!;
    expect(cell.className).toContain("whitespace-normal");
    const summary = within(cell).getByTestId("order-phone-summary");
    expect(summary.className).toContain("sm:hidden");
    expect(within(summary).getByText("عميل تجريبي")).toBeTruthy();
    expect(within(summary).getByText("01000000000")).toBeTruthy();
    expect(within(summary).getByText("130 ج.م")).toBeTruthy();
    expect(within(summary).getByText("غير مدفوع")).toBeTruthy();
    // What a 390 px screen shows: the order and its status; the other columns are for wider screens.
    const cells = Array.from(cell.closest("tr")!.children) as HTMLElement[];
    const phone = cells.filter((c) => !/(^|\s)hidden(\s|$)/.test(c.className));
    expect(phone).toHaveLength(2);
    expect(phone[0]).toBe(cell);
    expect(within(phone[1]).getByRole("combobox", { name: "حالة الطلب WEB-1001" })).toBeTruthy();
    const heads = Array.from(document.querySelectorAll("thead th")) as HTMLElement[];
    expect(heads.filter((c) => !/(^|\s)hidden(\s|$)/.test(c.className)).map((c) => c.textContent)).toEqual(["الطلب", "الحالة"]);
  });

  it("writes each total as the shop does: exact, Latin digits, piastres only when there are some (sf5)", async () => {
    // The Wirya orders: 265.00 and 315.00 came as 265.0 and read «٢٦٥ ج.م».
    const wirya = [
      { ...order, id: "w1", order_number: "ORD-202612-6951", total_amount: "265.00", delivery_type: "pickup" },
      { ...order, id: "w2", order_number: "ORD-202612-4383", total_amount: "315.00", zone_name: "داخل السويس", delivery_fee: "50.00" },
      { ...order, id: "w3", order_number: "ORD-202612-0001", total_amount: "315.50" },
    ];
    state.listOrders.mockResolvedValue({ items: wirya, page: 1, page_size: 50, statuses: STATUSES });
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    await screen.findByText("ORD-202612-6951");
    expect(screen.getAllByText("265 ج.م").length).toBeGreaterThan(0);
    expect(screen.getAllByText("315 ج.م").length).toBeGreaterThan(0);
    expect(screen.getAllByText("315.50 ج.م").length).toBeGreaterThan(0);
    expect(screen.getAllByText("توصيل لـ «\u2068داخل السويس\u2069»: \u206850 ج.م\u2069").length).toBeGreaterThan(0);
    // Every amount in Latin digits (the dates' digits are E1-06b's).
    const amounts = screen.getAllByText(/ج\.م/).map((el) => el.textContent ?? "");
    expect(amounts.length).toBeGreaterThan(0);
    expect(amounts.filter((text) => /[\u0660-\u0669]/.test(text))).toEqual([]);
    cleanup();

    setUILang("en");
    try {
      renderWithQuery(<WebsiteOrders apiBase="/api" />);
      await screen.findByText("ORD-202612-6951");
      expect(screen.getAllByText("265 EGP").length).toBeGreaterThan(0);
      expect(screen.getAllByText("315 EGP").length).toBeGreaterThan(0);
      expect(screen.getAllByText("315.50 EGP").length).toBeGreaterThan(0);
    } finally {
      setUILang("ar");
    }
  });

  it("says why a change was refused instead of snapping back silently (round 6: 403 CSRF)", async () => {
    state.listOrders.mockResolvedValue({ items: [order], page: 1, page_size: 50, statuses: STATUSES });
    state.updateStatus.mockRejectedValue(new SiteApiError(403, "CSRF token missing or invalid"));
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    const select = (await screen.findByRole("combobox", { name: "حالة الطلب WEB-1001" })) as HTMLSelectElement;
    fireEvent.change(select, { target: { value: "confirmed" } });
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("WEB-1001 · الجلسة مش متأكدة إنها إنت. حدّث الصفحة وجرّب تاني.");
    expect(select.value).toBe("pending");
  });

  it("says a missing permission plainly, in English too", async () => {
    setUILang("en");
    try {
      state.listOrders.mockResolvedValue({ items: [order], page: 1, page_size: 50, statuses: STATUSES });
      state.updateStatus.mockRejectedValue(new SiteApiError(403, "ليس لديك صلاحية لهذه العملية"));
      renderWithQuery(<WebsiteOrders apiBase="/api" />);
      fireEvent.change(await screen.findByRole("combobox", { name: "Order WEB-1001 status" }), { target: { value: "cancelled" } });
      const ask = await screen.findByRole("group", { name: "Cancel the order" });
      expect(within(ask).getByLabelText("Reason for cancelling (optional)")).toBeTruthy();
      fireEvent.click(within(ask).getByRole("button", { name: "Yes, cancel it" }));
      expect((await screen.findByRole("alert")).textContent).toBe(
        "WEB-1001 · This account may not change site orders. Ask the shop owner for the Website permission.");
    } finally {
      setUILang("ar");
    }
  });

  it.each([["ar", "حالة الطلب WEB-1001", "وحدة «المبيعات» واقفة"], ["en", "Order WEB-1001 status", "The “Sales” module is off"]] as const)(
    "says which module to turn on when nothing can make the order's invoice (%s)", async (lang, field, why) => {
      setUILang(lang);
      try {
        state.listOrders.mockResolvedValue({ items: [order], page: 1, page_size: 50, statuses: STATUSES });
        state.updateStatus.mockRejectedValue(new SiteApiError(409, "وحدة «المبيعات» واقفة", "The “Sales” module is off"));
        renderWithQuery(<WebsiteOrders apiBase="/api" />);
        const select = (await screen.findByRole("combobox", { name: field })) as HTMLSelectElement;
        fireEvent.change(select, { target: { value: "completed" } });
        expect((await screen.findByRole("alert")).textContent).toBe(`WEB-1001 · ${why}`);
        expect(select.value).toBe("pending");
      } finally {
        setUILang("ar");
      }
    });

  it("on a shop with no warehouse offers «المحل» in one tap, then confirms", async () => {
    state.listOrders.mockResolvedValue({ items: [order], page: 1, page_size: 50, statuses: STATUSES });
    state.updateStatus
      .mockRejectedValueOnce(new SiteApiError(409, "حدد المخزن اللي بضاعة طلبات الموقع بتطلع منه الأول"))
      .mockResolvedValueOnce({ ok: true, status: "confirmed", payment_status: "unpaid" });
    const none = { warehouse: null, warehouses: [], any_warehouse: false, can_create: true, suggested_name: "المحل" };
    state.stockWarehouse.mockResolvedValue(none);
    state.setStockWarehouse.mockResolvedValue({ ...none, warehouse: { id: "w1", name: "المحل" } });
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    const select = (await screen.findByRole("combobox", { name: "حالة الطلب WEB-1001" })) as HTMLSelectElement;
    fireEvent.change(select, { target: { value: "confirmed" } });
    fireEvent.click(await screen.findByRole("button", { name: "اعمل مخزن «المحل» واستخدمه" }));
    await waitFor(() => expect(select.value).toBe("confirmed"));
    expect(state.setStockWarehouse).toHaveBeenCalledWith({ create: true, name: "المحل" });
    expect(state.updateStatus.mock.calls).toEqual([["o1", "confirmed"], ["o1", "confirmed"]]);
    expect(screen.queryByRole("button", { name: "اعمل مخزن «المحل» واستخدمه" })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("with warehouses but no default, picks one inline", async () => {
    state.listOrders.mockResolvedValue({ items: [order], page: 1, page_size: 50, statuses: STATUSES });
    state.updateStatus
      .mockRejectedValueOnce(new SiteApiError(409, "حدد المخزن اللي بضاعة طلبات الموقع بتطلع منه الأول"))
      .mockResolvedValueOnce({ ok: true, status: "confirmed", payment_status: "unpaid" });
    state.stockWarehouse.mockResolvedValue({ warehouse: null, any_warehouse: true, can_create: false, suggested_name: "المحل",
      warehouses: [{ id: "a", name: "فرع أ" }, { id: "b", name: "فرع ب" }] });
    state.setStockWarehouse.mockResolvedValue({});
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    fireEvent.change(await screen.findByRole("combobox", { name: "حالة الطلب WEB-1001" }), { target: { value: "confirmed" } });
    fireEvent.change(await screen.findByRole("combobox", { name: "المخزن" }), { target: { value: "b" } });
    fireEvent.click(screen.getByRole("button", { name: "استخدمه وكمّل" }));
    await waitFor(() => expect(state.setStockWarehouse).toHaveBeenCalledWith({ warehouse_id: "b" }));
    await waitFor(() => expect(state.updateStatus).toHaveBeenCalledTimes(2));
  });

  it("names the stages as the shop does, offers only the moves allowed and asks why before going back (ERP-GAPS G3)", async () => {
    const stages = [
      { id: "pending", name: "جديد", name_en: "New", kind: "open", hidden: false },
      { id: "confirmed", name: "اتأكد", name_en: "Accepted", kind: "active", hidden: false },
      { id: "preparing", name: "بيتحضّر", name_en: "Preparing", kind: "active", hidden: true },
      { id: "out_for_delivery", name: "في الطريق", name_en: "On the way", kind: "active", hidden: false },
      { id: "completed", name: "مكتمل", name_en: "Completed", kind: "done", hidden: false },
      { id: "cancelled", name: "ملغي", name_en: "Cancelled", kind: "cancelled", hidden: false },
    ];
    const moving = { ...order, status: "out_for_delivery",
      moves: [{ id: "confirmed", how: "back" }, { id: "completed", how: "forward" }, { id: "cancelled", how: "cancel" }] };
    state.listOrders.mockResolvedValue({ items: [moving], page: 1, page_size: 50, statuses: STATUSES, stages });
    state.updateStatus.mockResolvedValue({ ok: true, status: "confirmed", payment_status: "unpaid",
      moves: [{ id: "out_for_delivery", how: "forward" }, { id: "completed", how: "forward" }, { id: "cancelled", how: "cancel" }] });
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    const select = (await screen.findByRole("combobox", { name: "حالة الطلب WEB-1001" })) as HTMLSelectElement;
    expect(within_options(select)).toEqual(["confirmed", "out_for_delivery", "completed", "cancelled"]);
    expect(Array.from(select.options).map((o) => o.textContent)).toEqual(["اتأكد", "في الطريق", "مكتمل", "ملغي"]);
    fireEvent.change(select, { target: { value: "confirmed" } });
    const why = await screen.findByRole("group", { name: "سبب الرجوع" });
    expect(state.updateStatus).not.toHaveBeenCalled();
    fireEvent.change(within(why).getByRole("textbox"), { target: { value: "العنوان ناقص" } });
    fireEvent.click(within(why).getByRole("button", { name: "رجّعه" }));
    await waitFor(() => expect(state.updateStatus).toHaveBeenCalledWith("o1", "confirmed", { internal_note: "العنوان ناقص" }));
    await waitFor(() => expect(select.value).toBe("confirmed"));
    expect(within_options(select)).toEqual(["confirmed", "out_for_delivery", "completed", "cancelled"]);
    expect(screen.queryByRole("group", { name: "سبب الرجوع" })).toBeNull();
  });

  it("says a move the stages refuse as it is, without offering a warehouse", async () => {
    state.listOrders.mockResolvedValue({ items: [order], page: 1, page_size: 50, statuses: STATUSES });
    state.updateStatus.mockRejectedValue(new SiteApiError(409, "الرجوع مرحلة واحدة بس"));
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    fireEvent.change(await screen.findByRole("combobox", { name: "حالة الطلب WEB-1001" }), { target: { value: "confirmed" } });
    expect((await screen.findByRole("alert")).textContent).toBe("WEB-1001 · الرجوع مرحلة واحدة بس");
    expect(state.stockWarehouse).not.toHaveBeenCalled();
  });

  // Wirya trial of #488 (sf5): the list's dropdown cancelled at once, while the Studio asked first.
  it("asks before cancelling, with an optional reason that goes with the move", async () => {
    state.listOrders.mockResolvedValue({ items: [order], page: 1, page_size: 50, statuses: STATUSES });
    state.updateStatus.mockResolvedValue({ ok: true, status: "cancelled", payment_status: "unpaid", moves: [] });
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    const select = (await screen.findByRole("combobox", { name: "حالة الطلب WEB-1001" })) as HTMLSelectElement;
    fireEvent.change(select, { target: { value: "cancelled" } });
    let ask = await screen.findByRole("group", { name: "الغِ الطلب" });
    expect(within(ask).getByText("تلغي الطلب ده؟ لو البضاعة كانت طلعت من المخزن هترجع له.")).toBeTruthy();
    expect(select.value).toBe("pending");
    fireEvent.click(within(ask).getByRole("button", { name: "لأ" }));
    expect(screen.queryByRole("group", { name: "الغِ الطلب" })).toBeNull();
    expect(state.updateStatus).not.toHaveBeenCalled();

    fireEvent.change(select, { target: { value: "cancelled" } });
    ask = await screen.findByRole("group", { name: "الغِ الطلب" });
    fireEvent.change(within(ask).getByLabelText("سبب الإلغاء (اختياري)"), { target: { value: "  العميل لغى بالتليفون " } });
    fireEvent.click(within(ask).getByRole("button", { name: "أيوه، الغيه" }));
    await waitFor(() => expect(state.updateStatus).toHaveBeenCalledWith("o1", "cancelled", { internal_note: "العميل لغى بالتليفون" }));
    await waitFor(() => expect(select.value).toBe("cancelled"));
    expect(screen.queryByRole("group", { name: "الغِ الطلب" })).toBeNull();
  });

  it("cancels without a reason when none is given", async () => {
    state.listOrders.mockResolvedValue({ items: [order], page: 1, page_size: 50, statuses: STATUSES });
    state.updateStatus.mockResolvedValue({ ok: true, status: "cancelled", payment_status: "unpaid" });
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    fireEvent.change(await screen.findByRole("combobox", { name: "حالة الطلب WEB-1001" }), { target: { value: "cancelled" } });
    fireEvent.click(within(await screen.findByRole("group", { name: "الغِ الطلب" })).getByRole("button", { name: "أيوه، الغيه" }));
    await waitFor(() => expect(state.updateStatus).toHaveBeenCalledWith("o1", "cancelled"));
  });

  // sf5: the customer's checkout note was saved on the order but shown nowhere.
  it("shows the customer's note on the order, and in its details with the stage history and its notes", async () => {
    const noted = { ...order, status: "cancelled", notes: "اتصل قبل ما توصل، الجرس بايظ", moves: [],
      items: [{ product_name: "عصير", unit_price: 25, quantity: 2, total_price: 50, notes: "من غير سكر" }] };
    state.listOrders.mockResolvedValue({ items: [noted], page: 1, page_size: 50, statuses: STATUSES });
    state.history.mockResolvedValue({ items: [
      { to: "cancelled", from: "pending", name: "ملغي", name_en: "Cancelled", public_note: null,
        internal_note: "العميل لغى بالتليفون", user_name: "صاحب المحل", at: "2026-11-25T13:00:00+00:00" },
    ] });
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    await screen.findByText("WEB-1001");
    expect(screen.getAllByText("اتصل قبل ما توصل، الجرس بايظ").length).toBeGreaterThan(0);
    expect(state.history).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "تفاصيل الطلب WEB-1001" }));
    const details = await screen.findByRole("region", { name: "تفاصيل الطلب WEB-1001" });
    expect(state.history).toHaveBeenCalledWith("o1");
    state.setConsent.mockResolvedValue({ agreed: true, source: "team", by: "منى", at: "2026-11-25T14:00:00+00:00" });
    fireEvent.click(within(details).getByRole("button", { name: "وافق" }));
    await within(details).findByText("موافق يوصله رسايل على واتساب.");
    expect(state.setConsent).toHaveBeenCalledWith("o1", true);
    expect(within(details).getByText("عصير × 2")).toBeTruthy();
    expect(within(details).getByText("من غير سكر")).toBeTruthy();
    expect(within(details).getByText("عنوان")).toBeTruthy();
    expect(within(details).getByText("اتصل قبل ما توصل، الجرس بايظ")).toBeTruthy();
    const moves = await within(details).findByRole("list", { name: "سجل المراحل" });
    expect(within(moves).getAllByRole("listitem")[0].textContent).toContain("جديد ← ملغي");
    expect(within(moves).getByText("العميل لغى بالتليفون")).toBeTruthy();
    expect(within(moves).getByText(/صاحب المحل/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "تفاصيل الطلب WEB-1001" }));
    expect(screen.queryByRole("region", { name: "تفاصيل الطلب WEB-1001" })).toBeNull();
  });

  // The stage names follow the screen's language (ERP-GAPS G3: a stage is renamed in Arabic and English).
  it("names the stages in English on an English screen", async () => {
    const stages = [
      { id: "pending", name: "جديد", name_en: "New", kind: "open", hidden: false },
      { id: "confirmed", name: "اتأكد", name_en: "Accepted", kind: "active", hidden: false },
      { id: "cancelled", name: "ملغي", name_en: null, kind: "cancelled", hidden: false },
    ];
    setUILang("en");
    try {
      state.listOrders.mockResolvedValue({ items: [{ ...order, moves: [{ id: "confirmed", how: "forward" }, { id: "cancelled", how: "cancel" }] }],
        page: 1, page_size: 50, statuses: STATUSES, stages });
      renderWithQuery(<WebsiteOrders apiBase="/api" />);
      const select = (await screen.findByRole("combobox", { name: "Order WEB-1001 status" })) as HTMLSelectElement;
      // A stage with no English name keeps its Arabic one.
      expect(Array.from(select.options).map((o) => o.text)).toEqual(["New", "Accepted", "ملغي"]);
    } finally {
      setUILang("ar");
    }
  });

  // sf7 (Wirya acceptance of #497): an order placed before the stage history began has no moves
  // recorded, and its details said it had never left its first stage.
  it("says where an order older than the stage history is and when the history starts", async () => {
    const stages = ["pending", "confirmed", "completed", "cancelled"].map((id, i) => (
      { id, name: ["جديد", "مؤكد", "مكتمل", "ملغي"][i], name_en: null, kind: "active", hidden: false }));
    const old = { ...order, status: "completed", moves: [] };
    const fresh = { ...order, id: "o2", order_number: "WEB-1002", status: "pending", moves: [] };
    state.listOrders.mockResolvedValue({ items: [old, fresh], page: 1, page_size: 50, statuses: STATUSES, stages });
    state.history.mockResolvedValue({ items: [], since: "2026-12-25T02:14:15+00:00", older: true });
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    fireEvent.click(await screen.findByRole("button", { name: "تفاصيل الطلب WEB-1001" }));
    const details = await screen.findByRole("region", { name: "تفاصيل الطلب WEB-1001" });
    await within(details).findByText(/سجل المراحل بيبدأ من/);
    expect(details.textContent).toContain("دلوقتي: مكتمل");
    expect(details.textContent).toContain("سجل المراحل بيبدأ من 25 ديسمبر 2026، 4:14 ص");
    expect(details.textContent).not.toContain("لسه متحركش");

    // Moves since then are listed, and the line under them still says where the history starts.
    state.history.mockResolvedValue({ since: "2026-12-25T02:14:15+00:00", older: true, items: [
      { to: "completed", from: "confirmed", name: "مكتمل", name_en: null, public_note: null, internal_note: null,
        user_name: "Owner", at: null }] });
    fireEvent.click(screen.getByRole("button", { name: "تفاصيل الطلب WEB-1001" }));
    fireEvent.click(screen.getByRole("button", { name: "تفاصيل الطلب WEB-1001" }));
    const again = await screen.findByRole("region", { name: "تفاصيل الطلب WEB-1001" });
    await within(again).findByRole("list", { name: "سجل المراحل" });
    expect(again.textContent).toContain("سجل المراحل بيبدأ من 25 ديسمبر 2026، 4:14 ص");

    // A new order still at its first stage hasn't moved, and says so.
    state.history.mockResolvedValue({ items: [], since: "2026-12-25T02:14:15+00:00", older: false });
    fireEvent.click(screen.getByRole("button", { name: "تفاصيل الطلب WEB-1002" }));
    const mine = await screen.findByRole("region", { name: "تفاصيل الطلب WEB-1002" });
    expect(await within(mine).findByText("لسه متحركش من مرحلته الأولى")).toBeTruthy();
  });

  // sf8 follow-up: the line gives the time too, in the workspace's time zone, with Latin digits.
  it("writes when the history starts in the workspace's time zone", () => {
    expect(historyStart("2026-12-25T09:40:00+00:00", "ar", "Africa/Cairo")).toBe("25 ديسمبر 2026، 11:40 ص");
    expect(historyStart("2026-12-25T09:40:00+00:00", "en", "Africa/Cairo")).toBe("25 December 2026, 11:40 AM");
    // Past midnight in Cairo is already the next day there.
    expect(historyStart("2026-12-24T23:30:00+00:00", "en", "Africa/Cairo")).toBe("25 December 2026, 1:30 AM");
    expect(historyStart("2026-12-25T09:40:00+00:00", "en", "Asia/Riyadh")).toBe("25 December 2026, 12:40 PM");
    // No zone, or one the browser doesn't know: Cairo's. Nothing to say without a date.
    expect(historyStart("2026-12-25T09:40:00+00:00", "ar")).toBe("25 ديسمبر 2026، 11:40 ص");
    expect(historyStart("2026-12-25T09:40:00+00:00", "ar", "Mars/Olympus")).toBe("25 ديسمبر 2026، 11:40 ص");
    expect(historyStart(null, "ar")).toBe("");
    expect(historyStart("not a date", "en")).toBe("");
  });

  // sf11: one order showed "26 Dec 2026, 04:38" in the list and "26 December 2026, 4:40 AM" in its
  // details. Both write the time the same way (12-hour, AM/PM like ص/م); a list's month is short.
  it("writes a list's date with the same clock as the details", () => {
    expect(orderDate("2026-12-26T02:38:00+00:00", "en")).toBe("26 Dec 2026, 4:38 AM");
    expect(orderDate("2026-12-26T13:05:00+00:00", "en")).toBe("26 Dec 2026, 3:05 PM");
    expect(orderDate("2026-12-26T02:38:00+00:00", "ar")).toBe("26 ديسمبر 2026، 4:38 ص");
    expect(orderDate("2026-12-26T13:05:00+00:00", "ar")).toBe("26 ديسمبر 2026، 3:05 م");
    expect(orderDate(null, "en")).toBe("—");
    expect(orderDate("not a date", "ar")).toBe("—");
    for (const lang of ["ar", "en"] as const) {
      const clock = (when: string) => when.split(/[,،] /)[1];
      expect(clock(orderDate("2026-12-26T02:38:00+00:00", lang))).toBe(clock(historyStart("2026-12-26T02:38:00+00:00", lang)));
    }
  });

  it("says when the stage history starts in English", async () => {
    setUILang("en");
    try {
      state.listOrders.mockResolvedValue({ items: [{ ...order, status: "cancelled", moves: [] }], page: 1, page_size: 50, statuses: STATUSES });
      state.history.mockResolvedValue({ items: [], since: "2026-12-25T02:14:15+00:00", older: true });
      renderWithQuery(<WebsiteOrders apiBase="/api" />);
      fireEvent.click(await screen.findByRole("button", { name: "Order WEB-1001 details" }));
      // The workspace's time zone (Cairo, UTC+2 in December) and Latin digits.
      expect(await screen.findByText("Stage history starts 25 December 2026, 4:14 AM")).toBeTruthy();
      expect(screen.getByText(/^Now:/)).toBeTruthy();
    } finally {
      setUILang("ar");
    }
  });

  // sf10: a move's time was written in Arabic-Indic digits («٢٦‏/١٢‏/٢٠٢٦، ٤:٤٠ ص») beside the start
  // line's Latin ones. Both are written the same way now: Latin digits, the screen's language and the
  // workspace's time zone.
  it.each([
    ["ar", "تفاصيل الطلب WEB-1001", "سجل المراحل", "صاحب المحل · 26 ديسمبر 2026، 12:40 م", "سجل المراحل بيبدأ من 25 ديسمبر 2026، 1:14 م"],
    ["en", "Order WEB-1001 details", "Stage history", "صاحب المحل · 26 December 2026, 12:40 PM", "Stage history starts 25 December 2026, 1:14 PM"],
  ] as const)("writes a move's time like the line where the history starts (%s)", async (lang, open, list, when, starts) => {
    setUILang(lang);
    try {
      state.listOrders.mockResolvedValue({ items: [{ ...order, status: "cancelled", moves: [] }], page: 1, page_size: 50, statuses: STATUSES });
      state.history.mockResolvedValue({ since: "2026-12-25T10:14:00+00:00", older: true, time_zone: "Asia/Riyadh", items: [
        { to: "cancelled", from: "pending", name: "ملغي", name_en: "Cancelled", public_note: null, internal_note: null,
          user_name: "صاحب المحل", at: "2026-12-26T09:40:00+00:00" },
      ] });
      renderWithQuery(<WebsiteOrders apiBase="/api" />);
      fireEvent.click(await screen.findByRole("button", { name: open }));
      const moves = await screen.findByRole("list", { name: list });
      const line = within(moves).getByText(/صاحب المحل/);
      expect(line.textContent).toBe(when);
      expect(line.textContent).not.toMatch(/[\u0660-\u0669]/);
      expect(screen.getByText(starts)).toBeTruthy();
    } finally {
      setUILang("ar");
    }
  });

  it("points the history's arrow the way the move went in English too", async () => {
    setUILang("en");
    try {
      state.listOrders.mockResolvedValue({ items: [{ ...order, status: "cancelled", moves: [] }], page: 1, page_size: 50, statuses: STATUSES });
      state.history.mockResolvedValue({ items: [
        { to: "cancelled", from: "pending", name: "ملغي", name_en: "Cancelled", public_note: null, internal_note: null,
          user_name: "Owner", at: null },
      ] });
      renderWithQuery(<WebsiteOrders apiBase="/api" />);
      fireEvent.click(await screen.findByRole("button", { name: "Order WEB-1001 details" }));
      const moves = await screen.findByRole("list", { name: "Stage history" });
      const move = within(moves).getAllByRole("listitem")[0];
      // The stage names are English too (E1-06b); before, only the arrow was.
      expect(move.textContent).toContain("New → Cancelled");
      expect(move.querySelector("[dir=ltr]")).toBeTruthy();
    } finally {
      setUILang("ar");
    }
  });

  // sf8 (English pass after #510): the server sends each line's and the zone's English name, and the
  // ERP's list and details kept the Arabic ones on an English screen.
  it("names the products and the zone in the screen's language", async () => {
    const placed = { ...order, order_number: "ORD-2612-0001", delivery_type: "delivery", delivery_fee: "50.00",
      zone_name: "داخل السويس", zone_name_en: "Inside Suez", delivery_address: "Suez, El Arbeen", items: [
        { product_name: "ماوس لوجيتك B100 سلك", product_name_en: "Logitech B100 wired mouse", unit_price: "120.00",
          quantity: 1, total_price: "120.00", notes: null },
        // A product with no English name keeps its Arabic one.
        { product_name: "كابل شاحن", product_name_en: null, unit_price: "40.00", quantity: 2, total_price: "80.00", notes: null },
      ] };
    const open = async () => {
      const toggle = (await screen.findAllByRole("button", { name: /ORD-2612-0001/ })).find((b) => b.hasAttribute("aria-expanded"))!;
      fireEvent.click(toggle);
      return screen.findByRole("region", { name: /ORD-2612-0001/ });
    };
    state.listOrders.mockResolvedValue({ items: [placed], page: 1, page_size: 50, statuses: STATUSES });
    state.history.mockResolvedValue({ items: [] });
    setUILang("en");
    try {
      renderWithQuery(<WebsiteOrders apiBase="/api" />);
      expect((await screen.findAllByText("Delivery to “\u2068Inside Suez\u2069”: \u206850 EGP\u2069")).length).toBeGreaterThan(0);
      const details = await open();
      expect(within(details).getByText("Logitech B100 wired mouse × 1")).toBeTruthy();
      expect(within(details).getByText("كابل شاحن × 2")).toBeTruthy();
      expect(within(details).getByText("Delivery to “\u2068Inside Suez\u2069”: \u206850 EGP\u2069")).toBeTruthy();
      expect(details.textContent).not.toContain("ماوس لوجيتك");
      expect(document.body.textContent).not.toContain("داخل السويس");
    } finally {
      setUILang("ar");
    }
    cleanup();

    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    expect((await screen.findAllByText("توصيل لـ «\u2068داخل السويس\u2069»: \u206850 ج.م\u2069")).length).toBeGreaterThan(0);
    const details = await open();
    expect(within(details).getByText("ماوس لوجيتك B100 سلك × 1")).toBeTruthy();
    expect(details.textContent).not.toContain("Logitech");
  });

  it("shows the empty state when there are no orders", async () => {
    state.listOrders.mockResolvedValue({ items: [], page: 1, page_size: 50, statuses: STATUSES });
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    expect(await screen.findByText("لسه مفيش طلبات")).toBeTruthy();
  });

  it("shows the retry state on failure and reloads", async () => {
    state.listOrders.mockRejectedValueOnce(new Error("boom"));
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    const retry = await screen.findByRole("button", { name: /إعادة المحاولة/ });
    state.listOrders.mockResolvedValueOnce({ items: [order], page: 1, page_size: 50, statuses: STATUSES });
    fireEvent.click(retry);
    expect(await screen.findByText("WEB-1001")).toBeTruthy();
    expect(state.listOrders).toHaveBeenCalledTimes(2);
  });
  it("offers the customer's WhatsApp messages on the order, says which one was opened, and follows the stage", async () => {
    state.listOrders.mockResolvedValue({ items: [order], page: 1, page_size: 50, statuses: STATUSES });
    state.history.mockResolvedValue({ items: [], since: null, older: false, time_zone: "Africa/Cairo" });
    state.messageOpened.mockRejectedValue(new Error("offline"));
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    fireEvent.click(await screen.findByRole("button", { name: "تفاصيل الطلب WEB-1001" }));
    const link = async () => await screen.findByRole("link", { name: "افتح واتساب" });
    const href = async () => decodeURIComponent((await link()).getAttribute("href") ?? "");
    expect(await href()).toBe("https://wa.me/201000000000?text=طلبك وصلنا");
    const change = () => fireEvent.click(screen.getByRole("button", { name: "تغيير" }));
    // The message and its button come first; the choices open under them.
    expect(screen.queryByRole("group", { name: "رد جاهز" })).toBeNull();
    change();
    const kinds = () => within(screen.getByRole("group", { name: "رد جاهز" })).getAllByRole("button").map((b) => b.textContent);
    expect(kinds()).toEqual(["وصلنا الطلب", "تواصل عادي"]);
    fireEvent.click(screen.getByRole("button", { name: "English" }));
    expect(await href()).toBe("https://wa.me/201000000000?text=We got your order");
    // The chat opens even when that can't be saved.
    fireEvent.click(await link());
    expect(state.messageOpened).toHaveBeenCalledWith("o1", "order.received", "en");

    const confirmed = { id: "order.confirmed", name: "اتأكد الطلب", name_en: "Order confirmed", text: "طلبك اتأكد", text_en: "Your order is confirmed" };
    state.updateStatus.mockResolvedValue({ ok: true, status: "confirmed", payment_status: "unpaid",
      messages: { ...order.messages, suggested: confirmed.id, items: [confirmed, ...order.messages.items] } });
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "confirmed" } });
    // The message that fits the new stage, closed again, still in the language picked for this customer.
    await waitFor(async () => expect(await href()).toContain("Your order is confirmed"));
    change();
    expect(kinds()[0]).toBe("اتأكد الطلب");
  });

  it("opens no chat for a number that isn't whole", async () => {
    state.listOrders.mockResolvedValue({ items: [{ ...order, messages: { ...order.messages, whatsapp: null } }], page: 1, page_size: 50, statuses: STATUSES });
    state.history.mockResolvedValue({ items: [], since: null, older: false, time_zone: null });
    renderWithQuery(<WebsiteOrders apiBase="/api" />);
    fireEvent.click(await screen.findByRole("button", { name: "تفاصيل الطلب WEB-1001" }));
    await screen.findByText(/مش رقم واتساب كامل/);
    expect(screen.queryByRole("link", { name: "افتح واتساب" })).toBeNull();
  });

  it("opens the order a notification points to, loading the list again once when it came after it", async () => {
    const later = { ...order, id: "o2", order_number: "WEB-1002" };
    state.listOrders.mockResolvedValueOnce({ items: [order], page: 1, page_size: 50, statuses: STATUSES })
      .mockResolvedValue({ items: [later, order], page: 1, page_size: 50, statuses: STATUSES });
    state.history.mockResolvedValue({ items: [], since: null, older: false, time_zone: null });
    const { rerender } = renderWithQuery(<WebsiteOrders apiBase="/api" />);
    await screen.findByText("WEB-1001");
    rerender(<WebsiteOrders apiBase="/api" asked="o2" />);
    expect(await screen.findByRole("region", { name: "تفاصيل الطلب WEB-1002" })).toBeTruthy();
    expect(state.listOrders).toHaveBeenCalledTimes(2);
    // One it can't find (long gone from the list) is looked for once, not for ever.
    rerender(<WebsiteOrders apiBase="/api" asked="gone" />);
    await waitFor(() => expect(state.listOrders).toHaveBeenCalledTimes(3));
    await screen.findByText("WEB-1002");
    expect(state.listOrders).toHaveBeenCalledTimes(3);
  });

  it("an order says its zone and fee in the orders list", () => {
    setUILang("ar");
    expect(deliveryLine({ delivery_type: "delivery", zone_name: "السويس", delivery_fee: "50.00" })).toBe("توصيل لـ «\u2068السويس\u2069»: \u206850 ج.م\u2069");
    expect(deliveryLine({ delivery_type: "delivery", zone_name: "السويس", delivery_fee: "12.50" })).toBe("توصيل لـ «\u2068السويس\u2069»: \u206812.50 ج.م\u2069");
    expect(deliveryLine({ delivery_type: "delivery", zone_name: "السويس", delivery_fee: "0.00" })).toBe("توصيل لـ «\u2068السويس\u2069»: \u2068مجاني\u2069");
    expect(deliveryLine({ delivery_type: "pickup", zone_name: null, delivery_fee: "0.00" })).toBe("استلام من المحل");
    expect(deliveryLine({ delivery_type: "delivery", zone_name: null, delivery_fee: "0.00" })).toBe("التوصيل: اتفق عليه مع العميل");
  });

  it("an order says its zone and fee in English, by the zone's English name when it has one (E1-06b)", () => {
    setUILang("en");
    const suez = { delivery_type: "delivery", zone_name: "داخل السويس", zone_name_en: "Inside Suez" };
    expect(deliveryLine({ ...suez, delivery_fee: "50.00" })).toBe("Delivery to “\u2068Inside Suez\u2069”: \u206850 EGP\u2069");
    expect(deliveryLine({ ...suez, delivery_fee: "1250.50" })).toBe("Delivery to “\u2068Inside Suez\u2069”: \u20681,250.50 EGP\u2069");
    expect(deliveryLine({ ...suez, delivery_fee: "0.00" })).toBe("Delivery to “\u2068Inside Suez\u2069”: \u2068Free\u2069");
    expect(deliveryLine({ delivery_type: "pickup", zone_name: null, delivery_fee: "0.00" })).toBe("Pickup at the shop");
  });
});

function within_options(select: HTMLSelectElement): string[] {
  return Array.from(select.options).map((o) => o.value);
}
