// @vitest-environment jsdom
// Reception's day: the order people are listed in, the one button each row has, and the payment with the next appointment.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, post } }));

import { useAuth, type User } from "@/stores/auth";
import { moneyIn } from "@app/lib/currency";
import ClinicDayPage from "./ClinicDayPage";
import type { DayRow } from "./types";
import { hour, oclock } from "./words";

const NOW = "2026-12-28T11:10:00+02:00";
const person = (id: string, name: string, status: DayRow["status"], at: string, more: Partial<DayRow> = {}): DayRow => ({
  id, warehouse_id: "b1", patient_id: `p-${id}`, name, phone: "01005550142", doctor_user_id: "d1", doctor_name: "د. سارة نبيل", department: "باطنة", status, waits: true, at,
  since: null, fee: "300.00", lines: [], insurer: null, insured: null, total: null, paid: null, left: null, ...more });
let rows: DayRow[];
let drawer: { branch: string; open: boolean };

const as = (...permissions: string[]) => useAuth.setState({ user: { id: "u1", full_name: "منى صلاح", permissions } as unknown as User });
beforeEach(() => {
  localStorage.setItem("mizan.branch", "b1");
  drawer = { branch: "فرع المعادي", open: true };
  as("clinic:view", "clinic:manage", "clinic:billing");
  rows = [
    person("huda", "هدى محمود", "in_consultation", "10:40", { since: "2026-12-28T10:58:00+02:00" }),
    person("mahmoud", "محمود فتحي", "waiting", "11:00", { since: "2026-12-28T10:48:00+02:00" }),
    person("ahmed", "أحمد سمير", "waiting", "", { since: "2026-12-28T11:00:00+02:00", doctor_user_id: "d2", doctor_name: "د. مي فؤاد", fee: null }),
    person("mostafa", "مصطفى جمال", "scheduled", "10:50"),
    ...["11:20", "11:40", "12:00", "13:20", "14:00"].map((at, i) => person(`s${i}`, `مريض ${i}`, "scheduled", at)),
    person("nadia", "نادية حسن", "completed", "10:20", { since: "2026-12-28T11:05:00+02:00", lines: [{ what: "كشف باطنة", amount: "300.00" }], insurer: "0.00", total: "300.00", paid: "150.00", left: "150.00" }),
    person("omar", "عمر شريف", "completed", "10:00", { lines: [{ what: "كشف", amount: "300.00" }], total: "300.00", paid: "300.00", left: "0.00" }),
  ];
  get.mockImplementation(async (url: string) => (url === "/stock/warehouses" ? [{ id: "b1", name: "المعادي", mine: true }]
    : url === "/clinic/day" ? { date: "2026-12-28", now: NOW, waits: rows.every((r) => r.waits), doctors: [{ user_id: "d1", name: "د. سارة نبيل" }, { user_id: "d2", name: "د. مي فؤاد" }], rows }
      : url === "/clinic/schedule/slots" ? { has_roster: true, slots: ["10:00", "10:20"].map((time, i) => ({ time, minutes: 20, available: i === 1, department_id: "", room_id: null, room_name: null })) }
        : url === "/clinic/patients" ? { items: [{ id: "p9", full_name: "ليلى كريم", phone: "01001234567" }], total: 1, page: 1, pages: 1 }
          : url === "/clinic/drawer" ? drawer : url === "/safes" ? [{ id: "s1", name: "الخزنة الرئيسية", safe_type: "permanent" }, { id: "s2", name: "بنك مصر", safe_type: "bank", theirs: false /* the company's: it takes a branch's money */ }]
            : url === "/wallets" ? [{ id: "w1", name: "فودافون كاش" }] : url === "/settings" ? { currency: "ج.م" } : []));
  post.mockResolvedValue({ left: "0.00", next_id: null });
});
afterEach(() => { cleanup(); get.mockReset(); post.mockReset(); localStorage.clear(); useAuth.setState({ user: null }); });

