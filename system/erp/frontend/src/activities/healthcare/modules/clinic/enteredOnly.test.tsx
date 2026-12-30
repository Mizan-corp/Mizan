// @vitest-environment jsdom
// The clinic's forms opened with a doctor who doesn't exist, a dose, a blood group and a price, and saved
// them for whoever didn't change them.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, post } }));

import { useI18nStore } from "@/i18n";
import { ApiError } from "@/lib/api";
import { ToastProvider } from "@/components/ui";
import { useAuth, type User } from "@/stores/auth";
import BookAppointmentDialog from "./components/BookAppointmentDialog";
import EncounterDialog from "./components/EncounterDialog";
import InvoicePrintModal from "./components/InvoicePrintModal";
import LabOrderDialog from "./components/LabOrderDialog";
import PrescriptionDialog from "./components/PrescriptionDialog";
import RegisterPatientDialog from "./components/RegisterPatientDialog";

const PATIENT = { id: "p1", full_name: "منى السيد" };
const DOCTORS = [{ id: "d1", full_name: "د. سارة نبيل", role: "طبيب", is_doctor: true }, { id: "n1", full_name: "نور", role: "ممرضة", is_doctor: false }];
const signIn = (id: string, ...permissions: string[]) =>
  useAuth.setState({ user: { id, username: id, full_name: id, role: "x", permissions } as unknown as User });
const type = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const value = (label: RegExp) => (screen.getByLabelText(label) as HTMLInputElement).value;
const typed = () => [...document.querySelectorAll<HTMLInputElement>("form input:not([type=date]), form textarea, form select")]
  .filter((f) => f.id !== "p" && !/patient$/.test(f.id)).map((f) => f.value).filter(Boolean);

const doctors = () => screen.findByText("د. سارة نبيل", undefined, { timeout: 4000 });

const show = (dialog: React.ReactElement) => {
  get.mockImplementation(async (url: string) => (url === "/stock/warehouses" ? [] : url === "/clinic/clinicians" ? DOCTORS : url === "/settings" ? { currency: "SAR" }
    : url === "/clinic/departments" ? [] : { items: [], total: 0 }));
  post.mockResolvedValue({});
  renderWithQuery(dialog);
};

afterEach(() => {
  cleanup();
  get.mockReset();
  post.mockReset();
  useAuth.setState({ user: null });
  useI18nStore.setState({ locale: "ar" });
});

const close = () => undefined;

