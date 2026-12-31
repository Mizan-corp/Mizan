// @vitest-environment jsdom
// The «مدير» switch says it works at once: an app that is open hears it with its next answer, both ways.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "@/lib/api";
import { useAuth, type User } from "@/stores/auth";
import { keepAccessFresh } from "./myAccess";
import { queryClient } from "./queryClient";

const MONA = { id: "u1", username: "mona", full_name: "منى", role: "admin", permissions: ["finance"], is_manager: true, all_branches: false, access: "a1", default_warehouse_id: null } as unknown as User;
let now: User, status: number;
const fetched = vi.fn(async (url: string, _: RequestInit) => new Response(JSON.stringify(url.endsWith("/auth/me") ? now : { detail: "x" }),
  { status: url.endsWith("/auth/me") ? 200 : status, headers: { "content-type": "application/json", "X-Access": now.access! } }));
const asked = () => fetched.mock.calls.filter(([url]) => url.endsWith("/auth/me")).length;
const reread = vi.spyOn(queryClient, "invalidateQueries").mockResolvedValue();

beforeEach(() => {
  now = MONA; status = 200;
  fetched.mockClear(); reread.mockClear();
  vi.stubGlobal("fetch", fetched);
  useAuth.getState().login("token", MONA);
  keepAccessFresh();
});
afterEach(() => vi.unstubAllGlobals());

it("asks nothing while nothing changed", async () => {
  await api.get("/safes");
  expect(asked()).toBe(0);
});

it("the switch turned off, and on again, is on the screens with the next answer, and what was read is read again", async () => {
  for (const [is_manager, access] of [[false, "a2"], [true, "a3"]] as const) {
    now = { ...MONA, is_manager, access };
    await Promise.all([api.get("/safes"), api.get("/wallets")]);
    await vi.waitFor(() => expect(useAuth.getState().user).toMatchObject({ is_manager, access }));
  }
  expect(asked()).toBe(2);
  expect(reread).toHaveBeenCalledTimes(2);
  expect(JSON.parse(localStorage.getItem("mizan.session")!).user.access).toBe("a3"); // and stays with a reload
});

it("a refusal says it too", async () => {
  now = { ...MONA, is_manager: false, access: "a2" }; status = 403;
  await expect(api.post("/safes/s1/withdraw", {})).rejects.toThrow();
  await vi.waitFor(() => expect(useAuth.getState().user?.is_manager).toBe(false));
});

it("a session from before the mark learns it, and reads nothing again", async () => {
  useAuth.getState().setUser({ ...MONA, access: undefined });
  await api.get("/safes");
  await vi.waitFor(() => expect(useAuth.getState().user?.access).toBe("a1"));
  expect(reread).not.toHaveBeenCalled();
});

it("somebody else who signed in meanwhile stays who they are", async () => {
  now = { ...MONA, is_manager: false, access: "a2" };
  const answer = api.get("/safes");
  useAuth.getState().login("other", { ...MONA, id: "u2", access: "b1" });
  await answer;
  expect(asked()).toBe(0);
  expect(useAuth.getState().user?.id).toBe("u2");
});