const row = (name: string) => within(screen.getByRole("button", { name }).closest("li")!);

it("lists who owes first, then who waits, who is inside and who is still to come, each with its one next step", async () => {
  renderWithQuery(<ClinicDayPage />);
  await screen.findByText("محمود فتحي");
  expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["خلصوا الكشف وباقي الحساب 1", "في الانتظار 2", "عند الدكتور 1", "لسه ما وصلوش 4"]);
  expect(row("محمود فتحي").getByText("بعد هدى")).toBeTruthy(); // his doctor has someone in
  expect(row("محمود فتحي").queryByRole("button", { name: /دخّل/ })).toBeNull();
  expect(row("أحمد سمير").getByText(/من غير معاد/)).toBeTruthy();
  expect(row("مصطفى جمال").getByText("فات معاده 20 دقيقة")).toBeTruthy();
  expect(screen.queryByText("مريض 4")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "كمان 2 من الساعة " + oclock("13:20") }));
  expect(screen.getByText("مريض 4")).toBeTruthy();
  fireEvent.click(row("أحمد سمير").getByRole("button", { name: "دخّل للدكتور" }));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/appointments/ahmed/status", { status: "in_consultation" }));
  fireEvent.click(row("مصطفى جمال").getByRole("button", { name: "سجّل الوصول" }));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/appointments/mostafa/status", { status: "waiting" }));
});

it("takes what is left and books the next visit in one press, with no time picked before someone picks it", async () => {
  renderWithQuery(<ClinicDayPage />);
  fireEvent.click(await screen.findByRole("button", { name: "حصّل 150.00 ج.م" }));
  const panel = within(screen.getByRole("region", { name: "نادية حسن" }));
  expect(panel.getByText(moneyIn(-150, "ج.م"))).toBeTruthy(); // the shared amount puts the minus where each language reads it
  fireEvent.click(panel.getByRole("button", { name: "احجز معاد" }));
  fireEvent.click(panel.getByRole("button", { name: "بعد أسبوعين" }));
  const time = await panel.findByRole("button", { name: oclock("10:20") }, { timeout: 4000 });
  expect(panel.queryByRole("button", { name: oclock("10:00") })).toBeNull(); // taken
  expect(panel.getByRole("button", { name: "حصّل 150.00 ج.م كاش" })).toBeTruthy();
  fireEvent.click(time);
  fireEvent.click(panel.getByRole("button", { name: "حصّل 150.00 ج.م كاش واحجز " + oclock("10:20") }));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/day/nadia/collect", { amount: "150.00", next: { date: "2027-01-11", time: "10:20" } }));
  await waitFor(() => expect(screen.queryByRole("region", { name: "نادية حسن" })).toBeNull());
});

