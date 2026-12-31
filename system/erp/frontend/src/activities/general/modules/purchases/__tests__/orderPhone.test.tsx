// @vitest-environment jsdom
// A product's name on a phone's narrow lines: its code stays in one piece, and the name reads the same.
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { ProductName } from "../components/ProductName";

it.each([["ماوس سلكي M-21", ["M-21"]], ["كابل HDMI H-21 2.5م", ["H-21", "2.5"]], ["ماوس لاسلكي", []], ["Toner HP-CF-283A black", ["HP-CF-283A"]]])("%s keeps its codes whole", (name, codes) => {
  const { container } = render(<ProductName name={name} lang="ar" />);
  expect(container.textContent).toBe(name);
  expect([...container.querySelectorAll(".whitespace-nowrap")].map((e) => e.textContent)).toEqual(codes);
});
