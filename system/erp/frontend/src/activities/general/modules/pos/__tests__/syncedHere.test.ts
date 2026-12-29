// A manager signs in on a stopped cashier's till: the device must still know whose till it was, and until when.
import { beforeEach, expect, it, vi } from "vitest";

const me = vi.hoisted(() => ({ id: "sayed" }));
vi.mock("@/stores/auth", () => ({ useAuth: { getState: () => ({ user: me }) }, COOKIE_SESSION: false }));

import { api } from "@/lib/api";
import { forgetAnswers, kvGet } from "@app/lib/deviceStore";
import { syncCatalogue, syncedHere } from "../offlineTill";

beforeEach(() => {
  const kept = new Map<string, unknown>();
  const store = { get: (k: string) => ({ result: kept.get(k) }), put: (v: unknown, k: string) => { kept.set(k, v); return {}; },
    delete: (k: string) => { kept.delete(k); return {}; }, getAllKeys: () => ({ result: [...kept.keys()] }) };
  const db = { close: () => undefined, transaction: () => {
    const t: { oncomplete?: () => void; objectStore: () => typeof store } = { objectStore: () => store };
    queueMicrotask(() => t.oncomplete?.());
    return t;
  } };
  vi.stubGlobal("indexedDB", { open: () => {
    const req: { result: unknown; onsuccess?: () => void } = { result: db };
    queueMicrotask(() => req.onsuccess?.());
    return req;
  } });
});

it("keeps the time, and nothing else of his", async () => {
  const at = "2026-12-28T08:00:00+00:00";
  vi.spyOn(api, "get").mockResolvedValue({ at, products: [] });
  await syncCatalogue("w");
  expect(await kvGet("sayed|till:w")).toMatchObject({ at });
  me.id = "boss";
  await forgetAnswers("boss");
  expect(await kvGet("sayed|till:w")).toBeUndefined();
  expect(await syncedHere("w", "sayed")).toBe(at);
  expect(await syncedHere("w", "mona")).toBeNull();
  expect(await syncedHere("other", "sayed")).toBeNull();
});
