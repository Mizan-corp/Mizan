// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { StillOwed } from "../components/StillOwed";

afterEach(cleanup);

it("says what is owed before the drawer is counted, and nothing when nothing is", () => {
  const { container, rerender } = render(<StillOwed owed={[]} />);
  expect(container.textContent).toBe("");
  rerender(<StillOwed owed={[{ name: "تيك أواي 8، منى", name_en: "Takeaway 8, منى", total: "65.00" }, { name: "ترابيزة 5، طلب 3", name_en: "Table 5, Order 3", total: "1045.00" }]} />);
  expect(screen.getByRole("status").textContent).toContain("1,110.00");
  expect(screen.getAllByRole("listitem").map((x) => x.textContent)).toEqual([expect.stringContaining("تيك أواي 8، منى"), expect.stringContaining("ترابيزة 5، طلب 3")]);
});
