// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(async () => undefined) }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, post } }));

import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import { FirstSteps, type FirstStepsStatus } from "./FirstSteps";

const ORDER = ["product", "printer", "sale", "website"] as const;
const status = (done: string[], more: Partial<FirstStepsStatus> = {}): FirstStepsStatus =>
  ({ show: true, products: 0, shift_open: false, steps: ORDER.map((id) => ({ id, done: done.includes(id) })), ...more });

function open(answer: FirstStepsStatus, permissions = ["settings"]) {
  get.mockResolvedValue(answer);
  useAuth.setState({ token: "t", user: { id: "u1", permissions }, tenant: { id: "t1", name: "x", slug: "nour", sector: "retail" } } as never);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><FirstSteps /></MemoryRouter></QueryClientProvider>);
}
beforeEach(() => { get.mockReset(); post.mockClear(); useI18nStore.setState({ locale: "ar" }); });
afterEach(cleanup);

describe("the first steps of a new shop", () => {
  it("lists what is left, each with where to do it", async () => {
    open(status(["product"], { products: 3 }));
    expect(await screen.findByText("خلصت 1 من 4")).toBeTruthy();
    const [product, printer, sale, website] = screen.getAllByRole("listitem");
    expect(within(product).queryByRole("button")).toBeNull();
    expect(within(product).queryByRole("link")).toBeNull();
    expect(within(printer).getByRole("button", { name: "جهّز الطابعة" })).toBeTruthy();
    expect(within(sale).getByRole("link", { name: "افتح وردية" }).getAttribute("href")).toMatch(/\/shifts$/);
    expect(within(website).getByRole("link").getAttribute("href")).toMatch(/\/website$/);
  });

  it("sends the first sale to the till once a shift is open", async () => {
    open(status([], { shift_open: true }));
    expect((await screen.findByRole("link", { name: "ابدأ البيع" })).getAttribute("href")).toMatch(/\/pos$/);
  });

  it("asks a shop that repairs for its first device", async () => {
    open(status(["product", "printer", "sale"], { steps: [...ORDER.slice(0, 3), "repair" as const, ORDER[3]].map((id) => ({ id, done: ["product", "printer", "sale"].includes(id) })) }));
    expect(await screen.findByText("استلم أول جهاز")).toBeTruthy();
    expect(screen.getByRole("link", { name: "استلم جهاز" }).getAttribute("href")).toMatch(/\/repairs\?new=1$/);
  });

  it("shows a module's own steps with its words, each opening its screen, and skips one it doesn't know", async () => {
    open(status([], { title: { title: "جهّز مطعمك", title_en: "Set up your restaurant" }, steps: [{ id: "restaurant.menu", done: true }, { id: "restaurant.paper", done: false }, { id: "restaurant.order", done: false }, { id: "restaurant.later", done: false }] }));
    expect(await screen.findByText("خلصت 1 من 3")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "جهّز مطعمك" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "افتح صفحة الطباعة" }).getAttribute("href")).toMatch(/\/print$/);
    expect(screen.getByRole("link", { name: "افتح الصالة" }).getAttribute("href")).toMatch(/\/restaurant\/tables$/);
  });

  it("goes away when hidden", async () => {
    open(status([]));
    fireEvent.click(await screen.findByRole("button", { name: "اخفيها" }));
    await waitFor(() => expect(screen.queryByText("جهّز محلك")).toBeNull());
    expect(post).toHaveBeenCalledWith("/platform/first-steps/hide", {});
  });

  it("isn't there when the server says it isn't needed, and isn't asked for by a cashier", async () => {
    open(status([...ORDER], { show: false }));
    await waitFor(() => expect(get).toHaveBeenCalled());
    expect(screen.queryByText("جهّز محلك")).toBeNull();
    cleanup();
    get.mockClear();
    open(status([]), ["pos"]);
    expect(get).not.toHaveBeenCalled();
  });

  it("reads in English", async () => {
    useI18nStore.setState({ locale: "en" });
    open(status([]));
    await screen.findByText("0 of 4 done");
    expect(document.body.textContent).not.toMatch(/[\u0600-\u06FF]/);
  });
});
