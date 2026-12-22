import { describe, expect, it } from "vitest";
import { validCardPolicy } from "./WebsiteCardSettings";

// The settings panel refuses a policy response that is missing any field it reads, and it only
// gets an edit token after that check passes. The empty policy a workspace gets before it has
// ever saved one used to omit `show_availability`, so a fresh workspace could not save a card
// policy at all: the panel said "Card policy response unverified" and every box stayed off.
const EMPTY = { products: [], show_price: false, show_image: false, show_description: false,
  show_availability: false, currency: null };

describe("validCardPolicy", () => {
  it("accepts the empty policy the server returns before anything is saved", () => {
    expect(validCardPolicy(EMPTY)).toBe(true);
  });
  it("refuses a response missing one of the display fields", () => {
    const { show_availability, ...withoutAvailability } = EMPTY;
    expect(show_availability).toBe(false);
    expect(validCardPolicy(withoutAvailability)).toBe(false);
  });
  it("still requires a supported currency when prices are shown", () => {
    expect(validCardPolicy({ ...EMPTY, show_price: true })).toBe(false);
    expect(validCardPolicy({ ...EMPTY, show_price: true, currency: "EGP" })).toBe(true);
  });
});
