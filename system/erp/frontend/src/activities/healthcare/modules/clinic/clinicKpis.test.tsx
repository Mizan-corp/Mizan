// @vitest-environment jsdom
// The clinic's top cards say what the figures are: the beds card called the occupied beds "vacant".
import { afterEach, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { ClinicProvider, type ClinicContextValue } from "./ClinicContext";
import ClinicKpis from "./components/ClinicKpis";

afterEach(cleanup);

const summary = {
  today_appointments_count: 4, waiting_queue_count: 2, total_registered_patients: 7,
  total_beds: 3, occupied_beds: 1, bed_occupancy_percent: 33, pending_lab_orders_count: 5,
};

const show = (wards: boolean, data?: typeof summary) => {
  const query = { isLoading: !data, isError: false, error: null, data };
  const value = { wards, data: { summary: data, queries: { summary: query } } } as unknown as ClinicContextValue;
  return render(<ClinicProvider value={value}><ClinicKpis /></ClinicProvider>);
};
const text = (wards: boolean) => show(wards, summary).container.textContent;

it("the beds card counts the occupied beds as occupied", () => {
  expect(text(true)).toContain("1 مشغول من 3 سرير");
});

it("no card calls the patients' files accredited, and a clinic without wards has no beds card", () => {
  const shown = text(false);
  expect(shown).toContain("7");
  expect(shown).not.toMatch(/معتمد|سرير/);
});

it("no figure is shown before the server has answered", () => {
  const { container } = show(true);
  expect(container.textContent).toContain("…");
  expect(container.textContent).not.toMatch(/\d/);
});
