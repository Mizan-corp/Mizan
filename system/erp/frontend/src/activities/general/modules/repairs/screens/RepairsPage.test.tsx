// @vitest-environment jsdom
// Repair tickets' list (approved Arabic mockup 2026-12-05): lists repair
// tickets with a per-stage filter, creates a request with the activity's fields, moves it
// through the workspace's stages (ERP-GAPS G3) while setting both notes, and cancels without
// deleting. The step column header must read "المرحلة" (the mockup had "المحلة"), and the
// current-step label is its own line.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const state = vi.hoisted(() => ({
  list: vi.fn(),
  create: vi.fn(),
  setStage: vi.fn(),
  cancel: vi.fn(),
  history: vi.fn(),
  messages: vi.fn(),
  receiptSettings: vi.fn(),
  saveReceiptSettings: vi.fn(),
  print: vi.fn(),
}));
vi.mock("@app/lib/samples", () => ({ useIsSample: () => (id: string) => id === "sample" }));
vi.mock("@app/lib/documents", () => ({ printDocument: state.print }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "b1", warehouses: [] }) }));

const access = vi.hoisted(() => ({ manage: true, invoices: true }));
vi.mock("@app/lib/nav", () => ({ useFeature: (name: string) => name === "repairs.parts_invoice" && access.invoices }));
vi.mock("@/stores/auth", () => ({
  useAuth: (sel: (s: { can: (p: string) => boolean }) => unknown) => sel({ can: (p) => p !== "repairs:manage" || access.manage }),
}));

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  createRepairsClient: () => ({
    list: state.list,
    create: state.create,
    setStage: state.setStage,
    cancel: state.cancel,
    bill: () => Promise.reject(new Error("no bill")),
    history: state.history,
    messages: state.messages,
    receiptSettings: state.receiptSettings,
    saveReceiptSettings: state.saveReceiptSettings,
  }),
}));

import { MemoryRouter } from "react-router-dom";
import RepairsPage from "./RepairsPage";
import { useI18nStore } from "@/i18n";
import { getUILang } from "@app/platform/site/studio/uiStrings";

const EGYPT = { cc: "20", trunk: "0", length: 10, starts: ["10", "11", "12", "15"], wrong: { ar: "اكتب رقم التليفون كامل، زي 01012345678.", en: "Enter the whole phone number, like 01012345678." } };
type Kind = "open" | "active" | "waiting" | "done" | "cancelled";
const stage = (id: string, name: string, kind: Kind, name_en: string | null = null) => ({ id, name, name_en, kind, hidden: false });
// The site's standard repair ticket stages (the old ladder).
const STAGES = [
  stage("received", "تم الاستلام", "open", "Received"),
  stage("diagnosis", "الفحص والتشخيص", "active", "Diagnosis"),
  stage("waiting_parts", "بانتظار قطع غيار", "waiting", "Waiting for parts"),
  stage("repairing", "جارٍ الإصلاح", "active", "Repairing"),
  stage("ready", "جاهز للاستلام", "active", "Ready for pickup"),
  stage("delivered", "تم التسليم", "done", "Delivered"),
  stage("cancelled", "ملغي", "cancelled", "Cancelled"),
];
const MOVES = [
  { id: "repairing", how: "forward" },
  { id: "ready", how: "forward" },
  { id: "delivered", how: "forward" },
  { id: "diagnosis", how: "back" },
  { id: "cancelled", how: "cancel" },
];

const row = {
  id: "m1",
  tracking_code: "MNT-7K3Q9X2M",
  customer_name: "أحمد سمير",
  customer_phone: "01001234567",
  device_label: "HP EliteBook 840",
  fault: "مش بيفتح",
  stage: "waiting_parts",
  step: 2,
  step_key: "waiting_parts",
  moves: MOVES,
  extra: {},
  public_note: "القطعة هتوصل الأحد",
  internal_note: "طلبنا من المورد",
  cancelled: false,
  created_at: "2026-12-04T12:00:00+00:00",
  updated_at: "2026-12-05T09:00:00+00:00",
};

