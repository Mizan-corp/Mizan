// @vitest-environment jsdom
// A visit saved with empty vital signs was recorded as 120/80, 75, 37 and 99, under a diagnosis of type 2 diabetes.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, post } }));

import { useAuth, type User } from "@/stores/auth";
import { ClinicProvider, type ClinicContextValue } from "./ClinicContext";
import EncounterDialog from "./components/EncounterDialog";
import EMRTab from "./tabs/EMRTab";
import type { Encounter } from "./types";
import { VITALS, pressureText, readVital, vitalText } from "./vitals";

const DOCTOR = { id: "d1", username: "sara", full_name: "د. سارة", role: "doctor", permissions: ["clinic:doctor"] } as unknown as User;
const PATIENT = { id: "p1", full_name: "منى السيد" };
const NONE = { bp_systolic: null, bp_diastolic: null, heart_rate: null, temperature: null, spo2: null, blood_glucose: null };
const save = () => fireEvent.click(screen.getByText("حفظ الكشف الطبي"));
const type = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

const doctors = () => screen.findByText("د. سارة", undefined, { timeout: 4000 });

const open = () => {
  useAuth.setState({ user: DOCTOR });
  get.mockImplementation(async (url: string) => (url === "/stock/warehouses" ? [] : url === "/clinic/clinicians" ? [{ id: "d1", full_name: "د. سارة", role: null, is_doctor: true }] : { items: [], total: 0 }));
  post.mockResolvedValue({});
  renderWithQuery(<EncounterDialog patient={PATIENT} onClose={() => undefined} />);
};

afterEach(() => {
  cleanup();
  get.mockReset();
  post.mockReset();
});

describe("a clinic visit's vital signs", () => {
  it("are sent empty when nobody measured them, with no diagnosis or clinic made up", async () => {
    open();
    await doctors();
    save();
    await waitFor(() => expect(post).toHaveBeenCalled());
    expect(post.mock.calls[0][1]).toMatchObject({ ...NONE, department: "", icd10_code: "", icd10_description: "" });
  });

  it("are sent as typed, in Arabic digits too, and only those", async () => {
    open();
    type(/^ضغط الدم/, "١٣٥");
    type(/^الانبساطي/, "85");
    type(/^الحرارة/, "٣٨٫٥");
    await doctors();
    save();
    await waitFor(() => expect(post).toHaveBeenCalled());
    expect(post.mock.calls[0][1]).toMatchObject({ ...NONE, bp_systolic: 135, bp_diastolic: 85, temperature: 38.5 });
  });

  it("are asked again, not replaced, when they can't be a reading", async () => {
    open();
    await doctors();
    type(/^النبض/, "7o");
    save();
    expect(post).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toContain("النبض HR");
    expect(screen.getByLabelText(/^النبض/).getAttribute("aria-invalid")).toBe("true");
  });

  it("show a dash in the patient's file when they are missing", () => {
    const visit: Encounter = { ...NONE, heart_rate: 88, id: "e1", encounter_ref: "ENC-1", patient_id: "p1", patient_name: "منى السيد",
      doctor_name: "د. سارة", department: "", encounter_date: "2026-12-28", chief_complaint: "صداع", icd10_code: "",
      icd10_description: "", clinical_notes: "راحة" };
    const clinic = { filteredEncounters: [visit], openDialog: vi.fn(), perms: { doctor: true }, data: { queries: { encounters: {} } } };
    const { container } = renderWithQuery(<ClinicProvider value={clinic as unknown as ClinicContextValue}><EMRTab /></ClinicProvider>);
    const text = container.textContent ?? "";
    expect(text).toContain("88 bpm");
    expect(text).not.toMatch(/null|120|80\b|°C|\d%|\[\]|\(\)|ICD-10:/);
    expect(text.match(/—/g)).toHaveLength(4);
  });

  it("read one by one", () => {
    const pulse = VITALS[2];
    expect([readVital("", pulse), readVital(" ٧٥ ", pulse), readVital("75.5", pulse), readVital("0", pulse), readVital("abc", pulse)])
      .toEqual([null, 75, undefined, undefined, undefined]);
    expect([vitalText(null, "%"), vitalText(98, "%"), pressureText({ bp_systolic: 120, bp_diastolic: null })]).toEqual(["—", "98%", "120/—"]);
  });

  it("have the server's limits", () => {
    const router = readFileSync(join(__dirname, "../../../../../../../core/backend/app/activities/healthcare/modules/clinic/router.py"), "utf8");
    for (const v of VITALS) expect(router, v.key).toMatch(new RegExp(`${v.key}: (int|float) \\| None = Field\\(None, ge=${v.min}, le=${v.max},`));
  });
});
