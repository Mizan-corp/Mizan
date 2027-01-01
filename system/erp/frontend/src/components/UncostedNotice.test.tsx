// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { UncostedNotice, type Uncosted } from "./UncostedNotice";

const may = vi.hoisted(() => ({ open: true }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: any) => pick({ can: () => may.open, tenant: null, user: { id: "u1" } }) }));

afterEach(() => { cleanup(); may.open = true; });

const show = (uncosted: Uncosted, closed?: boolean) =>
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><UncostedNotice uncosted={uncosted} closed={closed} /></MemoryRouter></QueryClientProvider>);

describe("UncostedNotice", () => {
  it("says how much of the profit has no cost, and opens those products", () => {
    show({ sales: "300.00", products: 3, without_cost: 3, product_ids: ["a", "b", "c"] });
    expect(screen.getByRole("status").textContent).toMatch(/300\.00.*محسوبة مكسب كامل، عشان مفيش تكلفة مكتوبة لـ 3 أصناف\. اكتبها/);
    expect(screen.getByRole("link", { name: "3 أصناف" }).getAttribute("href")).toBe("/products?no_cost=a,b,c");
  });
  it("names no link to who can't open the products", () => {
    may.open = false;
    show({ sales: "300.00", products: 1, without_cost: 1, product_ids: ["a"] });
    expect(screen.getByRole("status").textContent).toContain("لـ صنف واحد.");
    expect(screen.queryByRole("link")).toBeNull();
  });
  it("counts and opens only what still needs a cost", () => {
    show({ sales: "300.00", products: 5, without_cost: 2, product_ids: ["a", "b"] });
    expect(screen.getByRole("link", { name: "صنفين" })).toBeTruthy();
  });
  it("promises a closed month no change: its cost counts on the day it is written", () => {
    show({ sales: "300.00", products: 1, without_cost: 1, product_ids: ["a"] }, true);
    expect(screen.getByRole("status").textContent).toMatch(/اكتبها، واللي اتباع منها في شهر مقفول تكلفته هتتحسب يوم ما تكتبها\.$/);
    expect(screen.getByRole("link", { name: "صنف واحد" })).toBeTruthy();
  });
  it("asks for nothing when every product has a cost by now", () => {
    show({ sales: "90.00", products: 1, without_cost: 0, product_ids: [] });
    expect(screen.getByRole("status").textContent).toMatch(/لأنها اتباعت قبل ما تكلفتها تتكتب\.$/);
    expect(screen.queryByRole("link")).toBeNull();
  });
  it("is silent when every sale has a cost", () => {
    show({ sales: "0.00", products: 0, without_cost: 0, product_ids: [] });
    expect(screen.queryByRole("status")).toBeNull();
  });
});
