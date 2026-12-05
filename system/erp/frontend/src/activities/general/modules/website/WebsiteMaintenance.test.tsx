// @vitest-environment jsdom
// Website tab maintenance section (approved Arabic mockup 2026-12-05): lists repair
// requests with a per-step filter, creates a request, moves it along the ladder while
// setting both notes, and cancels without deleting. The step column header must read
// "المرحلة" (the mockup had "المحلة"), and the current-step label is its own line.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const state = vi.hoisted(() => ({
  list: vi.fn(),
  create: vi.fn(),
  setStep: vi.fn(),
  cancel: vi.fn(),
}));

vi.mock("./siteMaintenance", () => ({
  createSiteMaintenanceClient: () => ({
    list: state.list,
    create: state.create,
    setStep: state.setStep,
    cancel: state.cancel,
  }),
}));

import WebsiteMaintenance from "./WebsiteMaintenance";

const STEPS = ["received", "diagnosis", "waiting_parts", "repairing", "ready", "delivered"];

const row = {
  id: "m1",
  tracking_code: "MNT-7K3Q9X2M",
  customer_name: "أحمد سمير",
  customer_phone: "01001234567",
  device_label: "HP EliteBook 840",
  fault: "مش بيفتح",
  step: 2,
  step_key: "waiting_parts",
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
  step: 3,
  step_key: "repairing",
  cancelled: true,
};

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("WebsiteMaintenance", () => {
  it("lists requests and labels the step column المرحلة", async () => {
    state.list.mockResolvedValue({ items: [row], steps: STEPS });
    render(<WebsiteMaintenance apiBase="/api" />);
    expect(await screen.findByText("MNT-7K3Q9X2M")).toBeTruthy();
    expect(screen.getByText("أحمد سمير")).toBeTruthy();
    expect(screen.getByText("HP EliteBook 840")).toBeTruthy();
    expect(screen.getByText("بانتظار قطع غيار")).toBeTruthy();
    expect(within(screen.getByRole("table")).getByText("المرحلة")).toBeTruthy();
    expect(screen.queryByText("المحلة")).toBeNull();
  });

  it("filters by a step and by the cancelled chip", async () => {
    state.list.mockResolvedValue({ items: [row], steps: STEPS });
    render(<WebsiteMaintenance apiBase="/api" />);
    await screen.findByText("MNT-7K3Q9X2M");
    fireEvent.click(screen.getByRole("button", { name: "جار الإصلاح" }));
    await waitFor(() => expect(state.list).toHaveBeenLastCalledWith({ step: "3", search: "" }));
    fireEvent.click(screen.getByRole("button", { name: "ملغي" }));
    await waitFor(() => expect(state.list).toHaveBeenLastCalledWith({ step: "cancelled", search: "" }));
  });

  it("searches by code or phone", async () => {
    state.list.mockResolvedValue({ items: [row], steps: STEPS });
    render(<WebsiteMaintenance apiBase="/api" />);
    await screen.findByText("MNT-7K3Q9X2M");
    fireEvent.change(screen.getByRole("searchbox", { name: "ابحث بالكود أو الرقم أو الجهاز" }), {
      target: { value: " 01001234567 " },
    });
    await waitFor(() => expect(state.list).toHaveBeenLastCalledWith({ step: "all", search: "01001234567" }));
  });

  it("creates a request from the dialog and reloads the list", async () => {
    state.list.mockResolvedValue({ items: [row], steps: STEPS });
    state.create.mockResolvedValue({ ok: true, item: { ...row, id: "m3", tracking_code: "MNT-NEW00001" } });
    render(<WebsiteMaintenance apiBase="/api" />);
    await screen.findByText("MNT-7K3Q9X2M");
    fireEvent.click(screen.getByRole("button", { name: /طلب جديد/ }));
    fireEvent.change(screen.getByLabelText("اسم العميل"), { target: { value: "منى علي" } });
    fireEvent.change(screen.getByLabelText("رقم التليفون"), { target: { value: "01112223334" } });
    fireEvent.change(screen.getByLabelText("الجهاز"), { target: { value: "Dell Inspiron" } });
    fireEvent.change(screen.getByLabelText("العطل"), { target: { value: "شاشة مكسورة" } });
    fireEvent.click(screen.getByRole("button", { name: "إنشاء الطلب" }));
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

  it("keeps the create button disabled until the required fields are filled", async () => {
    state.list.mockResolvedValue({ items: [row], steps: STEPS });
    render(<WebsiteMaintenance apiBase="/api" />);
    await screen.findByText("MNT-7K3Q9X2M");
    fireEvent.click(screen.getByRole("button", { name: /طلب جديد/ }));
    const submit = screen.getByRole("button", { name: "إنشاء الطلب" }) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("اسم العميل"), { target: { value: "منى علي" } });
    expect(submit.disabled).toBe(true);
  });

  it("moves the step with both notes and shows the current step on its own line", async () => {
    state.list.mockResolvedValue({ items: [row], steps: STEPS });
    state.setStep.mockResolvedValue({
      ok: true,
      item: { ...row, step: 4, step_key: "ready", public_note: "جاهز للاستلام", internal_note: null },
    });
    render(<WebsiteMaintenance apiBase="/api" />);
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
      expect(state.setStep).toHaveBeenCalledWith("m1", {
        step: 4,
        public_note: "جاهز للاستلام",
        internal_note: null,
      }),
    );
    expect(await screen.findByText("جاهز للاستلام")).toBeTruthy();
  });

  it("cancels after confirmation and keeps the row as ملغي with no actions", async () => {
    state.list.mockResolvedValue({ items: [row], steps: STEPS });
    state.cancel.mockResolvedValue({ ok: true, item: { ...row, cancelled: true } });
    render(<WebsiteMaintenance apiBase="/api" />);
    await screen.findByText("MNT-7K3Q9X2M");
    fireEvent.click(screen.getByRole("button", { name: "إلغاء الطلب MNT-7K3Q9X2M" }));
    expect(await screen.findByText("إلغاء طلب الصيانة؟")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "أيوه، الغِ الطلب" }));
    await waitFor(() => expect(state.cancel).toHaveBeenCalledWith("m1"));
    expect(within(screen.getByRole("table")).getByText("ملغي")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "تغيير مرحلة MNT-7K3Q9X2M" })).toBeNull();
  });

  it("shows no actions on an already cancelled row", async () => {
    state.list.mockResolvedValue({ items: [cancelledRow], steps: STEPS });
    render(<WebsiteMaintenance apiBase="/api" />);
    await screen.findByText("MNT-6HF3J8KD");
    expect(screen.queryByRole("button", { name: "إلغاء الطلب MNT-6HF3J8KD" })).toBeNull();
    expect(screen.queryByRole("button", { name: "تغيير مرحلة MNT-6HF3J8KD" })).toBeNull();
  });

  it("shows the empty state and retries after a failure", async () => {
    state.list.mockRejectedValueOnce(new Error("boom"));
    render(<WebsiteMaintenance apiBase="/api" />);
    const retry = await screen.findByRole("button", { name: /إعادة المحاولة/ });
    state.list.mockResolvedValueOnce({ items: [], steps: STEPS });
    fireEvent.click(retry);
    expect(await screen.findByText("لسه مفيش طلبات صيانة")).toBeTruthy();
  });
});
