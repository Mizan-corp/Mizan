// A number setting reads what was typed: «33,5» was saved as 335.
import { expect, it } from "vitest";
import { toValue } from "./data";
import type { Setting } from "./types";

it("reads a number as typed, and sends what it can't read for the server to answer", () => {
  const number = { type: "number" } as Setting;
  for (const [typed, value] of [["33,5", 33.5], ["٣٣٫٥", 33.5], ["1,234", 1234], ["", null], ["abc", "abc"]] as const) {
    expect(toValue(number, typed), typed).toBe(value);
  }
});
