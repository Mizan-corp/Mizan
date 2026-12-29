// @vitest-environment jsdom
// A box an amount is typed in keeps what was typed, and says under it when it can't be read.
import { useState } from "react";
import { afterEach, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useI18nStore } from "@/i18n";
import { AmountInput, StillNeeded } from "./AmountInput";

afterEach(() => { cleanup(); useI18nStore.setState({ locale: "ar" }); });

function Box(props: { minus?: boolean; positive?: boolean; places?: number }) {
  const [v, setV] = useState("");
  return <AmountInput aria-label="box" value={v} onChange={setV} {...props} />;
}
const type = (value: string) => fireEvent.change(screen.getByLabelText("box"), { target: { value } });
const said = () => screen.queryByRole("alert")?.textContent ?? null;

it("says what is wrong, and leaves what was typed", () => {
  render(<Box positive />);
  for (const [typed, words] of [["abc", "اكتبه بالأرقام، 33.50 مثلًا."], ["33.555", "بعد العلامة رقمين بالكتير، 33.50 مثلًا."],
    ["-5", "ما ينفعش يكون بالسالب."], ["0", "اكتب رقم أكبر من صفر."], ["33,5", null], ["٣٣٫٥", null], ["1,234", null], ["", null]] as const) {
    type(typed);
    expect(said(), typed).toBe(words);
    expect(screen.getByLabelText<HTMLInputElement>("box").value).toBe(typed);
  }
});

it("takes a minus where one means something", () => {
  render(<Box minus />);
  type("-33,5");
  expect(said()).toBeNull();
});

it("speaks English, and says why a button is off", () => {
  useI18nStore.setState({ locale: "en" });
  render(<><Box /><StillNeeded items={["المبلغ", false]} /></>);
  type("abc");
  expect(said()).toBe("Write it in digits, for example 33.50.");
  expect(screen.getByText(/^Before you go on: /)).toBeTruthy();
  cleanup();
  render(<StillNeeded items={[false]} />);
  expect(document.body.textContent).toBe("");
});
