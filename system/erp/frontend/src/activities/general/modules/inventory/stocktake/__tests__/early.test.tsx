// @vitest-environment jsdom
// What is scanned while the count is still opening is counted once it opens, in order, and never lost in silence.
import { act, cleanup, configure, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useAuth } from "@/stores/auth";

configure({ asyncUtilTimeout: 5000 });
const net = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: net }));
import CountPage from "../CountPage";
import { useQueue } from "../queue";

const RICE = "6221000000017", SUGAR = "6221000000024", NEW = "6221000000031";
const product = (id: string, name: string, barcode: string) => ({ id, name, name_en: null, code: null, barcode, barcodes: [], unit: "عدد", shelf_number: null, round: 0, planned: true, counted: {}, elsewhere: {}, last_at: null, recorded: null });
const stocktake = { id: "s1", number: 1, warehouse_id: "w", warehouse_name: "الفرع", scope: "all", shelf: null, category_id: null, category_name: null, category_name_en: null, show_recorded: false, status: "open", people: [], phones: [] };

/** The page with a product list that comes when `open` is called, or fails with `fail`. */
function slow() {
  let open = () => {}, fail = (_: Error) => {};
  const list = new Promise((ok, no) => { open = () => ok({ shows_recorded: false, products: [product("p1", "أرز", RICE), product("p2", "سكر", SUGAR)] }); fail = no; });
  net.get.mockImplementation(async (path: string) => (path.endsWith("/products") ? list : stocktake));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/s/s1"]}><Routes><Route path="/s/:id" element={<CountPage />} /></Routes></MemoryRouter></QueryClientProvider>);
  return { open: () => act(async () => open()), fail: (e: Error) => act(async () => fail(e)) };
}
const reader = (code: string) => { for (const key of [...code, "Enter"]) fireEvent.keyDown(document.body, { key }); };
const counted = () => useQueue.getState().entries.map((e) => [e.product_id, e.op, e.qty]);
const kept = (n: number) => screen.findByText(`الباركودات اللي قريتها محفوظة، وهتتعدّ أول ما القايمة تفتح: ${n}`);

beforeEach(() => {
  sessionStorage.clear();
  net.post.mockResolvedValue({ accepted: [], products: [] });
  useAuth.setState({ user: { id: "ahmed", full_name: "أحمد" } as never });
  useQueue.setState({ entries: [], loaded: true, error: null });
});
afterEach(cleanup);

it("counts every early scan once the list is here, and says it kept them", async () => {
  const list = slow();
  for (const code of [RICE, SUGAR, RICE]) reader(code);
  await kept(3);
  expect(counted()).toEqual([]);
  await list.open();
  await waitFor(() => expect(counted()).toEqual([["p1", "add", "1"], ["p2", "add", "1"], ["p1", "add", "1"]]));
  expect(screen.queryByText(/الباركودات اللي قريتها/)).toBeNull();
});

it("asks the name of a barcode nobody knows before it goes on to the next", async () => {
  const list = slow();
  for (const code of [NEW, SUGAR]) reader(code);
  await list.open();
  const name = await screen.findByLabelText("اسم الصنف");
  expect(counted()).toEqual([]);
  fireEvent.change(name, { target: { value: "شاي" } });
  fireEvent.change(screen.getByLabelText("العدد"), { target: { value: "4" } });
  fireEvent.submit(name.closest("form")!);
  await waitFor(() => expect(counted().map((e) => e.slice(1))).toEqual([["set", "4"], ["add", "1"]]));
  expect(counted()[1][0]).toBe("p2");
});

it("keeps them over a reload and a list that failed", async () => {
  const first = slow();
  reader(RICE);
  await kept(1);
  await first.fail(new Error("السيرفر وقف"));
  await screen.findByText("الجرد ما فتحش");
  await kept(1);
  cleanup();
  const again = slow();
  reader(SUGAR);
  await kept(2);
  await again.open();
  await waitFor(() => expect(counted().map((e) => e[0])).toEqual(["p1", "p2"]));
  expect(sessionStorage.length).toBe(0);
});