const cancelledRow = {
  ...row,
  id: "m2",
  tracking_code: "MNT-6HF3J8KD",
  customer_name: "يوسف طارق",
  device_label: "Samsung A54",
  stage: "cancelled",
  step: 3,
  step_key: "cancelled",
  moves: [],
  cancelled: true,
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("RepairsPage", () => {
  it("lists requests and labels the step column المرحلة", async () => {
    state.list.mockResolvedValue({ items: [row], stages: STAGES });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    expect(await screen.findByText("MNT-7K3Q9X2M")).toBeTruthy();
    expect(screen.getByText("أحمد سمير")).toBeTruthy();
    expect(screen.getByText("HP EliteBook 840")).toBeTruthy();
    expect(screen.getByText("بانتظار قطع غيار")).toBeTruthy();
    expect(within(screen.getByRole("table")).getByText("المرحلة")).toBeTruthy();
    expect(screen.queryByText("المحلة")).toBeNull();
  });

  it("filters by a stage and by the cancelled chip", async () => {
    state.list.mockResolvedValue({ items: [row], stages: STAGES });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    await screen.findByText("MNT-7K3Q9X2M");
    fireEvent.click(screen.getByRole("button", { name: "جار الإصلاح" }));
    await waitFor(() => expect(state.list).toHaveBeenLastCalledWith({ stage: "repairing", search: "" }));
    fireEvent.click(screen.getByRole("button", { name: "ملغي" }));
    await waitFor(() => expect(state.list).toHaveBeenLastCalledWith({ stage: "cancelled", search: "" }));
    // A phone picks from a list.
    fireEvent.change(screen.getByRole("combobox", { name: "فلتر المرحلة" }), { target: { value: "all" } });
    await waitFor(() => expect(state.list).toHaveBeenLastCalledWith({ stage: "all", search: "" }));
  });

  it("filters by a hidden stage while a ticket stands at it", async () => {
    const hidden = (id: string, name: string, in_use: boolean) => ({ ...stage(id, name, "active"), hidden: true, in_use });
    state.list.mockResolvedValue({ items: [row], stages: [...STAGES, hidden("approved", "تمت الموافقة على التكلفة", true), hidden("declined", "تم رفض التكلفة", false)] });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole("button", { name: "تمت الموافقة على التكلفة" }));
    await waitFor(() => expect(state.list).toHaveBeenLastCalledWith({ stage: "approved", search: "" }));
    expect(screen.queryByRole("button", { name: "تم رفض التكلفة" })).toBeNull();
  });

  it("opens the new ticket when the home's button asked for it, once", async () => {
    state.list.mockResolvedValue({ items: [row], stages: STAGES });
    render(<MemoryRouter initialEntries={["/repairs?new=1"]}><RepairsPage /></MemoryRouter>);
    expect(await screen.findByLabelText("اسم العميل")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "إلغاء" }));
    await waitFor(() => expect(screen.queryByLabelText("اسم العميل")).toBeNull());
    expect(await screen.findByText("MNT-7K3Q9X2M")).toBeTruthy();
  });

  it("opens on what a card of the home counted, and lets go of it like any filter", async () => {
    state.list.mockResolvedValue({ items: [], stages: STAGES });
    render(<MemoryRouter initialEntries={["/repairs?now=answer"]}><RepairsPage /></MemoryRouter>);
    const picked = await screen.findByRole("button", { name: "أجهزة مستنية رد العميل" });
    expect(picked.getAttribute("aria-pressed")).toBe("true");
    expect(state.list).toHaveBeenLastCalledWith({ now: "answer", search: "" });
    expect(await screen.findByText("مفيش تذاكر بالبحث ده")).toBeTruthy(); // not "no tickets yet"
    fireEvent.click(screen.getByRole("button", { name: "الكل" }));
    await waitFor(() => expect(state.list).toHaveBeenLastCalledWith({ stage: "all", search: "" }));
    expect(screen.queryByRole("button", { name: "أجهزة مستنية رد العميل" })).toBeNull();
    expect(await screen.findByText("لسه مفيش تذاكر صيانة")).toBeTruthy();
  });

  it("lists the devices that went without their invoice for who may make it, where there are invoices", async () => {
    const gone = { ...row, stage: "delivered", step_key: "delivered", unbilled: { reason: "دفع لصاحب المحل", by: "منى", at: "2026-12-29T10:00:00Z" } };
    state.list.mockResolvedValue({ items: [gone], stages: STAGES });
    access.invoices = false;
    const page = render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    expect((await screen.findByText(/من غير فاتورة: دفع لصاحب المحل/)).textContent).toContain("منى");
    expect(screen.queryByRole("button", { name: "من غير فاتورة" })).toBeNull();
    access.invoices = true;
    page.rerender(<MemoryRouter><RepairsPage /></MemoryRouter>);
    state.list.mockResolvedValue({ items: [], stages: STAGES });
    fireEvent.click(screen.getByRole("button", { name: "من غير فاتورة" }));
    await waitFor(() => expect(state.list).toHaveBeenLastCalledWith({ unbilled: true, search: "" }));
    expect(await screen.findByText("مفيش أجهزة اتسلّمت من غير فاتورة")).toBeTruthy();
  });

  it("searches by code or phone", async () => {
    state.list.mockResolvedValue({ items: [row], stages: STAGES });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    await screen.findByText("MNT-7K3Q9X2M");
    fireEvent.change(screen.getByRole("searchbox", { name: "ابحث بالكود أو الرقم أو الجهاز" }), {
      target: { value: " 01001234567 " },
    });
    await waitFor(() => expect(state.list).toHaveBeenLastCalledWith({ stage: "all", search: "01001234567" }));
  });

  it("creates a request from the dialog and reloads the list", async () => {
    state.list.mockResolvedValue({ items: [row], stages: STAGES });
    state.create.mockResolvedValue({ ok: true, item: { ...row, id: "m3", tracking_code: "MNT-NEW00001" } });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    await screen.findByText("MNT-7K3Q9X2M");
    fireEvent.click(screen.getByRole("button", { name: /تذكرة جديدة/ }));
    fireEvent.change(screen.getByLabelText("اسم العميل"), { target: { value: "منى علي" } });
    fireEvent.change(screen.getByLabelText("رقم التليفون"), { target: { value: "01112223334" } });
    fireEvent.change(screen.getByLabelText("الجهاز"), { target: { value: "Dell Inspiron" } });
    fireEvent.change(screen.getByLabelText("العطل"), { target: { value: "شاشة مكسورة" } });
    fireEvent.click(screen.getByRole("button", { name: "إنشاء التذكرة" }));
    await waitFor(() =>
      expect(state.create).toHaveBeenCalledWith({
        customer_name: "منى علي",
        customer_phone: "01112223334",
        device_label: "Dell Inspiron",
        fault: "شاشة مكسورة",
      }),
    );
    await waitFor(() => expect(state.list).toHaveBeenCalledTimes(2));
  });

  it("takes no device before it knows the form's fields: it says they couldn't be had, and asks again", async () => {
    const fields = [{ key: "device_password", label: "باسورد الجهاز", type: "text", sensitive: true }, { key: "accessories", label: "المستلم مع الجهاز", type: "text", required: true }];
    const missing = "فيه خانات هنا مقدرناش نجيبها. جرّب تاني قبل ما تستلم الجهاز.";
    state.list.mockRejectedValue(new Error("no answer"));
    state.create.mockResolvedValue({ ok: true, item: row });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    await screen.findByRole("button", { name: /إعادة المحاولة/ });
    fireEvent.click(screen.getByRole("button", { name: /تذكرة جديدة/ }));
    for (const [label, typed] of [["اسم العميل", "منى علي"], ["رقم التليفون", "01112223334"], ["الجهاز", "Dell Inspiron"]])
      fireEvent.change(screen.getByLabelText(label), { target: { value: typed } });
    const book = () => screen.getByRole<HTMLButtonElement>("button", { name: "إنشاء التذكرة" });
    expect(screen.getByText(missing)).toBeTruthy();
    expect(book().disabled).toBe(true);
    fireEvent.submit(book().closest("form")!); // Enter in a box
    expect(state.create).not.toHaveBeenCalled();

    // Asked again, it says it is on its way; what was typed stays.
    let answer!: (out: object) => void;
    state.list.mockReturnValueOnce(new Promise((done) => { answer = done; }));
    fireEvent.click(screen.getByRole("button", { name: "جرّب تاني" }));
    expect(await screen.findByText("بنجيب باقي الخانات...")).toBeTruthy();
    expect(book().disabled).toBe(true);
    await act(async () => answer({ items: [], stages: STAGES, fields }));
    expect(screen.queryByText(missing)).toBeNull();
    expect(screen.getByLabelText("باسورد الجهاز")).toBeTruthy();
    expect(screen.getByLabelText<HTMLInputElement>("الجهاز").value).toBe("Dell Inspiron");
    expect(book().disabled).toBe(true); // what came with it is asked for first
    fireEvent.change(screen.getByLabelText(/المستلم مع الجهاز/), { target: { value: "شاحن" } });
    fireEvent.click(book());
    await waitFor(() => expect(state.create).toHaveBeenCalledWith(expect.objectContaining({ customer_name: "منى علي", device_label: "Dell Inspiron", extra: { accessories: "شاحن" } })));
  });

  it("keeps the create button disabled until the required fields are filled", async () => {
    state.list.mockResolvedValue({ items: [row], stages: STAGES });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    await screen.findByText("MNT-7K3Q9X2M");
    fireEvent.click(screen.getByRole("button", { name: /تذكرة جديدة/ }));
    const submit = screen.getByRole("button", { name: "إنشاء التذكرة" }) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("اسم العميل"), { target: { value: "منى علي" } });
    expect(submit.disabled).toBe(true);
  });

  it("moves the stage with both notes and shows the current stage on its own line", async () => {
    state.list.mockResolvedValue({ items: [row], stages: STAGES });
    state.history.mockResolvedValue({ items: [] });
    state.setStage.mockResolvedValue({
      ok: true,
      item: { ...row, stage: "ready", step: 4, step_key: "ready", public_note: "جاهز للاستلام", internal_note: null },
    });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    await screen.findByText("MNT-7K3Q9X2M");
    fireEvent.click(screen.getByRole("button", { name: "تغيير مرحلة MNT-7K3Q9X2M" }));

    // The current step reads above the ladder as its own line, not inside the bar.
    const current = await screen.findByText("المرحلة الحالية:");
    expect(current.parentElement?.textContent).toContain("بانتظار قطع غيار");
    expect(screen.getByRole("progressbar", { name: "المرحلة الحالية" }).getAttribute("aria-valuenow")).toBe("3");

    // Existing notes are prefilled so the merchant edits instead of retyping.
    const publicNote = screen.getByLabelText("ملاحظة للعميل (اختياري)") as HTMLTextAreaElement;
    const internalNote = screen.getByLabelText("ملاحظة داخلية (لا تظهر للعميل)") as HTMLTextAreaElement;
    expect(publicNote.value).toBe("القطعة هتوصل الأحد");
    expect(internalNote.value).toBe("طلبنا من المورد");

    fireEvent.click(screen.getByRole("radio", { name: "جاهز للاستلام" }));
    fireEvent.change(publicNote, { target: { value: "  جاهز للاستلام  " } });
    fireEvent.change(internalNote, { target: { value: "   " } });
    fireEvent.click(screen.getByRole("button", { name: "حفظ المرحلة" }));

    await waitFor(() =>
      expect(state.setStage).toHaveBeenCalledWith("m1", {
        stage: "ready",
        public_note: "جاهز للاستلام",
        internal_note: null,
      }),
    );
    expect(await screen.findByText("جاهز للاستلام")).toBeTruthy();
  });

  // sf7 (Wirya acceptance of #497): a ticket from before v167 has no moves recorded.
  it("says where a ticket older than the stage history is and when the history starts", async () => {
    state.list.mockResolvedValue({ items: [row], stages: STAGES });
    state.history.mockResolvedValue({ items: [], since: "2026-12-25T05:58:51+00:00", older: true, time_zone: "Africa/Cairo" });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    await screen.findByText("MNT-7K3Q9X2M");
    fireEvent.click(screen.getByRole("button", { name: "تغيير مرحلة MNT-7K3Q9X2M" }));
    // In the workspace's time zone, with Latin digits, as for orders (#531): 05:58 UTC is 7:58 in Cairo.
    const starts = await screen.findByText("سجل المراحل بيبدأ من 25 ديسمبر 2026، 7:58 ص");
    expect(starts.parentElement?.textContent).toContain("دلوقتي: بانتظار قطع غيار");
    expect(screen.queryByText("مفيش تحركات متسجلة لسه")).toBeNull();
  });

  it("offers only the moves the stage rules allow, and asks for a note to go back", async () => {
    state.list.mockResolvedValue({ items: [row], stages: STAGES });
    state.history.mockResolvedValue({
      items: [{ from: "diagnosis", to: "waiting_parts", name: "بانتظار قطع غيار", name_en: null,
                public_note: null, internal_note: "طلبنا الشاشة", user_name: "سارة", at: "2026-12-05T09:00:00+00:00" }],
    });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    await screen.findByText("MNT-7K3Q9X2M");
    fireEvent.click(screen.getByRole("button", { name: "تغيير مرحلة MNT-7K3Q9X2M" }));
    // More than one back isn't offered; one back is.
    expect((screen.getByRole("radio", { name: "تم الاستلام" }) as HTMLInputElement).disabled).toBe(true);
    const back = screen.getByRole("radio", { name: "الفحص والتشخيص" }) as HTMLInputElement;
    expect(back.disabled).toBe(false);
    fireEvent.click(back);
    expect(screen.getByText(/الرجوع مرحلة لازم معاه ملاحظة جديدة/)).toBeTruthy();
    // The stage history is in the dialog: who moved it, and the team's note.
    const moves = await screen.findByRole("list", { name: "سجل المراحل" });
    expect(within(moves).getByText("طلبنا الشاشة")).toBeTruthy();
    expect(within(moves).getByText(/سارة/)).toBeTruthy();
  });

  it("names an activity's own stages and books the activity's fields", async () => {
    const own = [
      stage("received", "تم الاستلام", "open", "Received"),
      stage("quote_sent", "بانتظار موافقتك على التكلفة", "waiting", "Waiting for your approval of the cost"),
      stage("ready", "جاهز للاستلام", "active", "Ready for pickup"),
      stage("cancelled", "ملغي", "cancelled", "Cancelled"),
    ];
    const fields = [
      { key: "serial", label: "السيريال أو IMEI", label_en: "Serial or IMEI", type: "text", searchable: true },
      { key: "accessories", label: "المستلم مع الجهاز", type: "multi_choice",
        options: [{ value: "charger", label: "شاحن" }, { value: "bag", label: "شنطة" }] },
      { key: "device_password", label: "باسورد الجهاز", type: "text", sensitive: true, kept_until: "closed" },
    ];
    const booked = { ...row, stage: "quote_sent", step_key: "quote_sent", moves: [],
                     extra: { serial: "PF3ABC12", accessories: ["charger"], device_password: "••••" } };
    state.list.mockResolvedValue({ items: [booked], stages: own, fields });
    state.create.mockResolvedValue({ ok: true, item: booked });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    // The row names the stage as the activity does, and shows what was booked, the password left out.
    expect(await screen.findByText("بانتظار موافقتك على التكلفة", { selector: "[data-slot=badge], span" })).toBeTruthy();
    expect(screen.getByText("السيريال أو IMEI: PF3ABC12 · المستلم مع الجهاز: شاحن")).toBeTruthy();
    expect(screen.queryByText(/2468|باسورد الجهاز:/)).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /تذكرة جديدة/ }));
    fireEvent.change(screen.getByLabelText("اسم العميل"), { target: { value: "منى علي" } });
    fireEvent.change(screen.getByLabelText("رقم التليفون"), { target: { value: "01112223334" } });
    fireEvent.change(screen.getByLabelText("الجهاز"), { target: { value: "Lenovo IdeaPad 3" } });
    fireEvent.change(screen.getByLabelText("السيريال أو IMEI"), { target: { value: "PF3ABC12" } });
    fireEvent.click(screen.getByRole("checkbox", { name: "شاحن" }));
    const password = screen.getByLabelText<HTMLInputElement>("باسورد الجهاز");
    fireEvent.change(password, { target: { value: "2468" } });
    // The browser keeps none of it for the next customer, and the form says what becomes of it.
    expect(password.autocomplete).toBe("off");
    expect(document.getElementById(password.getAttribute("aria-describedby")!)?.textContent).toContain("بيتمسح لما الجهاز يتسلّم");
    fireEvent.click(screen.getByRole("button", { name: "إنشاء التذكرة" }));
    await waitFor(() =>
      expect(state.create).toHaveBeenCalledWith({
        customer_name: "منى علي",
        customer_phone: "01112223334",
        device_label: "Lenovo IdeaPad 3",
        fault: "",
        extra: { serial: "PF3ABC12", accessories: ["charger"], device_password: "2468" },
      }),
    );
  });

  it("builds the device line from the brand and model, and keeps what the clerk types in it", async () => {
    const fields = [
      { key: "brand", label: "الماركة", type: "text" },
      { key: "model", label: "الموديل", type: "text" },
      { key: "serial", label: "السيريال أو IMEI", type: "text", searchable: true },
    ];
    state.list.mockResolvedValue({ items: [], stages: STAGES, fields, label_from: ["brand", "model"] });
    state.create.mockResolvedValue({ ok: true, item: row });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole("button", { name: /تذكرة جديدة/ }));
    const device = screen.getByLabelText("الجهاز") as HTMLInputElement;
    expect(screen.getByText("بيتكتب لوحده من «الماركة» و«الموديل»، وتقدر تعدّله.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("اسم العميل"), { target: { value: "منى" } });
    fireEvent.change(screen.getByLabelText("رقم التليفون"), { target: { value: "01012345678" } });
    fireEvent.change(screen.getByLabelText("الماركة"), { target: { value: "Lenovo" } });
    expect(device.value).toBe("Lenovo");
    fireEvent.change(screen.getByLabelText("الموديل"), { target: { value: "IdeaPad 3" } });
    expect(device.value).toBe("Lenovo IdeaPad 3");
    // Typed in, the line is the clerk's: the brand no longer rewrites it.
    fireEvent.change(device, { target: { value: "Lenovo IdeaPad 3 (الشغل)" } });
    fireEvent.change(screen.getByLabelText("الماركة"), { target: { value: "LENOVO" } });
    expect(device.value).toBe("Lenovo IdeaPad 3 (الشغل)");
    // Emptied, it follows the brand and model again.
    fireEvent.change(device, { target: { value: "" } });
    expect(device.value).toBe("LENOVO IdeaPad 3");
    fireEvent.click(screen.getByRole("button", { name: "إنشاء التذكرة" }));
    await waitFor(() =>
      expect(state.create).toHaveBeenCalledWith({
        customer_name: "منى",
        customer_phone: "01012345678",
        device_label: "LENOVO IdeaPad 3",
        fault: "",
        extra: { brand: "LENOVO", model: "IdeaPad 3" },
      }),
    );
  });

  it("names the stages in English on an English screen", async () => {
    useI18nStore.setState({ locale: "en" }); // the Studio was last used in Arabic
    expect(getUILang()).toBe("ar");
    try {
      state.list.mockResolvedValue({ items: [row], stages: STAGES });
      render(<MemoryRouter><RepairsPage /></MemoryRouter>);
      await screen.findByText("MNT-7K3Q9X2M");
      expect(within(screen.getByRole("table")).getByText("Waiting for parts")).toBeTruthy();
      expect(screen.getByRole("button", { name: "Repairing" })).toBeTruthy();
    } finally {
      useI18nStore.setState({ locale: "ar" });
    }
  });

  it("cancels after confirmation, with an optional reason, and keeps the row as ملغي with no actions", async () => {
    state.list.mockResolvedValue({ items: [row], stages: STAGES });
    state.cancel.mockResolvedValue({ ok: true, item: { ...row, stage: "cancelled", moves: [], cancelled: true } });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    await screen.findByText("MNT-7K3Q9X2M");
    fireEvent.click(screen.getByRole("button", { name: "إلغاء التذكرة MNT-7K3Q9X2M" }));
    expect(await screen.findByText("إلغاء تذكرة الصيانة؟")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("سبب الإلغاء (اختياري)"), { target: { value: " العميل لغى " } });
    fireEvent.click(screen.getByRole("button", { name: "أيوه، الغِ التذكرة" }));
    await waitFor(() => expect(state.cancel).toHaveBeenCalledWith("m1", { internal_note: "العميل لغى" }));
    expect(within(screen.getByRole("table")).getByText("ملغي")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "تغيير مرحلة MNT-7K3Q9X2M" })).toBeNull();
  });

  it("shows no actions on an already cancelled row", async () => {
    state.list.mockResolvedValue({ items: [cancelledRow], stages: STAGES });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    await screen.findByText("MNT-6HF3J8KD");
    expect(screen.queryByRole("button", { name: "إلغاء التذكرة MNT-6HF3J8KD" })).toBeNull();
    expect(screen.queryByRole("button", { name: "تغيير مرحلة MNT-6HF3J8KD" })).toBeNull();
  });

  it("shows the empty state and retries after a failure", async () => {
    state.list.mockRejectedValueOnce(new Error("boom"));
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    const retry = await screen.findByRole("button", { name: /إعادة المحاولة/ });
    state.list.mockResolvedValueOnce({ items: [], stages: STAGES });
    fireEvent.click(retry);
    expect(await screen.findByText("لسه مفيش تذاكر صيانة")).toBeTruthy();
  });

  it("reads only for a role without repairs:manage, and links each ticket to its page", async () => {
    access.manage = false;
    try {
      state.list.mockResolvedValue({ items: [row], stages: STAGES });
      render(<MemoryRouter><RepairsPage /></MemoryRouter>);
      const link = await screen.findByRole("link", { name: "MNT-7K3Q9X2M" });
      expect(link.getAttribute("href")).toContain("/repairs/tickets/m1");
      expect(screen.queryByRole("button", { name: "تذكرة جديدة" })).toBeNull();
      expect(screen.queryByRole("button", { name: "تغيير مرحلة MNT-7K3Q9X2M" })).toBeNull();
    } finally {
      access.manage = true;
    }
  });

  const MESSAGES = {
    whatsapp: "201001234567", lang: "ar", suggested: "repair.received", consent: null,
    items: [{ id: "repair.received", name: "استلمنا الجهاز", name_en: "We received it", text: "استلمنا جهازك", text_en: "We received your device" }, { id: "repair.general", name: "رسالة عامة", name_en: "General message", text: "بخصوص جهازك", text_en: "About your device" }],
  };

  it("offers the message and the receipt as soon as a ticket is booked", async () => {
    state.list.mockResolvedValue({ items: [], stages: STAGES });
    state.create.mockResolvedValue({ ok: true, item: row });
    state.messages.mockResolvedValue(MESSAGES);
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole("button", { name: "تذكرة جديدة" }));
    fireEvent.change(screen.getByLabelText("اسم العميل"), { target: { value: "أحمد" } });
    fireEvent.change(screen.getByLabelText("رقم التليفون"), { target: { value: "01001234567" } });
    fireEvent.change(screen.getByLabelText("الجهاز"), { target: { value: "HP" } });
    fireEvent.click(screen.getByRole("button", { name: "إنشاء التذكرة" }));
    const dialog = await screen.findByRole("dialog", { name: "اتسجلت التذكرة" });
    const link = await within(dialog).findByRole("link", { name: "افتح واتساب" });
    expect(link.getAttribute("href")).toBe(`https://wa.me/201001234567?text=${encodeURIComponent("استلمنا جهازك")}`);
    fireEvent.click(within(dialog).getByRole("button", { name: "اطبع إيصال الاستلام" }));
    expect(state.print).toHaveBeenCalledWith("/repairs/tickets/m1/receipt", { lang: "ar" });
  });

  it("books their answer to being messaged, and says nothing for them when they weren't asked", async () => {
    state.list.mockResolvedValue({ items: [], stages: STAGES });
    state.create.mockResolvedValue({ ok: true, item: row });
    state.messages.mockResolvedValue(MESSAGES);
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    const book = async (...taps: string[]) => {
      fireEvent.click(await screen.findByRole("button", { name: "تذكرة جديدة" }));
      fireEvent.change(screen.getByLabelText("اسم العميل"), { target: { value: "أحمد" } });
      fireEvent.change(screen.getByLabelText("رقم التليفون"), { target: { value: "01001234567" } });
      fireEvent.change(screen.getByLabelText("الجهاز"), { target: { value: "HP" } });
      const asked = screen.getByRole("group", { name: "يحب نبعتله أخبار جهازه على واتساب؟" });
      expect(within(asked).queryByRole("button", { pressed: true })).toBeNull();
      for (const name of taps) fireEvent.click(within(asked).getByRole("button", { name }));
      fireEvent.click(screen.getByRole("button", { name: "إنشاء التذكرة" }));
      fireEvent.keyDown(await screen.findByRole("dialog", { name: "اتسجلت التذكرة" }), { key: "Escape" });
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
      return state.create.mock.lastCall?.[0].messages_ok;
    };
    expect(await book()).toBeUndefined();
    expect(await book("أيوه")).toBe(true);
    expect(await book("أيوه", "لأ")).toBe(false);
    expect(await book("لأ", "لأ")).toBeUndefined(); // tapped again: taken back
  });

  it("offers the message after a move to a stage the customer waits for, and only then", async () => {
    const stages = STAGES.map((s) => ({ ...s, notify: s.id === "ready" }));
    state.list.mockResolvedValue({ items: [row], stages });
    state.messages.mockResolvedValue(MESSAGES);
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    const move = async (id: string, label: string) => {
      state.setStage.mockResolvedValueOnce({ ok: true, item: { ...row, stage: id, step_key: id } });
      fireEvent.click(await screen.findByRole("button", { name: "تغيير مرحلة MNT-7K3Q9X2M" }));
      fireEvent.click(await screen.findByRole("radio", { name: label }));
      fireEvent.click(screen.getByRole("button", { name: "حفظ المرحلة" }));
      await waitFor(() => expect(screen.queryByRole("dialog", { name: "تغيير مرحلة التذكرة" })).toBeNull());
    };
    await move("repairing", "جارٍ الإصلاح");
    expect(screen.queryByRole("dialog", { name: "بلّغ العميل" })).toBeNull();
    await move("ready", "جاهز للاستلام");
    await screen.findByRole("dialog", { name: "بلّغ العميل" });
  });

  it("saves the shop's own conditions and paper for the receipt", async () => {
    state.list.mockResolvedValue({ items: [], stages: STAGES });
    state.receiptSettings.mockResolvedValue({ terms: "", terms_en: "", paper: "80mm" });
    state.saveReceiptSettings.mockResolvedValue({});
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole("button", { name: "إيصال الاستلام" }));
    fireEvent.change(await screen.findByLabelText("شروطك (بتتطبع زي ما تكتبها)"), { target: { value: "الاستلام خلال 30 يوم" } });
    fireEvent.click(screen.getByRole("radio", { name: "ورقة A5" }));
    fireEvent.click(screen.getByRole("button", { name: "احفظ الإيصال" }));
    await waitFor(() => expect(state.saveReceiptSettings).toHaveBeenCalledWith({ terms: "الاستلام خلال 30 يوم", terms_en: "", paper: "A5" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("checks the phone while it is typed, before a ticket is booked with it", async () => {
    state.list.mockResolvedValue({ items: [], stages: STAGES, phone: EGYPT });
    render(<MemoryRouter><RepairsPage /></MemoryRouter>);
    fireEvent.click(await screen.findByRole("button", { name: "تذكرة جديدة" }));
    const phone = screen.getByLabelText("رقم التليفون");
    const book = screen.getByRole<HTMLButtonElement>("button", { name: "إنشاء التذكرة" });
    fireEvent.change(screen.getByLabelText("اسم العميل"), { target: { value: "منى" } });
    fireEvent.change(screen.getByLabelText("الجهاز"), { target: { value: "iPhone 13" } });
    fireEvent.change(phone, { target: { value: "abc" } }); // letters are told at once
    expect(screen.getByRole("alert").textContent).toContain("01012345678");
    fireEvent.change(phone, { target: { value: "0101234567" } }); // a digit missing, when the box is left
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.blur(phone);
    expect(screen.getByRole("alert")).toBeTruthy();
    expect(book.disabled).toBe(true);
    fireEvent.change(phone, { target: { value: "0227351234" } });
    expect(screen.getByText("ده رقم أرضي، فمش هينفع تبعتله على واتساب.")).toBeTruthy();
    expect(book.disabled).toBe(false);
    fireEvent.change(phone, { target: { value: "0190000003" } }); // no network's, and not surely wrong: said, not refused
    expect(screen.getByRole("status").textContent).toContain("شكله موبايل مكتوب غلط");
    expect(book.disabled).toBe(false);
    fireEvent.change(phone, { target: { value: "٠١٠١٢٣٤٥٦٧٨" } });
    expect([screen.queryByRole("alert"), book.disabled]).toEqual([null, false]);
  });

  it("lists each ticket in two lines where the table doesn't fit, with nothing to press but the ticket", async () => {
    const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358);
    try {
      const price = { id: "p", amount: "300.00", currency: "EGP", note: null, state: "asked", set_by: null, set_at: "", answered_via: null, answered_by: null, answered_at: null };
      state.list.mockResolvedValue({ items: [{ ...row, price }, cancelledRow], stages: STAGES });
      render(<MemoryRouter><RepairsPage /></MemoryRouter>);
      const [first, second] = await screen.findAllByRole("listitem");
      expect(screen.queryByRole("table")).toBeNull();
      expect(within(first).getAllByRole("button")).toHaveLength(1);
      expect(within(first).getByRole("button").getAttribute("aria-label")).toBe("HP EliteBook 840 · أحمد سمير · MNT-7K3Q9X2M");
      for (const text of ["300", "أحمد سمير · مستني رد العميل", "بانتظار قطع غيار"]) expect(first.textContent).toContain(text);
      expect(second.textContent).toContain("ملغي");
    } finally {
      width.mockRestore();
    }
  });
});
