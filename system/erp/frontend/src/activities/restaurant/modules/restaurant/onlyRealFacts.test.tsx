// @vitest-environment jsdom
// The restaurant's recipes and waste made up figures, and said they had taken ingredients out of the stock. Here
// nothing is recorded: nothing may be made up in its place.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { renderWithQuery } from "@app/testing/renderWithQuery";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, post } }));

import { useAuth, type User } from "@/stores/auth";
import RecipesAndWastePage from "./RecipesAndWastePage";

const DISH = { id: "r1", menu_item_name: "كشري", category: "أطباق", sale_price: 0, yield_portions: 1, prep_time_minutes: 5, station: "المطبخ", notes: null,
  ingredients: [], ingredient_count: 0, calculated_cost: 20, food_cost_pct: null, margin_pct: null, cost_status: null };
const wait = { timeout: 8000 };

function open(answers: Record<string, unknown>, permissions: string[]) {
  useAuth.setState({ user: { id: "u", username: "u", full_name: "u", role: "x", permissions } as unknown as User });
  const all: Record<string, unknown> = { "/settings": { currency: "SAR", store_name: "مطعم نور" },
    "/settings/vat": { vat_registered: false, prices_include_vat: true, codes: [], default_code: "standard" },
    "/modules/restaurant/recipes": [],
    "/modules/restaurant/waste": { total_waste_cost: 0, count: 0, logs: [] }, ...answers };
  get.mockImplementation(async (url: string) => all[url]);
  post.mockResolvedValue({ total_depleted_cost: 20, depleted_ingredients: [] });
  renderWithQuery(<MemoryRouter><RecipesAndWastePage /></MemoryRouter>);
}

afterEach(() => {
  cleanup();
  get.mockReset();
  post.mockReset();
  useAuth.setState({ user: null, tenant: null });
});

describe("the recipes and the waste", () => {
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
    expect(screen.queryByText("الوصفات وتكلفتها")).toBeNull();
    expect(get.mock.calls.map(([url]) => url).filter((u) => String(u).startsWith("/modules/restaurant"))).toEqual(["/modules/restaurant/waste"]);
  });
});
