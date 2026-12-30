// @vitest-environment jsdom
// The clinic's day, its prescriptions and its bills are those of the branch in the header; a patient's file is every branch's.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, post } }));

import { useAuth, type User } from "@/stores/auth";
import { ClinicContext, type ClinicContextValue } from "./ClinicContext";
import AppointmentsTab from "./tabs/AppointmentsTab";
import LabOrderDialog from "./components/LabOrderDialog";
import type { ClinicPerms } from "./permissions";
import { useClinicData } from "./useClinicData";

const BRANCHES = [{ id: "b1", name: "الدقي", mine: true }, { id: "b2", name: "المعادي", mine: true }];
const visit = (id: string, warehouse_id: string) => ({ id, appointment_ref: id, warehouse_id, patient_id: "p1", patient_name: "منى السيد", doctor_name: "د. سارة نبيل",
  doctor_user_id: "d1", department: "باطنة", appointment_date: "2026-12-29", time_slot: "10:00", queue_number: 1, status: "scheduled", consultation_fee: 250, chief_complaint: "" });

beforeEach(() => {
  localStorage.setItem("mizan.branch", "b2");
  useAuth.setState({ user: { id: "d1", full_name: "د. سارة نبيل", permissions: ["clinic:doctor"] } as unknown as User });
  get.mockImplementation(async (url: string) => (url === "/stock/warehouses" ? BRANCHES
    : url === "/clinic/clinicians" ? [{ id: "d1", full_name: "د. سارة نبيل", role: "طبيب", is_doctor: true }]
      : url === "/clinic/appointments" ? { items: [visit("v1", "b2"), visit("v2", "b1")], total: 2, pages: 1 }
        : url === "/settings" ? { currency: "EGP" } : { items: [], total: 0 }));
  post.mockResolvedValue({});
});
afterEach(() => { cleanup(); get.mockReset(); post.mockReset(); localStorage.clear(); useAuth.setState({ user: null }); });

const PAGING = { page: 1, pageSize: 25 };
function Day() {
  const data = useClinicData({ billing: true } as ClinicPerms, { search: "", patients: PAGING, appointments: PAGING });
  const paging = { ...PAGING, setPage: () => undefined, setPageSize: () => undefined };
  return (
    <ClinicContext.Provider value={{ data, perms: {}, search: "", paging: { patients: paging, appointments: paging } } as unknown as ClinicContextValue}>
      <AppointmentsTab />
    </ClinicContext.Provider>
  );
}

it("lists the header's branch, and says where a doctor's visit in another one is", async () => {
  renderWithQuery(<Day />);
  await waitFor(() => expect(screen.getAllByText("منى السيد")).toHaveLength(2));
  const asked = (path: string) => get.mock.calls.filter(([url]) => url === path).at(-1)![1];
  await waitFor(() => { for (const path of ["/clinic/appointments", "/clinic/summary", "/clinic/prescriptions", "/clinic/invoices"]) expect(asked(path)).toMatchObject({ warehouse_id: "b2" }); });
  expect(asked("/clinic/patients")).not.toHaveProperty("warehouse_id");
  await waitFor(() => expect(screen.getByText("باطنة · الدقي")).toBeTruthy());
  expect(screen.getByText("باطنة")).toBeTruthy();
});

it("lists a visit nobody priced without saying it is free", async () => {
  get.mockImplementation(async (url: string) => (url === "/clinic/appointments"
    ? { items: [visit("v1", "b2"), { ...visit("v2", "b2"), consultation_fee: 0, fee_not_said: true }, { ...visit("v3", "b2"), consultation_fee: 0, fee_not_said: false }], total: 3, pages: 1 }
    : url === "/stock/warehouses" ? BRANCHES : url === "/settings" ? { currency: "EGP" } : { items: [], total: 0 }));
  renderWithQuery(<Day />);
  await waitFor(() => expect(screen.getAllByText("منى السيد")).toHaveLength(3));
  expect(screen.getAllByText(/ج\.م|^—$/).map((x) => x.textContent)).toEqual(["250.00 ج.م", "—", "0.00 ج.م"]);
});

it("writes a test in the header's branch", async () => {
  renderWithQuery(<LabOrderDialog patient={{ id: "p1", full_name: "منى السيد" }} onClose={() => undefined} />);
  await waitFor(() => expect(screen.getByRole("option", { name: /سارة/ })).toBeTruthy());
  const type = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
  type(/^اسم الفحص/, "سكر صائم"); type(/^القسم/, "كيمياء حيوية سريرية"); type(/^سعر الفحص/, "80");
  fireEvent.click(screen.getByText("إرسال أمر الفحص"));
  await waitFor(() => expect(post.mock.calls[0]?.[1]).toMatchObject({ warehouse_id: "b2", test_fee: 80 }));
});
