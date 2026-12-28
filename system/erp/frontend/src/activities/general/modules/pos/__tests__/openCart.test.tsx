// @vitest-environment jsdom
// The cart being rung up outlives its page, and is never shown twice nor after it was sold.
import { useState } from "react";
import { act, cleanup, render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const onDevice = vi.hoisted(() => new Set<string>());
vi.mock("@app/lib/offline", () => ({ getSale: async (id: string) => (onDevice.has(id) ? { id } : undefined) }));

import { forgetCart, type OpenCart, useOpenCart } from "../openCart";

type Bill = { cart: string[] };
/** The browser's locks, as far as the cart needs them: one holder, the others wait in line. */
function fakeLocks() {
  let last = Promise.resolve();
  return {
    request: (_: string, { signal }: { signal: AbortSignal }, work: () => Promise<void>) => {
      const turn = last.then(() => (signal.aborted ? undefined : work()));
      last = turn.catch(() => undefined) as Promise<void>;
      return turn;
    },
  };
}
/** A till: its cart, and what was brought back to it. */
function till(cart: string[]) {
  const back = vi.fn<(open: OpenCart<Bill>) => void>();
  let pay: (localId: string) => void = () => {};
  let set: (items: string[]) => void = () => {};
  function Till() {
    const [items, setItems] = useState(cart);
    set = setItems;
    pay = useOpenCart<Bill>("u1", { cart: items }, items.length > 0, (open) => { back(open); setItems(open.bill.cart); });
    return null;
  }
  const view = render(<Till />);
  return { back, pay: (id: string) => pay(id), set: (items: string[]) => act(() => set(items)), close: () => view.unmount() };
}
const kept = () => JSON.parse(localStorage.getItem("mizan.open_cart|u1") ?? "null") as OpenCart<Bill> | null;
const settled = () => act(async () => { await new Promise((r) => setTimeout(r, 20)); });

beforeEach(() => { vi.stubGlobal("navigator", Object.assign(Object.create(navigator), { locks: fakeLocks() })); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); sessionStorage.clear(); onDevice.clear(); });

describe("the open cart", () => {
  it("comes back after a reload, and is gone once it is emptied", async () => {
    const first = till([]);
    await settled();
    first.set(["a", "b"]);
    first.close();
    const second = till([]);
    await waitFor(() => expect(second.back).toHaveBeenCalledWith({ bill: { cart: ["a", "b"] } }));
    second.set([]);
    expect(kept()).toBeNull();
  });

  it("doesn't come back once its sale is on the device: that is told of there", async () => {
    const first = till(["a"]);
    await settled();
    first.pay("sale-1");
    onDevice.add("sale-1");
    first.close();
    const second = till([]);
    await settled();
    expect(second.back).not.toHaveBeenCalled();
    expect(kept()).toBeNull();
  });

  it("comes back with its sale's key when the device didn't keep the sale", async () => {
    const first = till(["a"]);
    await settled();
    first.pay("sale-1");
    first.close();
    const second = till([]);
    await waitFor(() => expect(second.back).toHaveBeenCalledWith({ bill: { cart: ["a"] }, localId: "sale-1" }));
    expect(kept()?.localId).toBe("sale-1"); // and still after another reload
    second.set(["a", "b"]);
    expect(kept()).toEqual({ bill: { cart: ["a", "b"] } }); // another cart, another sale
  });

  it("isn't shown in a second tab until the first is gone, nor after its sale was told of there", async () => {
    const first = till(["a"]);
    await settled();
    const second = till([]);
    await settled();
    expect(second.back).not.toHaveBeenCalled();
    second.set(["z"]);
    expect(kept()?.bill.cart).toEqual(["a"]);
    first.pay("sale-1");
    forgetCart("u1", "sale-1");
    first.close();
    await settled();
    expect(second.back).not.toHaveBeenCalled();
    expect(kept()?.bill.cart).toEqual(["z"]);
  });

  it("stays with its own tab where the browser has no locks", async () => {
    vi.stubGlobal("navigator", Object.assign(Object.create(navigator), { locks: undefined }));
    till(["a"]);
    await settled();
    expect(kept()).toBeNull();
    expect(sessionStorage.getItem("mizan.open_cart|u1")).toContain("a");
  });
});
