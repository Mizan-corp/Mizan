// @vitest-environment jsdom
// The device's password on its ticket: only that it is kept, then itself for who may, one press at a time; typed later or changed
// while the ticket is open; and the window that ends the ticket says it goes.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { FieldDef } from "@app/lib/workspace";
import type { RepairsClient, Ticket } from "../api";

const state = vi.hoisted(() => ({ may: [] as string[] }));
vi.mock("@/stores/auth", () => ({
  useAuth: (sel: (s: { can: (p: string) => boolean }) => unknown) => sel({ can: (p) => p.split("|").some((one) => state.may.includes(one)) }),
}));

import { PrivateValue, usePrivate } from "./Private";
import StageDialog from "./StageDialog";

const PASSWORD: FieldDef = { key: "device_password", label: "باسورد الجهاز", type: "text", sensitive: true, opens_with: ["repairs:manage"], kept_until: "closed" };
const OWN: FieldDef = { key: "card", label: "رقم البطاقة", type: "choice", sensitive: true, options: [{ value: "a", label: "أصلية" }] };
const TICKET = { id: "t1", extra: { device_password: "••••", card: "••••" } } as unknown as Ticket;
const calls = { openPrivate: vi.fn(), writePrivate: vi.fn(), history: vi.fn(), setStage: vi.fn() };
const api = calls as unknown as RepairsClient;
const show = (field: FieldDef, over: { ticket?: Ticket; onSaved?: (ticket: Ticket) => void } = {}) => render(<PrivateValue field={field} ticket={TICKET} api={api} {...over} />);
const press = (name: string) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });

beforeEach(() => {
  state.may = ["repairs:manage"];
  calls.openPrivate.mockResolvedValue({ value: "2468" });
  calls.history.mockResolvedValue({ items: [] });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("opens on a press, and asks again after it is hidden", async () => {
  show(PASSWORD);
  expect(screen.getByText("••••")).toBeTruthy();
  expect(calls.openPrivate).not.toHaveBeenCalled();
  await press("وريني باسورد الجهاز");
  expect(calls.openPrivate).toHaveBeenCalledWith("t1", "device_password");
  expect(screen.getByText("2468")).toBeTruthy();
  await press("اخفي باسورد الجهاز");
  expect(screen.queryByText("2468")).toBeNull();
  await press("وريني باسورد الجهاز");
  expect(calls.openPrivate).toHaveBeenCalledTimes(2);
});

it("is there for who may, by the field, and says it is private to the rest", async () => {
  show(OWN);
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.getByText("(سرّي)")).toBeTruthy();
  cleanup();
  state.may = ["privacy"];
  calls.openPrivate.mockResolvedValue({ value: "a" });
  show(OWN);
  await press("وريني رقم البطاقة");
  expect(screen.getByText("أصلية")).toBeTruthy();
});

it("says why it didn't open", async () => {
  calls.openPrivate.mockRejectedValue(new Error("مفيش حاجة محفوظة هنا"));
  show(PASSWORD);
  await press("وريني باسورد الجهاز");
  expect(screen.getByRole("alert").textContent).toBe("مفيش حاجة محفوظة هنا");
});

it("is typed on an open ticket that came without it, and changed without being read", async () => {
  const saved = vi.fn(), empty = { ...TICKET, extra: {} } as Ticket;
  calls.writePrivate.mockResolvedValue({ ok: true, item: TICKET });
  show(PASSWORD, { ticket: empty, onSaved: saved });
  expect(screen.getByText("مش مكتوب")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /وريني/ })).toBeNull();
  await press("اكتب باسورد الجهاز");
  expect(document.activeElement).toBe(screen.getByLabelText("باسورد الجهاز"));
  await press("احفظ");
  expect(screen.getByRole("alert").textContent).toBe("اكتبه الأول.");
  expect(calls.writePrivate).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("باسورد الجهاز"), { target: { value: "1379" } });
  await press("احفظ");
  expect(calls.writePrivate).toHaveBeenCalledWith("t1", "device_password", "1379");
  expect(saved).toHaveBeenCalledWith(TICKET);
  cleanup();
  show(PASSWORD, { onSaved: saved });
  await press("غيّر باسورد الجهاز");
  expect(screen.getByLabelText<HTMLInputElement>("باسورد الجهاز").value).toBe("");
  await press("إلغاء");
  expect(screen.getByText("••••")).toBeTruthy();
  expect(calls.openPrivate).not.toHaveBeenCalled();
  cleanup();
  show(PASSWORD); // the ticket is over
  expect(screen.queryByRole("button", { name: /غيّر/ })).toBeNull();
});

it("has a line only where one is kept or may be typed", () => {
  const lines = (ticket: Ticket, writes: boolean) => {
    let out: string[] = [];
    const Probe = () => { out = usePrivate([PASSWORD, OWN, { ...PASSWORD, key: "old", hidden: true }], ticket, writes).map((f) => f.key); return null; };
    render(<Probe />);
    return out;
  };
  expect(lines(TICKET, false)).toEqual(["device_password", "card"]);
  expect(lines({ ...TICKET, extra: {} } as Ticket, true)).toEqual(["device_password"]); // the shop's own takes `privacy`
  expect(lines({ ...TICKET, extra: {} } as Ticket, false)).toEqual([]);
});

it("goes when the device does, and the window that hands it over says so first", () => {
  const stage = (id: string, name: string, kind: string) => ({ id, name, name_en: null, kind, hidden: false });
  const ticket = { id: "t1", tracking_code: "MNT-7K2M9QXA", device_label: "Lenovo", stage: "repairing", extra: { device_password: "••••", card: "••••" },
    moves: [{ id: "ready", how: "forward" }, { id: "delivered", how: "forward" }], public_note: null, internal_note: null } as unknown as Ticket;
  render(<StageDialog ticket={ticket} fields={[PASSWORD, OWN]} stages={[stage("repairing", "جاري الإصلاح", "active"), stage("ready", "جاهز", "active"),
    stage("delivered", "تم التسليم", "done")] as never[]} api={api} onSaved={vi.fn()} onClose={vi.fn()} />);
  fireEvent.click(screen.getByLabelText("جاهز"));
  expect(screen.queryByText(/هيتمسح/)).toBeNull();
  fireEvent.click(screen.getByLabelText("تم التسليم"));
  expect(screen.getByText("هيتمسح من التذكرة: باسورد الجهاز.")).toBeTruthy();
});
