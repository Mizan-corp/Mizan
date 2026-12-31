// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";

import { useI18nStore } from "@/i18n";
import type { FieldDef } from "@app/lib/workspace";
import { DrugInfo, PrescriptionPanel, prescriptionNeeds, UndatedNote } from ".";

const FIELDS: FieldDef[] = [
  { key: "doctor_name", label: "الطبيب المعالج", label_en: "Prescriber", type: "text" },
  { key: "patient_name", label: "اسم المريض", label_en: "Patient", type: "text" },
  { key: "ward", label: "القسم", type: "text" }, // one the shop added, with no English
];
const DRUG = { name: "أموكسيسيلين", extra: { requires_prescription: true } };
const show = (locale: "ar" | "en") => {
  useI18nStore.setState({ locale });
  render(<><DrugInfo product={DRUG} /><PrescriptionPanel fields={FIELDS} value={{ patient_name: "منى" }} onChange={() => {}} needs={prescriptionNeeds([DRUG])} /></>);
};
afterEach(() => { cleanup(); useI18nStore.setState({ locale: "ar" }); });

it("asks for the prescription in the till's language, and names what is still missing", () => {
  show("en");
  expect(screen.getByRole("region", { name: "Prescription details" }).textContent).toContain("Sold on prescription: أموكسيسيلين");
  expect(screen.getByLabelText(/^Prescriber/)).toBeTruthy();
  expect(screen.getByLabelText(/^القسم/)).toBeTruthy();
  expect(screen.getByRole("status").textContent).toBe("Needed before you confirm: Prescriber");
  expect(screen.getByText("Prescription")).toBeTruthy();
  cleanup();
  show("ar");
  expect(screen.getByLabelText(/^الطبيب المعالج/)).toBeTruthy();
  expect(screen.getByRole("status").textContent).toBe("مطلوب قبل التأكيد: الطبيب المعالج");
});

it("a bill's line says to look at the box only once it takes one with no date on record", () => {
  const drug = { current_qty: "10.000", undated_qty: "4.000" }; // the 6 with a date go out first
  const said = (qty: string, product: object = drug) => { cleanup(); render(<UndatedNote product={product} qty={qty} />); return document.body.textContent; };
  expect([said("6"), said("7"), said("6.5")]).toEqual(["", "تاريخ الصلاحية مش متسجّل، بص عليه على العلبة", "تاريخ الصلاحية مش متسجّل، بص عليه على العلبة"]);
  expect([said("5", { current_qty: "10" }), said("5", { current_qty: "10", undated_qty: "0" }), said("5", { current_qty: null, undated_qty: "4" })]).toEqual(["", "", ""]);
});
