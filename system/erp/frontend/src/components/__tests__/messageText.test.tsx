// @vitest-environment jsdom
import { afterEach, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { messageText } from "../messageText";

afterEach(cleanup);
const whole = (text: string) => {
  const { container } = render(<p>{messageText(text)}</p>);
  expect(container.textContent, "the words themselves never change").toBe(text);
  return [...container.querySelectorAll(".whitespace-nowrap")].map((e) => e.textContent);
};

it("keeps codes, phone numbers and prices whole, and lets a link break", () => {
  expect(whole("أهلاً منى، طلبك رقم WO-2612-0006 اتأكد، بإجمالي 1,250.50 ج.م. كلمنا على +201001234567.")).toEqual(["WO-2612-0006", "1,250.50 ج.م", "+201001234567."]);
  expect(whole("Order WO-2612-0006 costs 1,250.50 EGP. Follow it: https://shop.example/track?code=MNT-4NM46AP6 thanks")).toEqual(["WO-2612-0006", "1,250.50 EGP"]);
  expect(whole("Your device (code MNT-4NM46AP6) is ready.")).toEqual(["MNT-4NM46AP6)"]);
  expect(whole("تقدر تيجي تستلمه.")).toEqual([]);
});
