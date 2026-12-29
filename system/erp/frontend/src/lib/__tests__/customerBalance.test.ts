import { expect, it } from "vitest";
import { inCredit } from "@app/lib/customerBalance";
import { erpFormat } from "@app/lib/erpStrings";

it("says what a customer has left with the shop, and never as a debt below zero", () => {
  const say = (locale: "ar" | "en", balance: string) => inCredit(balance, (ar, vars) => erpFormat(locale, ar, vars));
  expect(say("ar", "-190.00")).toMatch(/^ليه عندك 190\.00 /);
  expect(say("en", "-190.00")).toMatch(/^190\.00 .+ in credit$/);
  expect(say("ar", "190.00")).toBeNull();
  expect(say("ar", "0")).toBeNull();
});
