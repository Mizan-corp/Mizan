// @vitest-environment jsdom
// The insurance percentage is the insurer's part of every bill, so each screen that writes it or shows it says so.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, post } }));

import { useAuth, type User } from "@/stores/auth";
import { ClinicContext, type ClinicContextValue } from "./ClinicContext";
import RegisterPatientDialog from "./components/RegisterPatientDialog";
import type { ClinicPerms } from "./permissions";
import PatientsTab from "./tabs/PatientsTab";
import { useClinicData } from "./useClinicData";

const PAGING = { page: 1, pageSize: 25 };
const PATIENT = { id: "p1", patient_mrn: "MRN-1", full_name: "منى السيد", phone: "01005550142", gender: "أنثى", date_of_birth: "1990-01-01", insurance_provider: "بوبا", insurance_policy_no: "B-1", copay_percent: 20 };

beforeEach(() => {
  useAuth.setState({ user: { id: "u1", full_name: "منى صلاح", permissions: ["clinic:manage"] } as unknown as User });
  get.mockImplementation(async (url: string) => (url === "/stock/warehouses" ? [] : url === "/clinic/patients" ? { items: [PATIENT], total: 1, pages: 1 } : url === "/settings" ? { currency: "EGP" } : { items: [], total: 0 }));
  post.mockResolvedValue({});
});
afterEach(() => { cleanup(); get.mockReset(); post.mockReset(); useAuth.setState({ user: null }); });

function Patients() {
  const data = useClinicData({ billing: true } as ClinicPerms, { search: "", patients: PAGING, appointments: PAGING });
  const paging = { ...PAGING, setPage: () => undefined, setPageSize: () => undefined };
  return (
    <ClinicContext.Provider value={{ data, perms: {}, search: "", paging: { patients: paging, appointments: paging } } as unknown as ClinicContextValue}>
      <PatientsTab />
    </ClinicContext.Provider>
  );
}

it("a new patient's window asks what the insurer pays, and sends the 20 typed there", async () => {
  renderWithQuery(<RegisterPatientDialog onClose={() => undefined} />);
  const share = screen.getByLabelText("التأمين بيدفع %");
  fireEvent.change(share, { target: { value: "20" } });
  fireEvent.submit(share.closest("form")!);
  await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/patients", expect.objectContaining({ copay_percent: 20 })));
});

it("the patients' list says the 20 is the insurer's", async () => {
  renderWithQuery(<Patients />);
  expect((await screen.findByText(/التأمين بيدفع/)).textContent).toBe("التأمين بيدفع: 20% (B-1)");
  expect(screen.queryByText(/تحمل المريض/)).toBeNull();
});
