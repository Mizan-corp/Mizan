// @vitest-environment jsdom
// A repaired device that comes back: from its ticket's page, or found while it is taken in, and named on both tickets.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ manage: true, list: vi.fn(), get: vi.fn(), create: vi.fn(), earlier: vi.fn(), history: vi.fn(), messages: vi.fn(), bill: vi.fn() }));
vi.mock("@app/lib/samples", () => ({ useIsSample: () => () => false }));
vi.mock("@app/lib/nav", () => ({ useFeature: () => false }));
vi.mock("@/stores/auth", () => ({ useAuth: (sel: (s: { can: (p: string) => boolean }) => unknown) => sel({ can: (p) => p !== "repairs:manage" || state.manage }) }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "b1", warehouses: [] }) }));
vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), createRepairsClient: () => state }));

import type { Ticket } from "../api";
import RepairsPage from "./RepairsPage";
import TicketPage from "./TicketPage";

const stage = (id: string, name: string, kind: string) => ({ id, name, name_en: null, kind, hidden: false });
const field = (key: string, label: string, over = {}) => ({ key, label, label_en: null, type: "text", required: false, hidden: false, searchable: false, sensitive: false, ...over });
const page = {
  stages: [stage("received", "تم الاستلام", "open"), stage("delivered", "تم التسليم", "done")], label_from: ["brand"], device_fields: ["brand", "serial"], branches: [],
  fields: [field("brand", "الماركة"), field("serial", "السيريال", { searchable: true }), field("device_condition", "حالة الجهاز"),
    field("device_password", "باسورد الجهاز", { sensitive: true, opens_with: ["repairs:manage"], kept_until: "closed" })],
  phone: { cc: "20", trunk: "0", length: 10, starts: ["10", "11", "12", "15"], wrong: { ar: "غلط", en: "wrong" } },
};
const COVER = { days: 30, until: "2027-03-31", over: false };
const ticket = (over: Partial<Ticket> = {}) => ({
  id: "t1", tracking_code: "MNT-7K2M9QXA", customer_name: "منى السيد", customer_phone: "01012345678", device_label: "Lenovo L14", fault: "مدخل الشحن",
  stage: "delivered", step: 5, step_key: "delivered", price: null, moves: [{ id: "received", how: "back" }], warranty: COVER, warranty_days: 30, returned: null,
  extra: { brand: "Lenovo", serial: "PF2X9K1", device_condition: "خدش" }, public_note: null, internal_note: null, cancelled: false,
  created_at: "2027-02-20T09:00:00+00:00", updated_at: "2027-03-01T09:00:00+00:00", ...over }) as unknown as Ticket;
const EARLIER = { id: "t1", tracking_code: "MNT-7K2M9QXA", device_label: "Lenovo L14", handed_over_on: "2027-03-01", warranty: COVER };

function open(at: string) {
  render(<MemoryRouter initialEntries={[at]}><Routes>
    <Route path="/repairs" element={<RepairsPage />} /><Route path="/repairs/tickets/:ticketId" element={<TicketPage />} />
  </Routes></MemoryRouter>);
}
const box = (label: string) => screen.getByLabelText<HTMLInputElement>(label);
const type = (label: string, value: string) => fireEvent.change(box(label), { target: { value } });

beforeEach(() => {
  localStorage.setItem("mizan.locale", "ar");
  state.list.mockResolvedValue({ ...page, items: [] });
  state.get.mockResolvedValue({ ...page, item: ticket(), prices: [], came_back: [], handed_over_on: "2027-03-01" });
  state.earlier.mockResolvedValue([]);
  state.history.mockResolvedValue({ items: [] });
  state.messages.mockResolvedValue({ whatsapp: null, lang: "ar", suggested: null, consent: null, items: [] });
  state.create.mockResolvedValue({ ok: true, item: ticket({ id: "t2", stage: "received" }) });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); state.manage = true; });

it("opens a new ticket from the old one's page, with the device filled in and what belongs to the day left empty", async () => {
  open("/repairs/tickets/t1");
  fireEvent.click(await screen.findByRole("button", { name: "الجهاز رجع" }));
  await screen.findByText("راجع من");
  expect(screen.getByText("MNT-7K2M9QXA")).toBeTruthy();
  expect([box("اسم العميل").value, box("رقم التليفون").value, box("الجهاز").value, box("الماركة").value, box("السيريال").value])
    .toEqual(["منى السيد", "01012345678", "Lenovo L14", "Lenovo", "PF2X9K1"]);
  expect([box("العطل").value, box("حالة الجهاز").value, box("باسورد الجهاز").value]).toEqual(["", "", ""]);
  type("العطل", "بيفصل تاني");
  fireEvent.click(screen.getByRole("button", { name: "إنشاء التذكرة" }));
  await waitFor(() => expect(state.create).toHaveBeenCalledWith(expect.objectContaining({ returned_from: "t1", fault: "بيفصل تاني", extra: { brand: "Lenovo", serial: "PF2X9K1" } })));
});

it("finds what was repaired before while the phone is typed, over nothing typed already, and lets go of a wrong one", async () => {
  state.earlier.mockResolvedValue([EARLIER]);
  open("/repairs?new=1");
  await screen.findByRole("dialog");
  await waitFor(() => expect(state.list).toHaveBeenCalled());
  type("اسم العميل", "هالة");
  type("رقم التليفون", "0101234");
  type("رقم التليفون", "01012345678");
  const list = await screen.findByRole("list", { name: "اتصلّح عندك قبل كده" });
  expect(state.earlier.mock.calls).toEqual([[{ phone: "01012345678" }]]);
  expect(list.textContent).toContain("Lenovo L14");
  expect(list.textContent).toContain("في الضمان لحد");
  fireEvent.click(within(list).getByRole("button", { name: "الجهاز رجع: Lenovo L14" }));
  await screen.findByText("راجع من");
  expect(box("اسم العميل").value).toBe("هالة");
  expect(screen.queryByRole("list", { name: "اتصلّح عندك قبل كده" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "مش نفس الجهاز" }));
  fireEvent.click(screen.getByRole("button", { name: "إنشاء التذكرة" }));
  await waitFor(() => expect(state.create).toHaveBeenCalled());
  expect(state.create.mock.calls[0][0]).not.toHaveProperty("returned_from");
});

it("names the other ticket on both pages", async () => {
  state.get.mockResolvedValue({ ...page, prices: [], came_back: [{ id: "t3", tracking_code: "MNT-THIRD", covered: false, on: "2027-05-01" }],
    item: ticket({ returned: { id: "t0", tracking_code: "MNT-FIRST", covered: true } }) });
  open("/repairs/tickets/t1");
  const link = async (name: string) => (await screen.findByRole("link", { name })).getAttribute("href");
  expect(await link("MNT-FIRST")).toBe("/repairs/tickets/t0");
  expect(await link("MNT-THIRD")).toBe("/repairs/tickets/t3");
  expect(screen.getByText("رجع في الضمان من", { exact: false })).toBeTruthy();
});

it("has a filter for those back under their warranty once there is one, and nothing of it before", async () => {
  open("/repairs");
  await waitFor(() => expect(state.list).toHaveBeenCalled());
  expect(screen.queryAllByText("رجعت في الضمان")).toEqual([]);
  cleanup();
  state.list.mockResolvedValue({ ...page, items: [], any_returned: true });
  open("/repairs");
  fireEvent.click(await screen.findByRole("button", { name: "رجعت في الضمان" }));
  await waitFor(() => expect(state.list).toHaveBeenLastCalledWith({ returned: true, search: "" }));
});
