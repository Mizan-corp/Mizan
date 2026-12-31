// @vitest-environment jsdom
// The branch a ticket's device is in, in a shop of several: on the list, when it is booked and on its page; and none of
// it in a shop of one.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ manage: true, list: vi.fn(), get: vi.fn(), create: vi.fn(), moveBranch: vi.fn(), history: vi.fn(), messages: vi.fn(), bill: vi.fn() }));
vi.mock("@app/lib/samples", () => ({ useIsSample: () => () => false }));
vi.mock("@app/lib/nav", () => ({ useFeature: () => false }));
vi.mock("@/stores/auth", () => ({ useAuth: (sel: (s: { can: (p: string) => boolean }) => unknown) => sel({ can: (p) => p !== "repairs:manage" || state.manage }) }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "b1", warehouses: [{ id: "b1", name: "وسط البلد" }, { id: "b3", name: "أكتوبر" }] }) }));
vi.mock("../api", async (original) => ({ ...(await original<typeof import("../api")>()), createRepairsClient: () => state }));

import { RepairsError, type Ticket, type TicketHistory } from "../api";
import RepairsPage from "./RepairsPage";
import TicketPage from "./TicketPage";

const stage = (id: string, name: string, kind: string) => ({ id, name, name_en: null, kind, hidden: false });
const STAGES = [stage("received", "تم الاستلام", "open"), stage("ready", "جاهز", "active"), stage("delivered", "تم التسليم", "done")];
const BRANCHES = [{ id: "b1", name: "وسط البلد" }, { id: "b2", name: "المعادي" }, { id: "b3", name: "أكتوبر" }];
const ticket = (over: Partial<Ticket> = {}) => ({
  id: "t1", tracking_code: "MNT-7K3Q9X2M", customer_name: "منى سالم", customer_phone: "01012345678", device_label: "Lenovo", fault: "الشاشة",
  stage: "received", step: 0, step_key: "received", branch: BRANCHES[1], price: null, moves: [{ id: "ready", how: "forward" }],
  public_note: null, internal_note: null, cancelled: false, created_at: "2026-12-20T09:00:00+00:00", updated_at: null, ...over }) as Ticket;
const page = { stages: STAGES, fields: [], label_from: [], branches: BRANCHES };

function openList(at = "/repairs") {
  render(<MemoryRouter initialEntries={[at]}><RepairsPage /></MemoryRouter>);
  return screen.findByText("MNT-7K3Q9X2M");
}

function openTicket(over: Partial<Ticket> = {}, branches = BRANCHES, history: TicketHistory = { items: [] }) {
  state.get.mockResolvedValue({ ...page, branches, item: ticket(over), prices: [] });
  state.history.mockResolvedValue(history);
  state.messages.mockResolvedValue({ whatsapp: null, lang: "ar", suggested: null, consent: null, items: [] });
  render(<MemoryRouter initialEntries={["/repairs/tickets/t1"]}><Routes><Route path="/repairs/tickets/:ticketId" element={<TicketPage />} /></Routes></MemoryRouter>);
  return screen.findByText("Lenovo");
}

const pick = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

afterEach(() => { cleanup(); vi.clearAllMocks(); state.manage = true; });

