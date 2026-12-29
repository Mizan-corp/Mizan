// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// What the device holds, in place of its IndexedDB.
const device = vi.hoisted(() => ({ sales: [] as unknown[], keys: [] as string[], broken: false }));
vi.mock("@app/lib/offline", () => ({ listQueue: async () => { if (device.broken) throw new Error("no IndexedDB"); return device.sales; } }));
vi.mock("@app/lib/deviceStore", () => ({ KV: "kv", SHIFT_KEY: "shift|", idb: async () => device.keys }));

const replace = vi.fn();

async function load() {
  vi.resetModules();
  vi.stubEnv("VITE_WORKSPACE_DOMAIN", "allmizan.live");
  const moved = await import("@app/lib/movedAddress");
  moved.keepsOnDevice((await import("@app/activities/general/modules/pos/heldHere")).tillHoldsBills);
  return moved;
}

beforeEach(() => {
  Object.assign(device, { sales: [], keys: [], broken: false });
  localStorage.clear();
  replace.mockClear();
  vi.stubGlobal("location", { hostname: "old.allmizan.live", pathname: "/pos", search: "?a=1", hash: "#b", replace });
});
afterEach(() => { vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

describe("leaving a shop's old address", () => {
  it("opens the same page at the shop's current address", async () => {
    device.keys = ["probe", "7|/shifts/current?{}"]; // the server's answers, kept: not the shop's only copy
    localStorage.setItem("mizan.held_bills", "[]");
    const { leaveFor, useMoved } = await load();
    expect(await leaveFor("new")).toBe(true);
    expect(replace).toHaveBeenCalledWith("https://new.allmizan.live/pos?a=1#b");
    expect(useMoved.getState().slug).toBeNull();
  });

  it.each([
    ["a sale waiting, refused or not yet seen", () => { device.sales = [{ status: "failed" }]; }],
    ["a shift opened without a connection", () => { device.keys = ["shift|7|branch"]; }],
    ["a bill on hold", () => { localStorage.setItem("mizan.held_bills", '[{"id":1}]'); }],
    ["an open cart", () => { localStorage.setItem("mizan.open_cart|7", "{}"); }],
    ["a device that can't say", () => { device.broken = true; }],
  ])("stays with %s", async (_, given) => {
    given();
    const { leaveFor, useMoved } = await load();
    expect(await leaveFor("new")).toBe(false);
    expect(replace).not.toHaveBeenCalled();
    expect(useMoved.getState().slug).toBe("new");
  });
});
