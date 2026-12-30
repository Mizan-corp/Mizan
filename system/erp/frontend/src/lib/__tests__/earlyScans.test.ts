// @vitest-environment jsdom
// Scans on a counting page before the page is there are kept, and handed to it whole and in order.
import { beforeEach, expect, it, vi } from "vitest";

vi.mock("@/lib/sound", () => ({ sound: { scan: vi.fn(), error: vi.fn() } }));
const COUNT = "/c/shop/inventory/stocktakes/s1/count";
const keys = (text: string, to: EventTarget = document.body) => {
  for (const key of text) to.dispatchEvent(new KeyboardEvent("keydown", { key: key === "\n" ? "Enter" : key, bubbles: true, cancelable: true }));
};
/** The app as it starts: nothing of it is in memory. */
let old: [string, EventListenerOrEventListenerObject][] = [];
const listen = window.addEventListener.bind(window);
vi.spyOn(window, "addEventListener").mockImplementation((type: string, does: EventListenerOrEventListenerObject) => { old.push([type, does]); listen(type, does, true); });
const start = async (path = COUNT) => {
  old.forEach(([type, does]) => window.removeEventListener(type, does, true)); // the page that was reloaded
  old = [];
  window.history.replaceState(null, "", path);
  vi.resetModules();
  const app = await import("../earlyScans");
  app.hearEarlyScans();
  return app;
};
beforeEach(() => { sessionStorage.clear(); document.body.innerHTML = ""; });

it("hands over what was scanned, and ends a code the page came up in the middle of", async () => {
  const { takeEarlyScans } = await start();
  keys("6221000000017\n6221000000024\n62210000");
  const page: string[] = [], reader: string[] = [];
  window.addEventListener("keydown", (e) => reader.push(e.key), true); // the page's own reader, which came later
  takeEarlyScans((s) => page.push(s.code));
  keys("00031\n");
  expect(page).toEqual(["6221000000017", "6221000000024", "6221000000031"]);
  expect(reader).toEqual([]);
  keys("6\n");
  expect(reader).toEqual(["6", "Enter"]);
  expect(page).toHaveLength(3);
});

it("has them after another reload, once, and only on the same count", async () => {
  await start();
  keys("6221000000017\n");
  const other = await start("/c/shop/inventory/stocktakes/s2/count"), wrong: string[] = [];
  other.takeEarlyScans((s) => wrong.push(s.code));
  expect(wrong).toEqual([]);
  const again = await start(), got: string[] = [];
  again.takeEarlyScans((s) => got.push(s.code));
  expect(got).toEqual(["6221000000017"]);
  expect(sessionStorage.length).toBe(0);
});

it("leaves every other page, and what is typed in a field, alone", async () => {
  for (const path of ["/c/shop/pos", "/c/shop/inventory/stocktakes/s1"]) {
    const { takeEarlyScans } = await start(path), got: string[] = [];
    keys("6221000000017\n");
    takeEarlyScans((s) => got.push(s.code));
    expect(got).toEqual([]);
  }
  const { takeEarlyScans } = await start(), got: string[] = [];
  const field = document.body.appendChild(document.createElement("input"));
  keys("6221000000017\n", field);
  takeEarlyScans((s) => got.push(s.code));
  expect(got).toEqual([]);
});
