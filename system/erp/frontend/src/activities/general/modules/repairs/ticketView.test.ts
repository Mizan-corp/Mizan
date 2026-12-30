import { describe, expect, it } from "vitest";
import type { Stage } from "@app/framework/stages";
import type { Ticket, TicketPrice } from "./api";
import { handOver, ladderOf, nextStep, typedAmount } from "./ticketView";

describe("typedAmount", () => {
  it("reads an amount as people type it, and never rounds one", () => {
    for (const [typed, amount] of [["1850", "1850"], [" 1,850.5 ", "1850.5"], ["١٨٥٠", "1850"], ["١٬٨٥٠٫٥٠", "1850.5"], ["۲۵۰", "250"]]) {
      expect(typedAmount(typed), typed).toBe(amount);
    }
    // A comma is the decimal point unless it groups thousands: «33,5» was saved as 335, and asked of the customer.
    for (const [typed, amount] of [["33,5", "33.5"], ["٣٣,٥", "33.5"], ["٣٣٬٥", "33.5"], ["1850,50", "1850.5"], ["1,850", "1850"],
      ["1,234,567.89", "1234567.89"]]) {
      expect(typedAmount(typed), typed).toBe(amount);
    }
    // No group of thousands starts with 0, so this comma is the decimal point: never 500.
    for (const [typed, amount] of [["0,50", "0.5"], ["٠٫٥", "0.5"], ["0,500", "0.5"], ["0,500.00", null], ["00,500", "0.5"], ["012,500", "12.5"]]) {
      expect(typedAmount(typed!), typed!).toBe(amount);
    }
    for (const typed of ["1,2,3", "12,34,567", "1,8500", "1.850,5"]) expect(typedAmount(typed), typed).toBeNull();
    for (const typed of ["", "0", "0.00", "-5", "10.555", "abc", "12345678901", "1.2.3"]) expect(typedAmount(typed), typed).toBeNull();
  });
});

describe("handOver", () => {
  const ladder = [{ id: "declined", kind: "active" }, { id: "repairing", kind: "active" }, { id: "delivered", kind: "done" }, { id: "unrepaired", kind: "done" }] as Stage[];
  const at = (stage: string, purpose: TicketPrice["purpose"]) =>
    ({ stage, step_key: stage, cancelled: false, moves: [{ id: "delivered", how: "forward" }, { id: "unrepaired", how: "forward" }], price: { state: "approved", purpose } }) as unknown as Ticket;
  it("ends a repair as delivered, and an inspection as handed over unrepaired where the shop has that stage", () => {
    expect(handOver(at("declined", "repair"), ladder)).toEqual({ stage: ladder[2], next: false });
    expect(handOver(at("repairing", "repair"), ladder)).toEqual({ stage: ladder[2], next: true });
    // The repair was refused: nothing is left to do on it, whatever stages come before. Until then one may follow.
    const refused = [{ purpose: "inspection", state: "approved" }, { purpose: "repair", state: "declined" }] as TicketPrice[];
    expect(handOver(at("declined", "inspection"), ladder, refused)).toEqual({ stage: ladder[3], next: true });
    expect(handOver(at("declined", "inspection"), ladder, refused.slice(0, 1))).toEqual({ stage: ladder[3], next: false });
    expect(handOver(at("repairing", "inspection"), ladder)).toEqual({ stage: ladder[3], next: true });
    expect(handOver(at("declined", "inspection"), ladder.slice(0, 3), refused)).toEqual({ stage: ladder[2], next: true });
    expect(handOver(at("unrepaired", "inspection"), ladder)).toBeNull();
  });
  it("counts from a hidden stage the ticket still stands at", () => {
    const stages = ladder.map((s, i) => ({ ...s, hidden: i < 2 }));
    expect(ladderOf(stages, "repairing").map((s) => s.id)).toEqual(["repairing", "delivered", "unrepaired"]);
    expect(ladderOf(stages, undefined).map((s) => s.id)).toEqual(["delivered", "unrepaired"]);
    expect(handOver(at("repairing", "repair"), stages)).toEqual({ stage: stages[2], next: true });
  });
});

describe("nextStep", () => {
  const stages = [{ id: "received", kind: "open" }, { id: "ready", kind: "ready" }, { id: "delivered", kind: "done" }] as Stage[];
  const at = (stage: string, price?: TicketPrice["state"], moves = [{ id: "x" }]) =>
    ({ stage, step_key: stage, cancelled: false, moves, price: price ? { state: price } : null }) as unknown as Ticket;
  const all = () => true;
  const without = (denied: string) => (p: string) => p !== denied;

  it("is the price, then the message, then the answer, then the stage", () => {
    expect(nextStep(at("received"), stages, true, all)).toBe("price");
    expect(nextStep(at("received", "asked"), stages, true, all)).toBe("message");
    expect(nextStep(at("received", "asked"), stages, false, all)).toBe("answer");
    expect(nextStep(at("received", "approved"), stages, false, all)).toBe("stage");
    expect(nextStep(at("received", "declined"), stages, false, all)).toBe("stage");
    expect(nextStep(at("ready", "approved"), stages, true, all)).toBe("message");
  });
  it("passes over what this person can't do, and what a finished ticket no longer needs", () => {
    expect(nextStep(at("received"), stages, false, without("repairs:price"))).toBe("stage");
    expect(nextStep(at("received", "asked"), stages, false, without("repairs:manage"))).toBeNull();
    expect(nextStep(at("delivered"), stages, false, all)).toBeNull(); // it may go back, and nothing is left to do
    expect(nextStep(at("delivered", undefined, []), stages, true, all)).toBe("message");
  });
});
