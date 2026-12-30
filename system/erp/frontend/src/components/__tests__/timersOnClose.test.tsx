// @vitest-environment jsdom
// What a page leaves waiting goes with it: a message's timer that fired after its page had closed turned a whole
// test run red with every test passed.
import { useEffect } from "react";
import { MemoryRouter } from "react-router-dom";
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { SmoothScroll } from "@/components/SmoothScroll";
import { ToastProvider, useToast } from "@/components/ui";

let toast: ReturnType<typeof useToast>["toast"];
const Page = ({ says }: { says?: string }) => {
  ({ toast } = useToast());
  useEffect(() => { if (says) toast("info", says); }, [says]);
  return null;
};

beforeEach(() => { vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] }); });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); });

it("clears the messages' timers when the app closes, and starts none after", () => {
  const app = render(<ToastProvider><Page /></ToastProvider>);
  const before = vi.getTimerCount();
  act(() => { toast("info", "Saved"); toast("error", "Not saved"); });
  expect(vi.getTimerCount()).toBeGreaterThanOrEqual(before + 2);
  app.unmount();
  expect(vi.getTimerCount()).toBe(0);
  toast("info", "Too late");
  expect(vi.getTimerCount()).toBe(0);
});

it("shows what a page says as it opens, and each message goes after its time", () => {
  const start = vi.spyOn(globalThis, "setTimeout");
  render(<ToastProvider><Page says="Welcome" /></ToastProvider>);
  expect(screen.getByText("Welcome")).toBeTruthy();
  expect(start.mock.calls.filter(([, ms]) => ms === 3500)).toHaveLength(1);
});

it.each([["idle", true], ["a timer", false]])("doesn't load the scroll kit for a page that closed first (%s)", (_, idle) => {
  const calledOff = vi.fn();
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("fine") }));
  vi.stubGlobal("scrollTo", () => {});
  vi.stubGlobal("requestIdleCallback", idle ? () => 7 : undefined);
  vi.stubGlobal("cancelIdleCallback", calledOff);
  const page = render(<MemoryRouter><SmoothScroll>x</SmoothScroll></MemoryRouter>);
  page.unmount();
  if (idle) expect(calledOff).toHaveBeenCalledWith(7);
  expect(vi.getTimerCount()).toBe(0);
});
