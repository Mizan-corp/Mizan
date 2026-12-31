// @vitest-environment jsdom
// A link drawn as a button is announced as a link, and looks and works as before.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Link, MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { Button } from "@/components/kit/button";

afterEach(cleanup);

it("announces a link as a link, with a button's look", () => {
  const pressed = vi.fn();
  render(<MemoryRouter>
    <Button size="sm" className="mt-4">احفظ</Button>
    <Button size="sm" className="mt-4" nativeButton={false} onClick={pressed} render={<Link to="/pos" />}>نقطة البيع</Button>
    <Button render={<a href="/ca.crt" download="ca.crt" />}>نزّل الشهادة</Button>
  </MemoryRouter>);
  expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["احفظ"]);
  const [till, file] = screen.getAllByRole("link");
  expect(till.getAttribute("href")).toBe("/pos");
  expect(till.className).toBe(screen.getByRole("button").className);
  expect(till.dataset.slot).toBe("button");
  for (const link of [till, file]) for (const extra of ["role", "type", "nativebutton"]) expect(link.hasAttribute(extra), extra).toBe(false);
  expect(file.getAttribute("download")).toBe("ca.crt");
  fireEvent.click(till);
  expect(pressed).toHaveBeenCalledOnce();
});

it("leaves everything that isn't a link a button", () => {
  render(<Button nativeButton={false} render={<span />}>افتح</Button>);
  expect(screen.getByRole("button").tagName).toBe("SPAN");
});
