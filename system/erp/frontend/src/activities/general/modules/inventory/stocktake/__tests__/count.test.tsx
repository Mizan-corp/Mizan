// @vitest-environment jsdom
import { cleanup, configure, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Counted } from "../tally";

configure({ asyncUtilTimeout: 5000 }); // a busy machine needs longer than 1 s
const mock = vi.hoisted(() => ({ count: vi.fn(), products: new Map() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: { get: vi.fn(async () => STOCKTAKE), post: vi.fn(), put: vi.fn() } }));
vi.mock("../useCounting", () => ({
  useCounting: () => ({
    me: "u1", query: { data: { shows_recorded: false }, isError: false }, products: mock.products, count: mock.count, find: (id: string | null) => mock.products.get(id),
    refused: [], held: [], waiting: 0, send: vi.fn(), made: new Map(),
  }),
}));
import CountPage from "../CountPage";

const STOCKTAKE = { id: "s1", number: 1, warehouse_id: "w", warehouse_name: "الفرع الرئيسي", scope: "all", shelf: null, category_id: null, category_name: null, category_name_en: null, show_recorded: false, status: "open", started_at: "2026-12-28T09:00:00Z", closed_at: null, closed_by_name: null, counted_by: [], products: 0, net: null, people: [], phones: [] };
const product = (id: string, name: string, unit: string): Counted => ({
  id, name, name_en: null, code: null, barcode: null, barcodes: [], unit, shelf_number: null, round: 0, planned: false, counted: {}, last_at: null, recorded: null, waiting: false,
});

async function show(p: Counted) {
  mock.products = new Map([[p.id, p]]);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/s/s1"]}><Routes><Route path="/s/:id" element={<CountPage />} /></Routes></MemoryRouter></QueryClientProvider>);
  return screen.findByLabelText("امسح أو اكتب الباركود أو الاسم");
}
const type = (box: Element, value: string) => fireEvent.change(box, { target: { value } });
/** Opens the product by its name, with a barcode nobody knows when `code` is given. */
async function open(p: Counted, code?: string) {
  const box = await show(p);
  if (code) { type(box, code); fireEvent.submit(box.closest("form")!); type(await screen.findByLabelText("اسم الصنف"), p.name); return; }
  type(box, p.name); fireEvent.submit(box.closest("form")!);
  fireEvent.click(await screen.findByRole("button", { name: new RegExp(`^${p.name}`) }));
  fireEvent.click(await screen.findByRole("button", { name: /اكتب العدد/ }));
}
afterEach(() => { cleanup(); mock.count.mockClear(); });

describe("«1,500» typed as what was counted", () => {
  it("of a weight is asked about, and nothing is counted until it is answered", async () => {
    await open(product("p1", "بن سادة", "كجم"));
    type(await screen.findByLabelText(/كل اللي عدّيته منه/), "1,500");
    expect(screen.getByText("تقصد كام؟")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "تمام" }));
    expect(mock.count).not.toHaveBeenCalled();
    expect(screen.queryByText("اكتب عدد، زي 12 أو 2.5.")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /^1\.5 / }));
    expect(screen.queryByText("تقصد كام؟")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "تمام" }));
    expect(mock.count.mock.calls.map((c) => c.slice(1, 3))).toEqual([["set", "1.5"]]);
  });

  it("of pieces is fifteen hundred", async () => {
    await open(product("p1", "مسمار", "عدد"));
    type(await screen.findByLabelText(/كل اللي عدّيته منه/), "1,500");
    expect(screen.queryByText("تقصد كام؟")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "تمام" }));
    expect(mock.count.mock.calls.map((c) => c.slice(1, 3))).toEqual([["set", "1500"]]);
  });

  it("with a new barcode for a weight he has is asked about too, and what can't be read is never one", async () => {
    await open(product("p1", "بن سادة", "كجم"), "6221000000017");
    const his = () => screen.getByRole("button", { name: /عندك/ });
    type(screen.getByLabelText("العدد"), "شوية");
    fireEvent.click(his());
    expect(screen.getByText("اكتب عدد، زي 12 أو 2.5.")).toBeTruthy();
    type(screen.getByLabelText("العدد"), "1,500");
    fireEvent.click(his());
    expect(mock.count).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /^1500 / }));
    await waitFor(() => expect(mock.count).toHaveBeenCalledTimes(1));
    expect(mock.count.mock.calls[0]!.slice(1, 3)).toEqual(["add", "1500"]);
    expect(mock.count.mock.calls[0]![3]).toMatchObject({ barcode: "6221000000017", same_as: "p1" });
  });
});
