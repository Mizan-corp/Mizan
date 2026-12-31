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
        <input aria-label="cash" data-cart-number="typed" onKeyDown={(e) => { if (e.key === "Escape") e.currentTarget.value = ""; }} />
        <input aria-label="doctor" />
        <input aria-label="person" pattern="[23]\d{0,13}" />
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

  it("scanned over an amount being typed, the amount stays and the code is a scan", () => {
    render(<Till />); focus("cash"); type("3006221000000041"); key("Enter");
    expect(onScan.mock.calls).toEqual([["3006221000000041", true, "6221000000041"]]);
    expect(field("cash").value).toBe("300");
    field("cash").value = "";
    for (const amount of ["12500.50", "12500,50", "99999.9"]) {
      focus("cash"); type(amount); expect(key("Enter").defaultPrevented).toBe(false);
      field("cash").value = "";
    }
    expect(onScan).toHaveBeenCalledOnce();
  });

  it("an EAN-8 over an amount: the amount comes back once a product has the code, as one number in ten ends like one", () => {
    render(<Till />); focus("cash"); type("50096385074"); key("Enter");
    expect(onScan).toHaveBeenLastCalledWith("50096385074", true, "96385074", expect.any(Function));
    expect(field("cash").value).toBe("");
    onScan.mock.lastCall![3]();
    expect(field("cash").value).toBe("500");
    focus("cash"); type("96385074"); key("Enter"); // over the whole box: there was no amount
    expect(onScan).toHaveBeenLastCalledWith("96385074", true, undefined);
  });

  it("a shop's own code, with letters, over an amount; a letter by itself is no code", () => {
    render(<Till />); focus("cash"); type("500MZ-100"); key("Enter");
    expect(onScan).toHaveBeenLastCalledWith("500MZ-100", true, "MZ-100");
    expect(field("cash").value).toBe("500");
    focus("cash"); type("MZ-100"); key("Enter");
    expect(onScan).toHaveBeenLastCalledWith("MZ-100", true, undefined);
    onScan.mockClear(); focus("cash"); type("12x");
    expect(key("Enter").defaultPrevented).toBe(false);
    expect(onScan).not.toHaveBeenCalled();
  });

  it("under a window, a printed barcode is told of, and what is typed isn't", () => {
    const lost = vi.fn();
    const Under = () => { useBarcodeReader(onScan, { box: useRef(null), enabled: false, onLost: lost }); return <><button type="button">card</button><input aria-label="name" /></>; };
    render(<Under />); screen.getByText("card").focus();
    type("12345678"); key("Enter");
    expect(lost).not.toHaveBeenCalled();
    type("6221000000041"); expect(key("Enter").defaultPrevented).toBe(true);
    expect(lost).toHaveBeenCalledOnce();
    focus("name"); type("6221000000041"); key("Enter"); // the window's own field
    expect(lost).toHaveBeenCalledOnce();
    expect(onScan).not.toHaveBeenCalled();
  });

  it("an amount, then the next customer's scan right after it, are two things", () => {
    render(<Till />); focus("cash"); type("200"); key("F2"); focus("box"); type("6221000000041"); key("Enter");
    expect(onScan).toHaveBeenLastCalledWith("6221000000041", true, undefined);
    field("box").value = "";
    focus("cash"); type("200"); focus("box"); type("6221000000041"); key("Enter"); // a button pressed, no key
    expect(onScan).toHaveBeenLastCalledWith("2006221000000041", false, "6221000000041");
  });

  it("what is written in any other field is its own, but not a barcode: that comes out of it", () => {
    render(<Till />); focus("doctor"); type("د. أحمد 01012345678");
    expect(key("Enter").defaultPrevented).toBe(false);
    field("doctor").value = "";
    type("د. أحمد"); type("6221000000041", () => 120); key("Enter");
    expect(onScan.mock.calls).toEqual([["6221000000041", true]]);
    expect(field("doctor").value).toBe("د. أحمد");
  });

  it("a national ID is the field's own, though one in ten reads as a barcode; a code scanned there still is one", () => {
    render(<Till />); focus("person");
    expect(barcodeAtEnd("29001011234564")).toBe("29001011234564");
    for (const id of ["29001011234564", "2900101123456"]) {
      field("person").value = ""; type(id);
      expect(key("Enter").defaultPrevented).toBe(false);
      expect(field("person").value).toBe(id);
    }
    expect(onScan).not.toHaveBeenCalled();
    for (const already of ["", "290010", "29001011234564"]) {
      now += 20_000; field("person").value = already; type("6221000000041", () => 120);
      expect(key("Enter").defaultPrevented).toBe(true);
      expect(onScan).toHaveBeenLastCalledWith("6221000000041", true);
      expect(field("person").value).toBe(already);
    }
  });
});

it("a printed barcode is found behind a name, whole or not at all", () => {
  expect(barcodeAtEnd("شاي6221000000041")).toBe("6221000000041");
  expect(barcodeAtEnd("cola036000291452")).toBe("036000291452");
  expect(barcodeAtEnd("شاي6221000000042")).toBeNull(); // its check digit is wrong
  expect(barcodeAtEnd("996221000000041")).toBeNull(); // the end of a longer number
  for (const text of ["", "شاي", "SKU12345678", "01012345678", "6221000000041 شاي"]) expect(barcodeAtEnd(text)).toBeNull();
});
