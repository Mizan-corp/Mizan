// @vitest-environment jsdom
// Money on the stocktake's screens is written as everywhere else: always two decimals, the pound in the page's language.
import { cleanup, render, renderHook } from "@testing-library/react";
import { afterAll, afterEach, expect, it } from "vitest";
import { useI18nStore } from "@/i18n";
import { SignedMoney } from "../parts";
import { useWords } from "../words";

const speak = (locale: "ar" | "en") => { useI18nStore.setState({ locale }); document.documentElement.lang = locale; };
afterEach(cleanup);
afterAll(() => speak("ar"));

it.each([["ar", "ج.م"], ["en", "EGP"]] as const)("a cost, a value and a difference in %s have two decimals", (locale, pound) => {
  speak(locale);
  const { money, worth } = renderHook(() => useWords()).result.current;
  expect([money("30.4"), money("1243.2"), money("8"), worth("243.2")]).toEqual([`30.40 ${pound}`, `1,243.20 ${pound}`, `8.00 ${pound}`, `243.20 ${pound}`]);
  expect(render(<SignedMoney value="-30.4" />).container.textContent).toBe(`−30.40 ${pound}`);
  expect(render(<SignedMoney value="7" />).container.textContent).toBe(`+7.00 ${pound}`);
});
