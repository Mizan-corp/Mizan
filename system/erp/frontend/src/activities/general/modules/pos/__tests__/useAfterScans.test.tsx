// @vitest-environment jsdom
// F2 right behind a scan: the payment has that product in it, however long its answer takes.
import { useState } from "react";
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useAfterScans } from "../hooks/useAfterScans";

const paid = vi.fn();
let till: { scan: (name: string) => (found: boolean) => Promise<void>; pay: () => void; clear: () => void };
function Till() {
  const [cart, setCart] = useState<string[]>([]);
  const scans = useAfterScans((what: "pay") => paid(what, cart));
  till = {
    pay: () => scans.after("pay"),
    clear: () => { scans.drop(); setCart([]); },
    scan(name) {
      let answer!: (found: boolean) => void;
      const asked = new Promise<boolean>((r) => { answer = r; });
      void scans.scanning(async (dropped) => {
        const found = (await asked) && !dropped();
        if (found) setCart((c) => [...c, name]);
        return found;
      });
      return (found) => act(async () => answer(found));
    },
  };
  return <p>{scans.waiting ? "waiting" : "ready"}</p>;
}
beforeEach(() => { paid.mockClear(); render(<Till />); });
afterEach(cleanup);

it("pays at once when nothing is being looked up", () => {
  act(() => till.pay());
  expect(paid).toHaveBeenCalledWith("pay", []);
});

it("waits for every scan, and pays once for the cart they made", async () => {
  const rice = till.scan("rice"), tea = till.scan("tea");
  act(() => { till.pay(); till.pay(); });
  expect(screen.getByText("waiting")).toBeTruthy();
  await tea(true);
  expect(paid).not.toHaveBeenCalled();
  await rice(true);
  expect(paid.mock.calls).toEqual([["pay", ["tea", "rice"]]]);
  expect(screen.getByText("ready")).toBeTruthy();
});

it("doesn't pay when one of them added nothing, until asked again", async () => {
  const rice = till.scan("rice"), unknown = till.scan("?");
  act(() => till.pay());
  await unknown(false);
  await rice(true);
  expect(paid).not.toHaveBeenCalled();
  act(() => till.pay());
  expect(paid.mock.calls).toEqual([["pay", ["rice"]]]);
});

it("forgets the scans a cleared cart was waiting for, and still waits for the next cart's", async () => {
  const rice = till.scan("rice");
  act(() => { till.pay(); till.clear(); });
  expect(screen.getByText("ready")).toBeTruthy();
  const tea = till.scan("tea");
  act(() => till.pay());
  await rice(true);
  expect(paid).not.toHaveBeenCalled();
  await tea(true);
  expect(paid.mock.calls).toEqual([["pay", ["tea"]]]);
});
