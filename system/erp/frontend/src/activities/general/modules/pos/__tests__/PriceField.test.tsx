// @vitest-environment jsdom
// A line's own price: what can't be read stays, with why, instead of the product's price in silence.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { PriceField } from "../components/PriceField";
import { UNREAD } from "../money";

const onPrice = vi.fn(), onClose = vi.fn();
const box = () => screen.getByRole<HTMLInputElement>("textbox");
const type = (text: string) => fireEvent.change(box(), { target: { value: text } });
beforeEach(() => { onPrice.mockClear(); onClose.mockClear(); render(<PriceField name="شاي" value="30" onPrice={onPrice} onClose={onClose} />); });
afterEach(cleanup);

it.each([["12,5", "12.5"], ["١٢٫٥", "12.5"], ["", undefined]])("«%s» is kept as %s", (text, price) => {
  type(text);
  fireEvent.keyDown(box(), { key: "Enter" });
  expect(onPrice).toHaveBeenCalledWith(price);
  expect(onClose).toHaveBeenCalledOnce();
});

it("what can't be read stays in the box, and nothing changes until it is right", () => {
  type("12x");
  expect(screen.queryByRole("alert")).toBeNull(); // he is still typing
  fireEvent.blur(box());
  expect(box().value).toBe("12x");
  expect(screen.getByRole("alert").textContent).toBe(UNREAD);
  expect(box().getAttribute("aria-invalid")).toBe("true");
  expect(onPrice).not.toHaveBeenCalled();
  expect(onClose).not.toHaveBeenCalled();
  type("12");
  expect(screen.queryByRole("alert")).toBeNull();
  fireEvent.blur(box());
  expect(onPrice).toHaveBeenCalledWith("12");
});

it("Escape, and leaving it as it was, change nothing", () => {
  type("12");
  fireEvent.keyDown(box(), { key: "Escape" });
  fireEvent.blur(box());
  expect(onPrice).not.toHaveBeenCalled();
  expect(onClose).toHaveBeenCalledOnce();
});