describe("a repair ticket's branch", () => {
  it("is on the list, which shows one branch when asked and keeps the stage picked", async () => {
    state.list.mockResolvedValue({ ...page, items: [ticket(), ticket({ id: "t2", tracking_code: "MNT-OLD", branch: null })] });
    await openList("/repairs?stage=ready");
    const table = within(screen.getByRole("table"));
    expect(table.getByText("الفرع")).toBeTruthy();
    expect(table.getByText("المعادي")).toBeTruthy();
    expect(table.getByText("مش متسجل")).toBeTruthy();
    pick("فلتر الفرع", "b2");
    await waitFor(() => expect(state.list).toHaveBeenLastCalledWith({ stage: "ready", branch: "b2", search: "" }));
    pick("فلتر الفرع", "");
    await waitFor(() => expect(state.list).toHaveBeenLastCalledWith({ stage: "ready", search: "" }));
  });

  it("comes after the customer on a phone, and what the ticket waits for after it, each read by itself", async () => {
    const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358);
    try {
      const price = { id: "p", amount: "1850.00", currency: "EGP", note: null, state: "asked", set_by: null, set_at: "", answered_via: null, answered_by: null, answered_at: null } as Ticket["price"];
      state.list.mockResolvedValue({ ...page, items: [ticket(), ticket({ id: "t2", price })] });
      render(<MemoryRouter><RepairsPage /></MemoryRouter>);
      const [plain, waiting] = await screen.findAllByRole("listitem");
      expect(plain.textContent).toContain("منى سالم · المعادي");
      expect(waiting.textContent).toContain("منى سالم · المعادي · مستني رد العميل");
      // Two Arabic names on an English page: without its own direction, each pair would read as one piece, the branch first.
      for (const row of [plain, waiting]) for (const name of ["منى سالم", "المعادي"]) expect(within(row).getByText(name).tagName).toBe("BDI");
    } finally {
      width.mockRestore();
    }
  });

  it("is the one its desk works in when booked, or another of theirs", async () => {
    state.list.mockResolvedValue({ ...page, items: [ticket()] });
    state.create.mockResolvedValue({ ok: true, item: ticket({ id: "t9" }) });
    await openList("/repairs?new=1");
    const select = await screen.findByLabelText<HTMLSelectElement>("الفرع اللي استلم الجهاز");
    expect(select.value).toBe("b1");
    expect([...select.options].map((o) => o.text)).toEqual(["وسط البلد", "أكتوبر"]); // not a branch they don't work in
    pick("الفرع اللي استلم الجهاز", "b3");
    for (const [label, value] of [["اسم العميل", "منى"], ["رقم التليفون", "01012345678"], ["الجهاز", "Dell"], ["العطل", "الشاشة"]]) pick(label, value);
    fireEvent.click(screen.getByRole("button", { name: "إنشاء التذكرة" }));
    await waitFor(() => expect(state.create).toHaveBeenCalledWith(expect.objectContaining({ warehouse_id: "b3" })));
  });

  it("is nowhere in a shop of one branch", async () => {
    state.list.mockResolvedValue({ ...page, branches: [], items: [ticket({ branch: null })] });
    state.create.mockResolvedValue({ ok: true, item: ticket() });
    await openList();
    expect(screen.queryByText("الفرع")).toBeNull();
    expect(screen.queryByLabelText("فلتر الفرع")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /تذكرة جديدة/ }));
    expect(await screen.findByLabelText("اسم العميل")).toBeTruthy();
    expect(screen.queryByLabelText("الفرع اللي استلم الجهاز")).toBeNull();
    cleanup();
    await openTicket({ branch: null }, []);
    expect(screen.queryByText("الفرع")).toBeNull();
  });

  it("changes when the device is sent to another, and a refusal stays in front of the clerk", async () => {
    await openTicket();
    fireEvent.click(screen.getByRole("button", { name: "انقله لفرع تاني" }));
    const select = await screen.findByLabelText<HTMLSelectElement>("الفرع");
    expect([...select.options].map((o) => o.value)).toEqual(["", "b1", "b3"]); // not the one it is in
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "انقل الجهاز" }).disabled).toBe(true);
    pick("الفرع", "b1");
    state.moveBranch.mockRejectedValueOnce(new RepairsError(422, "الفرع ده مش موجود أو موقوف. اختار فرع تاني."));
    fireEvent.click(screen.getByRole("button", { name: "انقل الجهاز" }));
    expect((await screen.findByRole("alert")).textContent).toContain("موقوف");
    state.moveBranch.mockResolvedValue({ ok: true, item: ticket({ branch: BRANCHES[0] }) });
    fireEvent.click(screen.getByRole("button", { name: "انقل الجهاز" }));
    expect(await screen.findByText("وسط البلد")).toBeTruthy();
    expect(state.moveBranch).toHaveBeenLastCalledWith("t1", "b1");
  });

  it("is in the ticket's history when it changes: who, when, from and to, among its stages by time", async () => {
    await openTicket({}, BRANCHES, {
      items: [{ from: "received", to: "ready", name: "جاهز", name_en: null, public_note: null, internal_note: null, user_name: "منى", at: "2026-12-21T10:00:00+00:00" }],
      branches: [{ was: "المعادي", now: "أكتوبر", user_name: "كريم", at: "2026-12-22T10:00:00+00:00" }, { was: null, now: "المعادي", user_name: "منى", at: "2026-12-20T10:00:00+00:00" }],
    });
    const lines = within(await screen.findByRole("list", { name: "سجل التذكرة" })).getAllByRole("listitem").map((line) => line.textContent);
    expect(lines[0]).toContain("الفرع: المعادي ← أكتوبر");
    expect(lines[0]).toMatch(/كريم · .*22/);
    expect(lines[1]).toContain("تم الاستلام ← جاهز");
    expect(lines[2]).toContain("الفرع: مش متسجل ← المعادي");
  });

  it("can be said for an old ticket that has none, and moves no more once the ticket is over or for who only reads", async () => {
    await openTicket({ branch: null });
    expect(screen.getByText("مش متسجل")).toBeTruthy();
    expect(screen.getByRole("button", { name: "حدد الفرع" })).toBeTruthy();
    cleanup();
    await openTicket({ stage: "delivered", step_key: "delivered", moves: [] });
    expect(screen.getByText("المعادي")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "انقله لفرع تاني" })).toBeNull();
    cleanup();
    state.manage = false;
    await openTicket();
    expect(screen.queryByRole("button", { name: "انقله لفرع تاني" })).toBeNull();
  });

  it("is told of a device another branch has, by its whole number: which branch, and nothing to open", async () => {
    state.list.mockResolvedValue({ ...page, branches: [], items: [], elsewhere: { tracking_code: "MNT-7K3Q9X2M", device_label: "Lenovo", stage: "ready", branch: "المعادي" } });
    await openList();
    const note = screen.getByRole("status");
    expect(note.textContent).toBe("الجهاز ده في فرع تاني: المعاديLenovo · MNT-7K3Q9X2M · جاهز");
    expect(within(note).queryByRole("link")).toBeNull();
    expect(screen.queryByText("مفيش تذاكر بالبحث ده")).toBeNull();
  });

  it("says before a device is sent that its ticket closes, and says so once it is, when each branch sees its own", async () => {
    await openTicket({ branch: BRANCHES[0] });
    cleanup();
    state.get.mockResolvedValue({ ...page, item: ticket({ branch: BRANCHES[0] }), prices: [], sees: ["b1", "b3"] });
    render(<MemoryRouter initialEntries={["/repairs/tickets/t1"]}><Routes><Route path="/repairs/tickets/:ticketId" element={<TicketPage />} /></Routes></MemoryRouter>);
    await screen.findByText("Lenovo");
    fireEvent.click(screen.getByRole("button", { name: "انقله لفرع تاني" }));
    const closes = /بعد النقل التذكرة مش هتفتح عندك/;
    pick("الفرع", "b3");
    expect(screen.queryByText(closes)).toBeNull();
    pick("الفرع", "b2");
    expect(screen.getByText(closes)).toBeTruthy();
    state.moveBranch.mockResolvedValue({ item: ticket({ branch: BRANCHES[1] }) });
    const reads = state.get.mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: "انقل الجهاز" }));
    expect(await screen.findByText("الجهاز اتنقل، وتذكرته بقت عند فرع تاني: المعادي")).toBeTruthy();
    expect(screen.getByText("كود التتبع: MNT-7K3Q9X2M")).toBeTruthy(); // to tell the customer
    expect(screen.queryByText("Lenovo")).toBeNull();
    expect(state.get.mock.calls.length).toBe(reads);
  });
});
