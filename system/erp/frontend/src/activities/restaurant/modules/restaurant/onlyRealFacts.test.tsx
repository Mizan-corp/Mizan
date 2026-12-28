// @vitest-environment jsdom
// The restaurant's screen opened tables with a bill of 180, printed dishes nobody ordered, and said it
// had taken ingredients out of the stock. Here nothing is recorded: nothing may be made up in its place.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { renderWithQuery } from "@app/testing/renderWithQuery";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, post } }));

import { useAuth, type User } from "@/stores/auth";
import RestaurantTablesPage from "./RestaurantTablesPage";

const table = (p = {}) => ({ id: "t1", number: "7", capacity: 4, section: "الصالة", status: "available", order_total: 0, guests: 0, opened_at: null, ...p });
const DISH = { id: "r1", menu_item_name: "كشري", category: "أطباق", sale_price: 0, yield_portions: 1, prep_time_minutes: 5, station: "المطبخ", notes: null,
  ingredients: [], ingredient_count: 0, calculated_cost: 20, food_cost_pct: null, margin_pct: null, cost_status: null };
const ALL = ["restaurant:serve", "restaurant:recipes", "restaurant:waste", "kitchen_display:orders"];
const wait = { timeout: 8000 };

function open(answers: Record<string, unknown>, permissions = ALL) {
  useAuth.setState({ user: { id: "u", username: "u", full_name: "u", role: "x", permissions } as unknown as User });
  const all: Record<string, unknown> = { "/settings": { currency: "SAR", store_name: "مطعم نور" },
    "/settings/vat": { vat_registered: false, prices_include_vat: true, codes: [], default_code: "standard" },
    "/modules/restaurant/tables": [], "/modules/restaurant/kitchen-orders": [], "/modules/restaurant/recipes": [],
    "/modules/restaurant/waste": { total_waste_cost: 0, count: 0, logs: [] }, ...answers };
  get.mockImplementation(async (url: string) => all[url]);
  post.mockResolvedValue({ total_depleted_cost: 20, depleted_ingredients: [] });
  renderWithQuery(<MemoryRouter><RestaurantTablesPage /></MemoryRouter>);
}

afterEach(() => {
  cleanup();
  get.mockReset();
  post.mockReset();
  useAuth.setState({ user: null, tenant: null });
});

describe("the restaurant's screen", () => {
  it("opens a table with the guests that sat down, and no bill", async () => {
    open({ "/modules/restaurant/tables": [table()] });
    fireEvent.click(await screen.findByText("طاولة 7", undefined, wait));
    const seat = screen.getByText("تسكين ضيوف وفتح الطاولة").closest("button")!;
    expect(seat.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/عدد الضيوف/), { target: { value: "3" } });
    fireEvent.click(seat);
    await waitFor(() => expect(post).toHaveBeenCalled());
    expect(post.mock.calls[0][1]).toEqual({ status: "occupied", guests: 3, opened_at: expect.any(String) });
  });

  it("prints only what the table's record says", async () => {
    open({ "/modules/restaurant/tables": [table({ status: "occupied", order_total: 500 })],
      "/modules/restaurant/tables/t1/check": { number: "7", section: "الصالة", guests: null, opened_at: null, subtotal: 500, service_percent: 0, service_amount: 0 } });
    fireEvent.click(await screen.findByText("طاولة 7", undefined, wait));
    fireEvent.click(screen.getByText("طباعة بون الحساب"));
    await screen.findByText("مطعم نور", undefined, wait);
    const paper = document.getElementById("restaurant-print-check")!.textContent!;
    expect(paper).toContain("500.00 ر.س");
    expect(paper).not.toMatch(/خدمة|الويتر|الضيوف|وقت الجلوس|ميزان|ج\.م|ضريبة/);
  });

  it("puts the workspace's name on the bill of a shop that typed none", async () => {
    open({ "/settings": {}, "/modules/restaurant/tables": [table({ status: "occupied", order_total: 500 })],
      "/modules/restaurant/tables/t1/check": { number: "7", section: "الصالة", guests: null, opened_at: null, subtotal: 500, service_percent: 0, service_amount: 0 } });
    useAuth.setState({ tenant: { name: "كشري النيل" } as never });
    fireEvent.click(await screen.findByText("طاولة 7", undefined, wait));
    fireEvent.click(screen.getByText("طباعة بون الحساب"));
    await screen.findByText("كشري النيل", undefined, wait);
  });

  it("has no bill to print while nothing was recorded", async () => {
    open({ "/modules/restaurant/tables": [table({ status: "occupied" })] });
    fireEvent.click(await screen.findByText("طاولة 7", undefined, wait));
    expect(screen.getByText("طباعة بون الحساب").closest("button")!.disabled).toBe(true);
  });

  it("gives a dish without a price no margin, and takes nothing out of the stock", async () => {
    open({ "/modules/restaurant/recipes": [DISH] }, ["restaurant:recipes"]);
    await screen.findByText("بلا سعر بيع", undefined, wait);
    fireEvent.click(screen.getByText("احتياج وجبة"));
    await screen.findByText(/لا يُخصم شيء من المخزون/, undefined, wait);
    expect(post.mock.calls[0]).toEqual(["/modules/restaurant/recipes/deplete", { items: [{ recipe_id: "r1", qty: 1 }] }]);
  });

  it("records waste only as typed", async () => {
    open({}, ["restaurant:waste"]);
    fireEvent.click(await screen.findByText("تسجيل هادر / تالف جديد", undefined, wait));
    const fields = [...document.querySelectorAll<HTMLInputElement>("form input, form select")];
    expect(fields.map((f) => f.value).filter(Boolean)).toEqual([]);
    expect(fields.filter((f) => f.required).map((f) => f.id)).toEqual(["waste-item", "waste-qty", "waste-unit", "waste-cost", "waste-reason"]);
  });

  it("shows a role only its own part", async () => {
    open({}, ["restaurant:waste"]);
    await screen.findByText("لم يُسجَّل هادر بعد.", undefined, wait);
    expect(screen.queryByText("مخطط الصالة")).toBeNull();
    expect(get.mock.calls.map(([url]) => url).filter((u) => String(u).startsWith("/modules/restaurant"))).toEqual(["/modules/restaurant/waste"]);
  });
});
