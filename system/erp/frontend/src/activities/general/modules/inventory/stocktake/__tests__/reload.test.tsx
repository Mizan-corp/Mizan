// @vitest-environment jsdom
// The page reloaded while a scan is being sent: the server has it, and the device doesn't know.
import type { ReactNode } from "react";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/stores/auth";

const net = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: net }));
import { useCounting } from "../useCounting";
import { useQueue } from "../queue";

/** The server: keeps an entry once, and counts what it kept. */
const kept = new Map<string, number>();
let answers = true;
beforeEach(() => {
  kept.clear();
  answers = true;
  useAuth.setState({ user: { id: "me", full_name: "أحمد" } as never });
  useQueue.setState({ entries: [], loaded: true, error: null });
  net.get.mockImplementation(async (path: string) => (path.endsWith("/products") ? {
    shows_recorded: false, has: [...kept.keys()], products: [{
      id: "p1", name: "أرز", name_en: null, code: null, barcode: null, barcodes: [], unit: "عدد", shelf_number: null, round: 0, planned: true, elsewhere: {}, last_at: null, recorded: null,
      counted: kept.size ? { me: String([...kept.values()].reduce((a, b) => a + b)) } : {} }] } : {}));
  net.post.mockImplementation(async (path: string, body: { entries: { id: string; qty: string }[] }) => {
    if (!path.endsWith("/entries")) return {};
    for (const e of body.entries) kept.set(e.id, Number(e.qty));
    if (!answers) throw new ApiError(0, "مفيش اتصال");
    return { saved: body.entries.map((e) => e.id), refused: [], products: [], late: false };
  });
});
afterEach(cleanup);

const open = () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return renderHook(() => useCounting("s1"), { wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> });
};
const number = (page: ReturnType<typeof open>) => page.result.current.products.get("p1")?.counted.me;

it("shows a scan the server already has once, before it is sent again and after", async () => {
  let page = open();
  await waitFor(() => expect(page.result.current.products.size).toBe(1));
  const scan = (qty: string) => act(async () => page.result.current.count(page.result.current.products.get("p1")!, "add", qty));
  await scan("11");
  await waitFor(() => expect(useQueue.getState().entries).toEqual([]));
  answers = false;
  await scan("2");
  await waitFor(() => expect(kept.size).toBe(2)); // it arrived, and no answer came back
  page.unmount();

  page = open();
  const seen: (string | undefined)[] = [];
  await waitFor(() => { seen.push(number(page)); expect(number(page)).toBe("13"); });
  answers = true;
  await act(async () => page.result.current.send());
  await waitFor(() => expect(useQueue.getState().entries).toEqual([]));
  expect(number(page)).toBe("13");
  expect(seen).not.toContain("15");
});
