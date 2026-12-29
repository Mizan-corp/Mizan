// @vitest-environment jsdom
// What a reader types reaches the page as one code, however slowly its keys come: never its end alone.
import { useRef } from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { barcodeAtEnd, useBarcodeReader } from "../barcodeReader";

const CODE = "6221000000039";
const onScan = vi.fn(), pressed = vi.fn();
function Page({ enabled = true }: { enabled?: boolean }) {
  useBarcodeReader(onScan, { enabled });
  return <button type="button" onKeyDown={(e) => { if (e.key === "Enter") pressed(); }}>done</button>;
}
let now = 5000;
beforeEach(() => { onScan.mockClear(); pressed.mockClear(); });
afterEach(cleanup);

const press = (key: string, after: number) => {
  now += after;
  const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
  Object.defineProperty(event, "timeStamp", { value: now });
  screen.getByRole("button").dispatchEvent(event);
};
const scan = (gap: (i: number) => number) => [...CODE, "Enter"].forEach((k, i) => press(k, i ? gap(i) : 12_000));

it.each([60, 80, 100, 150, 400])("one pause of %i ms, wherever it falls, even before Enter", (pause) => {
  render(<Page />);
  for (let at = 1; at <= CODE.length; at++) scan((i) => (i === at ? pause : 8));
  expect(onScan.mock.calls).toEqual(Array(CODE.length).fill([CODE, true]));
  expect(pressed).not.toHaveBeenCalled();
});

it("every key in the middle slow, 60 to 150 ms, scan after scan", () => {
  render(<Page />);
  for (let n = 0; n < 5; n++) scan((i) => (i > 3 && i < 10 ? 60 + ((i * 37 + n * 13) % 91) : 8));
  expect(onScan.mock.calls).toEqual(Array(5).fill([CODE, true]));
});

it("after a long pause it is still the whole code, and says it isn't sure", () => {
  render(<Page />);
  for (let at = 1; at <= CODE.length; at++) scan((i) => (i === at ? 2500 : 8));
  expect(onScan.mock.calls).toEqual(Array(CODE.length).fill([CODE, false]));
  expect(pressed).not.toHaveBeenCalled();
});

it("a key pressed by itself long before is not part of the next code, nor is a space on a button", () => {
  render(<Page />);
  press("+", 3000);
  scan(() => 8);
  press(" ", 3000);
  [...CODE, "Enter"].forEach((k) => press(k, 8));
  expect(onScan.mock.calls).toEqual([[CODE, true], [CODE, true]]);
});

it("a code begun before the page was ready isn't sure, and presses nothing", () => {
  const { rerender } = render(<Page enabled={false} />);
  [...CODE.slice(0, 5)].forEach((k) => press(k, 100));
  rerender(<Page />);
  [...CODE.slice(5), "Enter"].forEach((k) => press(k, 100));
  expect(onScan.mock.calls).toEqual([[CODE, false]]);
  expect(pressed).not.toHaveBeenCalled();
  scan(() => 100);
  expect(onScan).toHaveBeenLastCalledWith(CODE, true);
});

