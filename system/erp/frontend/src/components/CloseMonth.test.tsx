// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";
import { CloseMonth } from "./CloseMonth";

afterEach(() => { cleanup(); useI18nStore.getState().setLocale("ar"); });
const months = (n: number) => Array.from({ length: n }, (_, i) => `2026-${String(i + 1).padStart(2, "0")}`);
function show(month: string, closes_with: string[], onConfirm = () => {}) {
  render(<CloseMonth month={month} rows={[{ month: "2026-01", closes_with: [] }, { month, closes_with }]} onClose={() => {}} onConfirm={onConfirm} />);
  return screen.getByRole("dialog").textContent ?? "";
}

it("names the earlier months that close with it before anything is done", () => {
  const onConfirm = vi.fn();
  expect(show("2026-11", ["2026-10"], onConfirm)).toContain("هيقفل كمان: أكتوبر 2026. بعد الإقفال مفيش حركة هتتسجل بتاريخ نوفمبر 2026 أو قبله");
  expect(onConfirm).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "إقفال" }));
  expect(onConfirm).toHaveBeenCalledOnce();
});

it("says nothing of others when there are none, and the first and the last of many", () => {
  expect(show("2026-11", [])).not.toContain("كمان");
  cleanup();
  expect(show("2026-11", months(10))).toContain("هيقفل كمان: من يناير 2026 لحد أكتوبر 2026.");
});

it("says which deliveries still have no price, and closes all the same", () => {
  const onConfirm = vi.fn();
  render(<CloseMonth month="2026-11" rows={[{ month: "2026-11", closes_with: [], unpriced: 3 }]} onClose={() => {}} onConfirm={onConfirm} />);
  expect(screen.getByRole("dialog").textContent).toContain("سعرها لسه مش معروف: 3 استلامات. ده مش بيوقف الإقفال");
  fireEvent.click(screen.getByRole("button", { name: "إقفال" }));
  expect(onConfirm).toHaveBeenCalledOnce();
});

it("is all in English on an English screen", () => {
  useI18nStore.getState().setLocale("en");
  expect(show("2026-11", ["2026-09", "2026-10"])).toContain("This also closes: September 2026, October 2026.");
  expect(arabicShown(document.body)).toEqual([]);
});
