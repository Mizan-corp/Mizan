// @vitest-environment jsdom
// The reader types like a keyboard: what tells a scan from a person is its speed.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

vi.mock("@/lib/sound", () => ({ sound: { scan: vi.fn() } }));
import { useBarcodeScanner } from "../hooks/useBarcodeScanner";

const onScan = vi.fn();
function Till() {
  useBarcodeScanner({ onScan });
  return <><input aria-label="box" /><input aria-label="qty" data-quantity-input="true" /></>;
}
let now = 1000;
beforeEach(() => { onScan.mockClear(); vi.spyOn(performance, "now").mockImplementation(() => now); render(<Till />); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

const press = (field: string, key: string, after: number) => {
  now += after;
  screen.getByLabelText(field).dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
};
const scan = (field: string, code: string) => { [...code].forEach((k, i) => press(field, k, i ? 8 : 400)); press(field, "Enter", 8); };

it("keeps a scan's first digit after a single key, such as + on the cart", () => {
  press("box", "+", 400); // the old code dropped the digit after it: 221000000039, an unknown item
  scan("box", "6221000000039");
  expect(onScan).toHaveBeenCalledWith("6221000000039");
});

it("isn't a scan when a person types", () => {
  for (const k of ["6", "2", "2", "1", "Enter"]) press("box", k, 120);
  expect(onScan).not.toHaveBeenCalled();
});

it("a quantity typed fast stays a quantity; a barcode there is a scan", () => {
  scan("qty", "125");
  expect(onScan).not.toHaveBeenCalled();
  scan("qty", "6221000000039");
  expect(onScan).toHaveBeenCalledWith("6221000000039");
});