describe("with a scan box", () => {
  const undone = vi.fn();
  function Till({ enabled = true }: { enabled?: boolean }) {
    const box = useRef<HTMLInputElement>(null);
    useBarcodeReader(onScan, { box, enabled });
    return (
      <>
        <input aria-label="box" ref={box} />
        <input aria-label="qty" data-cart-number="true" defaultValue="1" onKeyDown={(e) => { if (e.key === "Escape") { undone(); e.currentTarget.value = "1"; } }} />
        <input aria-label="doctor" />
        <button type="button">card</button>
      </>
    );
  }
  const field = (name: string) => screen.getByLabelText<HTMLInputElement>(name);
  const focus = (name: string) => { field(name).focus(); field(name).select(); };
  /** A key as the browser gives it: to what has the focus, then its character to what has it afterwards. */
  const key = (k: string, after = 8) => {
    now += after;
    const event = new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true });
    Object.defineProperty(event, "timeStamp", { value: now });
    document.activeElement!.dispatchEvent(event);
    const at = document.activeElement;
    if (!event.defaultPrevented && at instanceof HTMLInputElement) {
      if (k.length === 1) at.setRangeText(k, at.selectionStart ?? 0, at.selectionEnd ?? 0, "end");
      if (k === "Backspace") at.setRangeText("", at.value.length - 1, at.value.length, "end");
    }
    return event;
  };
  const type = (text: string, gap: (i: number) => number = () => 8) => [...text].forEach((k, i) => key(k, gap(i)));
  beforeEach(() => { now += 20_000; undone.mockClear(); });

  it("the box holds the whole code, whatever the pauses", () => {
    render(<Till />); focus("box");
    type(CODE, (i) => (i > 3 && i < 10 ? 60 + i * 9 : 8)); expect(key("Enter").defaultPrevented).toBe(true);
    expect(onScan).toHaveBeenLastCalledWith(CODE, true, undefined);
    field("box").value = "";
    type(CODE, (i) => (i === 8 ? 2400 : 8)); key("Enter");
    expect(onScan).toHaveBeenLastCalledWith(CODE, false, undefined);
    field("box").value = "";
    type("٦٢٢١٠٠٠٠٠٠٠٣٩"); key("Enter");
    expect(onScan).toHaveBeenLastCalledWith(CODE, true, undefined);
  });

  it("a quantity before the code stays with it, and a key taken back is gone", () => {
    render(<Till />); focus("box");
    type("2.5*", () => 300); type(CODE); key("Enter");
    expect(onScan).toHaveBeenLastCalledWith(`2.5*${CODE}`, true, undefined);
    field("box").value = "";
    key("5"); key("Backspace", 400); type(CODE, (i) => (i ? 8 : 400)); key("Enter");
    expect(onScan).toHaveBeenLastCalledWith(CODE, true, undefined);
  });

  it("behind something left in the box, it is offered too: after 10 seconds, or by its check digit", () => {
    render(<Till />); focus("box");
    type("تلاجة"); type("TV-55", (i) => (i ? 8 : 12_000)); key("Enter");
    expect(onScan).toHaveBeenLastCalledWith("تلاجةTV-55", true, "TV-55");
    field("box").value = "";
    type("شاي"); type("6221000000041", (i) => (i ? 8 : 500)); key("Enter");
    expect(onScan).toHaveBeenLastCalledWith("شاي6221000000041", true, "6221000000041");
  });

  it("with no field focused, the first key goes to the box, over what a search left there", () => {
    render(<Till />); focus("box"); type("شاي");
    screen.getByText("card").focus();
    type(CODE, (i) => (i === 6 ? 900 : 8)); key("Enter");
    expect(onScan.mock.calls).toEqual([[CODE, true, undefined]]);
  });

  it("the cart's keys and a button's stay theirs, right after a search too", () => {
    render(<Till />); focus("box"); type("شاي");
    screen.getByText("card").focus();
    for (const k of ["+", "-", "*", "/", " ", "Enter"]) expect(key(k).defaultPrevented).toBe(false);
    expect(document.activeElement).toBe(screen.getByText("card"));
    expect(onScan).not.toHaveBeenCalled();
  });

  it("a code begun while a window was in front is whole, and isn't sure", () => {
    const { rerender } = render(<Till enabled={false} />); screen.getByText("card").focus();
    type(CODE.slice(0, 8));
    rerender(<Till />);
    type(CODE.slice(8)); key("Enter");
    expect(onScan.mock.calls).toEqual([[CODE, false, undefined]]);
  });

  it("a quantity stays a quantity; a barcode there is a scan, however slow, and is undone", () => {
    render(<Till />); focus("qty"); type("125");
    expect(key("Enter").defaultPrevented).toBe(false);
    focus("qty"); type(CODE, () => 120); key("Enter");
    expect(undone).toHaveBeenCalledOnce();
    expect(onScan.mock.calls).toEqual([[CODE, true, undefined]]);
  });

  it("a barcode behind the number in a cart field is offered by itself too", () => {
    render(<Till />); focus("qty"); type("25"); key("Enter");
    type(CODE); key("Enter");
    expect(onScan.mock.calls).toEqual([[`25${CODE}`, true, CODE]]);
  });

  it("what is written in any other field is its own, but not a barcode: that comes out of it", () => {
    render(<Till />); focus("doctor"); type("د. أحمد 01012345678");
    expect(key("Enter").defaultPrevented).toBe(false);
    field("doctor").value = "";
    type("د. أحمد"); type("6221000000041", () => 120); key("Enter");
    expect(onScan.mock.calls).toEqual([["6221000000041", true]]);
    expect(field("doctor").value).toBe("د. أحمد");
  });
});

it("a printed barcode is found behind a name, whole or not at all", () => {
  expect(barcodeAtEnd("شاي6221000000041")).toBe("6221000000041");
  expect(barcodeAtEnd("cola036000291452")).toBe("036000291452");
  expect(barcodeAtEnd("شاي6221000000042")).toBeNull(); // its check digit is wrong
  expect(barcodeAtEnd("996221000000041")).toBeNull(); // the end of a longer number
  for (const text of ["", "شاي", "SKU12345678", "01012345678", "6221000000041 شاي"]) expect(barcodeAtEnd(text)).toBeNull();
});