it("names the drawer before the money is taken, and with none open there asks where it went", async () => {
  const { unmount } = renderWithQuery(<ClinicDayPage />);
  const open = async () => { fireEvent.click(await screen.findByRole("button", { name: "حصّل 150.00 ج.م" })); return within(screen.getByRole("region", { name: "نادية حسن" })); };
  let panel = await open();
  expect((await panel.findByText(/الكاش هيدخل/)).textContent).toBe("الكاش هيدخل درج ورديتك المفتوحة في فرع المعادي.");
  expect(get).toHaveBeenCalledWith("/clinic/drawer", { warehouse_id: "b1" }); // the visit's branch
  expect(panel.queryByLabelText("استلمت الفلوس في")).toBeNull();
  unmount();

  drawer = { branch: "فرع المعادي", open: false };
  renderWithQuery(<ClinicDayPage />);
  panel = await open();
  const where = await panel.findByLabelText("استلمت الفلوس في");
  // A desk that can't open a shift isn't sent to one.
  expect(panel.getByText(/مفيش وردية/).textContent).toBe("مفيش وردية مفتوحة ليك في فرع المعادي. اختار الخزنة أو المحفظة اللي استلمت المبلغ.");
  const send = () => panel.getByRole<HTMLButtonElement>("button", { name: "حصّل 150.00 ج.م" });
  expect([send().disabled, panel.queryByRole("button", { name: /كاش/ })]).toEqual([true, null]);
  expect(where.compareDocumentPosition(panel.getByRole("button", { name: "احجز معاد" })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy(); // the money first, then the next visit
  await within(where).findByRole("option", { name: "فودافون كاش" });
  fireEvent.change(where, { target: { value: "wallet:w1" } });
  fireEvent.click(send());
  await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/day/nadia/collect", { amount: "150.00", next: null, safe_id: null, wallet_id: "w1" }));
});

it("takes a card or a transfer while a shift is open, and goes back to the drawer", async () => {
  renderWithQuery(<ClinicDayPage />);
  fireEvent.click(await screen.findByRole("button", { name: "حصّل 150.00 ج.م" }));
  const panel = within(screen.getByRole("region", { name: "نادية حسن" }));
  const other = async () => fireEvent.click(await panel.findByRole("button", { name: "دفع بطريقة تانية" }));
  await other();
  const where = panel.getByLabelText("استلمت الفلوس في");
  await within(where).findByRole("option", { name: "بنك مصر" });
  expect([document.activeElement, panel.queryByText(/مفيش وردية|الكاش هيدخل/), panel.queryByRole("button", { name: "دفع بطريقة تانية" })]).toEqual([where, null, null]);
  const send = () => panel.getByRole<HTMLButtonElement>("button", { name: /^حصّل 150.00 ج.م/ });
  expect([send().textContent, send().disabled]).toEqual(["حصّل 150.00 ج.م", true]);
  fireEvent.change(where, { target: { value: "safe:s2" } });
  fireEvent.click(panel.getByRole("button", { name: "كاش في الدرج" }));
  expect([send().textContent, send().disabled, panel.queryByLabelText("استلمت الفلوس في")]).toEqual(["حصّل 150.00 ج.م كاش", false, null]);
  await other();
  fireEvent.click(send());
  await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/day/nadia/collect", { amount: "150.00", next: null, safe_id: "s2", wallet_id: null }));
});

it("writes a time as every page does, by the clinic's own clock", () => {
  const read = (at: string) => at.replace(/[\u2066-\u2069]/g, "");
  expect([oclock("00:05"), oclock("13:20"), hour("2026-07-28T23:00:00+03:00"), hour("2026-12-28T09:30:00+04:00")].map(read)).toEqual(["12:05 ص", "1:20 م", "11:00 م", "9:30 ص"]);
  expect([oclock(""), hour("")]).toEqual(["", ""]);
  document.documentElement.lang = "en";
  expect([oclock("00:05"), oclock("13:20")].map(read)).toEqual(["12:05 AM", "1:20 PM"]);
  document.documentElement.lang = "ar";
});

it.each([["15", "33.30", "5.00", "28.30"], ["20", "300.00", "60.00", "240.00"]])("takes only the patient's part when the insurer pays %s%% of a price written now", async (insured, price, insurer, own) => {
  rows = [person("ahmed", "أحمد سمير", "completed", "", { fee: null, insured })];
  renderWithQuery(<ClinicDayPage />);
  fireEvent.click(await screen.findByRole("button", { name: "حصّل" }));
  const panel = within(screen.getByRole("region", { name: "أحمد سمير" }));
  fireEvent.change(panel.getByLabelText("سعر الكشف"), { target: { value: price } });
  expect(panel.getByText(`على شركة التأمين ${insurer} ج.م`)).toBeTruthy();
  await panel.findByText(/الكاش هيدخل/);
  fireEvent.click(panel.getByRole("button", { name: `حصّل ${own} ج.م كاش` }));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/day/ahmed/collect", { fee: price, amount: own, next: null }));
});

it("asks the price when nobody wrote it, and takes a part", async () => {
  rows = [person("ahmed", "أحمد سمير", "completed", "", { fee: null })];
  renderWithQuery(<ClinicDayPage />);
  fireEvent.click(await screen.findByRole("button", { name: "حصّل" }));
  const panel = within(screen.getByRole("region", { name: "أحمد سمير" }));
  const send = () => panel.getByRole("button", { name: /^(حصّل|تمام)/ }) as HTMLButtonElement;
  expect(send().disabled).toBe(true);
  fireEvent.change(panel.getByLabelText("سعر الكشف"), { target: { value: "٣٠٠" } });
  fireEvent.click(panel.getByRole("button", { name: "جزء بس" }));
  fireEvent.change(panel.getByLabelText("المدفوع دلوقتي"), { target: { value: "400" } });
  expect([send().disabled, panel.getByRole("alert").textContent]).toEqual([true, "أكتر من الباقي."]);
  fireEvent.change(panel.getByLabelText("المدفوع دلوقتي"), { target: { value: "100" } });
  await panel.findByText(/الكاش هيدخل/);
  fireEvent.click(send());
  await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/day/ahmed/collect", { fee: "300.00", amount: "100.00", next: null }));
});

it("adds someone who walked in, by the file they already have", async () => {
  renderWithQuery(<ClinicDayPage />);
  fireEvent.click((await screen.findAllByRole("button", { name: "مريض من غير معاد" }))[0]);
  const form = within(screen.getByRole("dialog"));
  fireEvent.click(form.getByRole("button", { name: "ضيف للانتظار" }));
  expect(form.getByRole("alert").textContent).toBe("ناقص: الاسم، الموبايل، الدكتور.");
  fireEvent.change(form.getByLabelText("الاسم"), { target: { value: "ليلى" } });
  fireEvent.click(await form.findByRole("button", { name: /ليلى كريم/ }));
  fireEvent.click(form.getByRole("button", { name: "د. مي فؤاد" }));
  fireEvent.click(form.getByRole("button", { name: "ضيف للانتظار" }));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/day/people", { patient_id: "p9", doctor_user_id: "d2", at: null, warehouse_id: "b1" }));
});

it("shows no money and no buttons to whoever may only look", async () => {
  as("clinic:view");
  rows = rows.map((r) => ({ ...r, fee: null, lines: [], total: null, paid: null, left: null }));
  renderWithQuery(<ClinicDayPage />);
  await screen.findByText("محمود فتحي");
  expect(screen.queryByRole("button", { name: /حصّل|دخّل|سجّل|احجز|مريض من غير/ })).toBeNull();
  expect(screen.getByRole("button", { name: "خلصوا: 2" })).toBeTruthy();
});

it("sends a booking straight in to the doctor where the branch keeps no waiting list", async () => {
  rows = rows.filter((r) => r.status === "scheduled" || r.id === "ahmed").map((r) => ({ ...r, waits: false }));
  renderWithQuery(<ClinicDayPage />);
  await screen.findByRole("heading", { name: /لسه ما دخلوش/ });
  expect(screen.queryByRole("heading", { name: /في الانتظار/ })).toBeNull();
  expect(screen.queryByRole("button", { name: "سجّل الوصول" })).toBeNull();
  expect(screen.queryByText(/فات معاده/)).toBeNull(); // nobody writes who arrived, so nobody is late
  fireEvent.click(within(screen.getByText("مصطفى جمال").closest("li") as HTMLElement).getByRole("button", { name: "دخّل للدكتور" }));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/clinic/appointments/mostafa/status", { status: "in_consultation" }));
  fireEvent.click(screen.getAllByRole("button", { name: "مريض من غير معاد" })[0]);
  expect(await screen.findByRole("button", { name: "ضيف" })).toBeTruthy();
});
