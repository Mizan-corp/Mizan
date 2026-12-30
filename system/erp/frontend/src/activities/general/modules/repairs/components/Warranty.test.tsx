// @vitest-environment jsdom
// The warranty on a repair: asked for only by a shop that gives one, in the window that hands the device over, and one line on the ticket since.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { date, daysFrom, today } from "@/lib/format";
import type { RepairsClient, Ticket } from "../api";
import StageDialog from "./StageDialog";
import { WarrantyDialog, WarrantyLine } from "./Warranty";

const calls = { setStage: vi.fn(), history: vi.fn(), setWarranty: vi.fn() };
const api = calls as unknown as RepairsClient;
const stage = (id: string, name: string, kind: string) => ({ id, name, name_en: null, kind, hidden: false });
const STAGES = [stage("ready", "جاهز", "active"), stage("delivered", "تم التسليم", "done"), stage("unrepaired", "دون إصلاح", "done")] as never[];
const PRICE = { id: "p1", amount: "650.00", currency: "EGP", purpose: "repair", state: "approved" } as Ticket["price"];
const ticket = (over: Partial<Ticket> = {}) => ({
  id: "t1", tracking_code: "MNT-7K2M9QXA", device_label: "Lenovo", stage: "ready", price: PRICE, warranty: null, warranty_days: 30,
  moves: [{ id: "delivered", how: "forward" }, { id: "unrepaired", how: "forward" }], public_note: null, internal_note: null, ...over }) as Ticket;
const until = (days: number, from = today()) => `لحد ${date(daysFrom(from, days))}`;
const box = () => screen.queryByLabelText<HTMLInputElement>("ضمان التصليح (بالأيام)");
const type = (days: string) => fireEvent.change(box()!, { target: { value: days } });
const onSaved = vi.fn(), onClose = vi.fn();

function open(over: Partial<Ticket> = {}) {
  render(<StageDialog ticket={ticket(over)} stages={STAGES} api={api} onSaved={onSaved} onClose={onClose} />);
}
const pick = (name: string) => fireEvent.click(screen.getByLabelText(name));
const save = () => fireEvent.click(screen.getByRole("button", { name: "حفظ المرحلة" }));

beforeEach(() => {
  localStorage.setItem("mizan.locale", "ar");
  calls.history.mockResolvedValue({ items: [] });
  calls.setStage.mockResolvedValue({ ok: true, item: ticket() });
  calls.setWarranty.mockResolvedValue({ ok: true, item: ticket() });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("the box at the handover", () => {
  it("starts from the shop's usual length, and says the last day it covers as it is typed", async () => {
    open();
    expect(box()).toBeNull();
    pick("تم التسليم");
    expect(box()!.value).toBe("30");
    expect(screen.getByText(until(30))).toBeTruthy();
    type("٩٠");
    expect(screen.getByText(until(90))).toBeTruthy();
    save();
    await waitFor(() => expect(calls.setStage).toHaveBeenCalledWith("t1", expect.objectContaining({ stage: "delivered", warranty_days: 90 })));
  });

  it("gives none when it is emptied, and isn't sent while what is in it is no length", async () => {
    open();
    pick("تم التسليم");
    for (const wrong of ["0", "3651", "شهر"]) {
      type(wrong);
      expect(screen.getByText("اكتب رقم من 1 لـ 3650.")).toBeTruthy();
      save();
      expect(document.activeElement).toBe(box());
    }
    expect(calls.setStage).not.toHaveBeenCalled();
    type("");
    expect(screen.getByText("من غير ضمان")).toBeTruthy();
    save();
    await waitFor(() => expect(calls.setStage).toHaveBeenCalledWith("t1", expect.objectContaining({ warranty_days: null })));
  });

  it("isn't there in a shop with no usual length, for a device nobody repaired, nor after a refused price", () => {
    const nothing = [{ warranty_days: null }, { price: { ...PRICE!, purpose: "inspection" as const } }, { price: { ...PRICE!, state: "declined" as const } }];
    for (const over of nothing) {
      open(over);
      pick("تم التسليم");
      expect(box()).toBeNull();
      cleanup();
    }
    open();
    pick("دون إصلاح");
    expect(box()).toBeNull();
    save();
    expect(calls.setStage.mock.calls[0][1]).not.toHaveProperty("warranty_days");
  });
});

describe("the ticket's line", () => {
  const line = (warranty: Ticket["warranty"], onChange?: () => void) => render(<WarrantyLine ticket={ticket({ warranty })} onChange={onChange} />).container.textContent;

  it("says how long, or that it ended, and offers one where none was given to who may write it", () => {
    const day = date("2027-03-31");
    expect(line({ days: 30, until: "2027-03-31", over: false }, vi.fn())).toBe(`في الضمان لحد ${day}غيّر الضمان`);
    cleanup();
    expect(line({ days: 30, until: "2027-03-31", over: true })).toBe(`الضمان خلص يوم ${day}`);
    cleanup();
    expect(line({ days: null, until: null, over: false }, vi.fn())).toBe("من غير ضماناكتب ضمان");
    cleanup();
    for (const nothing of [null, { days: null, until: null, over: false }]) {
      expect(line(nothing)).toBe("");
      cleanup();
    }
  });

  it("is put right from the day the device was handed over", async () => {
    const { getByText } = render(<WarrantyDialog ticket={ticket({ warranty: { days: 30, until: "2026-03-31", over: true } })} handedOver="2026-03-01" api={api} onSaved={onSaved} onClose={onClose} />);
    expect(box()!.value).toBe("30");
    type("60");
    expect(getByText(until(60, "2026-03-01"))).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(calls.setWarranty).toHaveBeenCalledWith("t1", 60));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
  });
});
