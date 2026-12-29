import { describe, expect, it } from "vitest";
import { hidden } from "../useScrollRow";

const at = (scrollLeft: number, scrollWidth = 900) => ({ scrollLeft, scrollWidth, clientWidth: 300 });

describe("a scrolling row's hidden sides", () => {
  it("from left to right", () => {
    expect(hidden(at(0), false)).toEqual({ left: false, right: true });
    expect(hidden(at(200), false)).toEqual({ left: true, right: true });
    expect(hidden(at(600), false)).toEqual({ left: true, right: false });
  });

  it("from right to left, where scrollLeft goes below zero", () => {
    expect(hidden(at(0), true)).toEqual({ left: true, right: false });
    expect(hidden(at(-200), true)).toEqual({ left: true, right: true });
    expect(hidden(at(-600), true)).toEqual({ left: false, right: true });
  });

  it("none when all of it is in sight", () => {
    for (const rtl of [true, false]) expect(hidden(at(0, 300), rtl)).toEqual({ left: false, right: false });
  });
});
