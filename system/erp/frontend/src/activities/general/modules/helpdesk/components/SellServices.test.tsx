// @vitest-environment jsdom
// Putting the services on sale: one that may be a product already is asked about, and never joined by itself.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ perms: new Set<string>(), get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", () => ({ api: { get: state.get, post: state.post } }));
vi.mock("@/stores/auth", () => ({ useAuth: (sel: (s: object) => unknown) => sel({ can: (p: string) => state.perms.has(p) }) }));

import SellServices, { type Unsold } from "./SellServices";

const one = (id: string, name: string, price: string, alike: Unsold["alike"] = [], price_from = false): Unsold => ({ id, name, name_en: null, price, price_from, alike });
const item = (id: string, name: string, price: string) => ({ id, name, name_en: null, price });
const saved = vi.fn();

async function mount(items: Unsold[]) {
  state.perms = new Set(["helpdesk:manage", "inventory"]);
  state.get.mockImplementation(async (url: string) => (url === "/settings" ? { currency: "EGP" } : { items }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><SellServices queryKey={["unsold"]} onSaved={saved} /></QueryClientProvider>);
  await screen.findByRole("heading", { name: "خدمات لسه ما بتتباعش من ميزان" });
}
const save = () => screen.getByRole<HTMLButtonElement>("button", { name: "ابدأ بيعها" });
const sent = () => state.post.mock.lastCall![1].services;
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("the services not on sale yet", () => {
  it("go on sale together, each asked about answered as it was said", async () => {
    await mount([one("s1", "تنضيف لابتوب", "80.00", [item("p1", "خدمة تنضيف لابتوب", "100.00")], true), one("s2", "تنزيل ويندوز", "150.00"),
      one("s3", "تغيير معجون", "60.00", [item("p2", "خدمة تغيير معجون", "60.00")])]);
    expect(screen.getByText("عندك في المنتجات «خدمة تنضيف لابتوب» بـ 100.00 ج.م. هي نفس الخدمة؟")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: "أيوه، نفسها" })[0]);
    // What it will be is said before it is saved: the service's own price.
    expect(screen.getByRole("status").textContent).toContain("تنضيف لابتوب، من 80.00 ج.م");
    fireEvent.click(screen.getAllByRole("button", { name: "لأ، خدمة تانية" })[1]);
    state.post.mockResolvedValue({ items: [] });
    fireEvent.click(save());
    await waitFor(() => expect(saved).toHaveBeenCalled());
    expect(state.post).toHaveBeenCalledWith("/helpdesk/offerings/sell", expect.anything());
    expect(sent()).toEqual([{ id: "s2", same_as: null }, { id: "s1", same_as: "p1" }, { id: "s3", same_as: null }]);
    expect(screen.queryByRole("heading")).toBeNull();
  });

  it("without an answer, one asked about isn't sent and stays", async () => {
    const pair = one("s1", "تنضيف لابتوب", "80.00", [item("p1", "خدمة تنضيف", "100.00")]);
    await mount([pair]);
    expect(save().disabled).toBe(true);
    cleanup();
    await mount([pair, one("s2", "تنزيل ويندوز", "150.00")]);
    state.post.mockResolvedValue({ items: [pair] });
    fireEvent.click(save());
    await waitFor(() => expect(saved).toHaveBeenCalled());
    expect(sent()).toEqual([{ id: "s2", same_as: null }]);
    expect(screen.getByText(/هي نفس الخدمة؟/)).toBeTruthy();
  });

  it("two services can't both be the one product", async () => {
    const both = [item("p1", "خدمة تنضيف لابتوب", "100.00"), item("p2", "خدمة تنضيف", "50.00")];
    await mount([one("s1", "تنضيف لابتوب", "80.00", both), one("s2", "تنضيف", "40.00", both)]);
    const [first, second] = screen.getAllByRole("group");
    fireEvent.click(within(first).getByRole("button", { name: "خدمة تنضيف · 50.00 ج.م" }));
    expect(within(second).getByRole<HTMLButtonElement>("button", { name: "خدمة تنضيف · 50.00 ج.م" }).disabled).toBe(true);
    expect(within(second).getByRole<HTMLButtonElement>("button", { name: "خدمة تنضيف لابتوب · 100.00 ج.م" }).disabled).toBe(false);
  });

  it("are said only to who may change both the services and the products", () => {
    state.perms = new Set(["helpdesk:manage"]);
    render(<QueryClientProvider client={new QueryClient()}><SellServices queryKey={["unsold"]} onSaved={saved} /></QueryClientProvider>);
    expect(state.get).not.toHaveBeenCalledWith("/helpdesk/offerings/unsold");
  });
});