describe("the clinic's forms", () => {
  it("start with nothing filled in", async () => {
    signIn("boss", "clinic", "clinic:doctor");
    for (const dialog of [<EncounterDialog patient={PATIENT} onClose={close} />, <PrescriptionDialog patient={PATIENT} onClose={close} />,
      <LabOrderDialog patient={PATIENT} onClose={close} />, <BookAppointmentDialog patient={PATIENT} onClose={close} />]) {
      show(dialog);
      expect(typed()).toEqual([]);
      cleanup();
    }
    show(<RegisterPatientDialog onClose={close} />);
    expect([value(/^النوع/), value(/^تاريخ الميلاد/), value(/^فصيلة الدم/)]).toEqual(["", "", ""]);
  });

  it("take the signed-in doctor, and ask a manager which one", async () => {
    signIn("d1", "clinic:doctor");
    show(<PrescriptionDialog patient={PATIENT} onClose={close} />);
    await doctors();
    expect(value(/^الطبيب/)).toBe("d1");
    expect(screen.queryByText("نور")).toBeNull();
    cleanup();
    signIn("boss", "clinic", "clinic:doctor");
    show(<PrescriptionDialog patient={PATIENT} onClose={close} />);
    await doctors();
    expect(value(/^الطبيب/)).toBe("");
    fireEvent.click(screen.getByText("إصدار وإرسال للصيدلية"));
    expect(post).not.toHaveBeenCalled();
  });

  it("show the patient's allergy as it was written beside the medicine, or that nobody asked", async () => {
    signIn("d1", "clinic:doctor");
    show(<PrescriptionDialog patient={{ ...PATIENT, allergies: "لا توجد حساسية إلا البنسلين" }} onClose={close} />);
    expect(screen.getByText("الحساسية المكتوبة في ملفه: لا توجد حساسية إلا البنسلين")).toBeTruthy();
    expect(screen.getByText("التنبيه بيقارن الكلام المكتوب بس، والقرار للدكتور.")).toBeTruthy();
    cleanup();
    show(<PrescriptionDialog patient={{ ...PATIENT, allergies: "" }} onClose={close} />);
    expect(screen.getByText("ما اتسألش عن الحساسية")).toBeTruthy();
    cleanup();
    show(<PrescriptionDialog patient={{ ...PATIENT, allergies: null }} onClose={close} />); // he doesn't read this file: no "nobody asked"
    expect(screen.queryByText(/الحساسية/)).toBeNull();
  });

  it.each([["ar", "الدوا ده مكتوب في حساسية المريض"], ["en", "This medicine is in the patient's allergies"]] as const)("say beside the medicine why it was refused, in %s, until it is changed", async (locale, why) => {
    useI18nStore.setState({ locale });
    signIn("d1", "clinic:doctor");
    show(<ToastProvider><PrescriptionDialog patient={{ ...PATIENT, allergies: "بنسلين" }} onClose={close} /></ToastProvider>);
    await doctors();
    post.mockRejectedValue(new ApiError(400, "", { code: "allergy", detail: "الدوا ده مكتوب في حساسية المريض", detail_en: "This medicine is in the patient's allergies" }));
    const medicine = screen.getByPlaceholderText(/أوجمنتين/);
    for (const [box, text] of [[medicine, "بنسلين"], [screen.getByLabelText(/^الجرعة/), "قرص"], [screen.getByLabelText(/^التكرار/), "كل 8 ساعات"], [screen.getByLabelText(/^المدة/), "5"]] as const) {
      fireEvent.change(box, { target: { value: text } });
    }
    fireEvent.click(screen.getByText("إصدار وإرسال للصيدلية"));
    expect((await screen.findByRole("alert")).textContent).toBe(why); // a screen reader says it
    expect(screen.getAllByText(why)).toHaveLength(1); // and it isn't repeated over the window's title
    expect(medicine.getAttribute("aria-describedby")).toBe("rx-refused");
    fireEvent.change(medicine, { target: { value: "باراسيتامول" } });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("send a lab test's price as typed, in the shop's currency, and 0 for a free one", async () => {
    signIn("d1", "clinic:doctor");
    show(<LabOrderDialog patient={PATIENT} onClose={close} />);
    await doctors();
    await screen.findByText("سعر الفحص (ر.س) *");
    type(/^اسم الفحص/, "سكر صائم");
    type(/^القسم/, "كيمياء حيوية سريرية");
    fireEvent.click(screen.getByText("إرسال أمر الفحص"));
    expect(post).not.toHaveBeenCalled(); // no price yet
    type(/^سعر الفحص/, "0");
    fireEvent.click(screen.getByText("إرسال أمر الفحص"));
    await waitFor(() => expect(post).toHaveBeenCalled());
    expect(post.mock.calls[0][1]).toMatchObject({ doctor_user_id: "d1", test_name: "سكر صائم", test_fee: 0, specimen_barcode: "" });
    expect(post.mock.calls[0][1]).not.toHaveProperty("reference_range");
  });

  it("print an invoice with its own lines, and nothing as paid that wasn't", async () => {
    const invoice = { id: "i1", invoice_ref: "INV-1", patient_id: "p1", patient_name: "منى السيد", appointment_id: null, warehouse_id: null, total: 400, copay_percent: 0,
      insurance_amount: 0, patient_amount: 400, paid_amount: 0, status: "pending", payment_method: "cash", created_at: "2026-11-03T10:00:00",
      charges: [{ description: "كشف باطنة", amount: 300 }, { description: "رسم قلب", amount: 100 }] };
    show(<InvoicePrintModal invoice={invoice} onClose={close} />);
    await waitFor(() => expect(document.getElementById("clinic-print-invoice")!.textContent).toContain("ر.س"));
    const paper = document.getElementById("clinic-print-invoice")!.textContent!;
    for (const part of ["كشف باطنة300.00 ر.س", "رسم قلب100.00 ر.س", "المدفوع0.00 ر.س", "الباقي400.00 ر.س", "2026"]) expect(paper).toContain(part);
    expect(paper).not.toMatch(/ميزان|الطبيب|استشاري|الهيئة|التأمين/);
  });
});
