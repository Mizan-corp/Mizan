// @vitest-environment jsdom
// The new product form: what it asks for first, what waits under «تفاصيل أكتر», and what it says of the quantity.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const { get, post, put } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, post, put } }));

import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import ProductsPage from "./ProductsPage";

const WH = "00000000-0000-4000-8000-0000000000w1";
const row = (id: string, name: string, more: object) => ({ id, name, code: null, barcode: null, unit: "قطعة", retail_price: "10", wholesale_price: "0",
  cost_price: "5", company: null, category_id: null, subcategory_id: null, is_active: true, image_url: null, stock_status: "tracked", current_qty: "0", ...more });

function open(permissions = ["inventory"], warehouses = [{ id: WH, name: "الفرع الرئيسي", mine: true }]) {
  localStorage.setItem("mizan.branch", WH);
  useAuth.setState({ token: "t", user: { id: "u1", permissions }, tenant: { id: "t1", name: "x", slug: "nour", sector: "retail" } } as never);
  get.mockImplementation((url: string) => {
    if (url === "/products") return Promise.resolve({ total: 4, pages: 1, items: [
      row("p1", "كراسة", { current_qty: "0" }), row("p2", "قلم", { stock_status: "untracked", current_qty: null }),
      row("p3", "تصوير", { kind: "service", stock_status: "untracked", current_qty: null }), row("p4", "أكياس", { never_count: true, current_qty: null })] });
    if (url === "/stock/warehouses") return Promise.resolve(warehouses);
    return Promise.reject(new Error("unexpected " + url));
  });
  post.mockResolvedValue({ id: "new" });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ProductsPage /></MemoryRouter></QueryClientProvider>);
}
const el = (id: string) => document.getElementById(`f-product-${id}`) as HTMLInputElement | null;
const type = (id: string, value: string) => fireEvent.change(el(id)!, { target: { value } });
async function newProduct() {
  await screen.findByText("كراسة");
  fireEvent.click(screen.getByRole("button", { name: /صنف جديد/ }));
  await waitFor(() => expect(el("name")).toBeTruthy());
  type("name", "مسطرة");
  type("retail_price", "15");
}
async function saved() {
  fireEvent.click(screen.getByRole("button", { name: "حفظ الصنف" }));
  await waitFor(() => expect(post).toHaveBeenCalled());
  return post.mock.calls[0][1] as Record<string, unknown>;
}
beforeEach(() => { get.mockReset(); post.mockReset(); useI18nStore.setState({ locale: "ar" }); });
afterEach(cleanup);

describe("the new product form", { timeout: 15_000 }, () => {
  it("asks for the six things first, and keeps the rest under one button", async () => {
    open(); await newProduct();
    await waitFor(() => expect(el("opening_qty")).toBeTruthy());
    for (const id of ["name", "retail_price", "cost_price", "opening_qty", "barcode", "image"]) expect(el(id), id).toBeTruthy();
    for (const id of ["reorder_point", "kind", "category_id", "wholesale_price", "description"]) expect(el(id), id).toBeNull();
    const more = screen.getByRole("button", { name: "تفاصيل أكتر" });
    expect(more.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(more);
    for (const id of ["kind", "category_id", "wholesale_price", "reorder_point", "lead_days", "allow_backorder"]) expect(el(id), id).toBeTruthy();
    // A service has no stock to count or to run out of.
    type("kind", "service");
    for (const id of ["opening_qty", "reorder_point", "never_count", "lead_days", "allow_backorder"]) expect(el(id), id).toBeNull();
  });

  it("says a product can be counted later, and sends no quantity when it is left empty", async () => {
    open(); await newProduct();
    await waitFor(() => expect(el("opening_qty")).toBeTruthy());
    expect(screen.getByText("مش عارف العدد؟ سيبها فاضية وعدّه بعدين.")).toBeTruthy();
    const body = await saved();
    expect(body).toMatchObject({ kind: "stocked" });
    expect(Object.keys(body).filter((k) => k.startsWith("opening"))).toEqual([]);
  });

  it("asks about «1,500» of a weight, and saves the answer tapped", async () => {
    open(); await newProduct();
    await waitFor(() => expect(el("opening_qty")).toBeTruthy());
    if (!el("unit")) fireEvent.click(screen.getByRole("button", { name: "تفاصيل أكتر" }));
    type("unit", "كجم");
    type("cost_price", "8");
    type("opening_qty", "1,500");
    const save = () => screen.getByRole("button", { name: "حفظ الصنف" }) as HTMLButtonElement;
    expect(save().disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "1.5 كجم" }));
    expect(save().disabled).toBe(false);
    expect(await saved()).toMatchObject({ unit: "كجم", opening_qty: "1.5" });
  });

  it("says a price of 0 can't be sold, and still saves it", async () => {
    open(); await newProduct();
    const says = () => screen.queryByText(/مش هيتباع لحد ما/);
    expect(says()).toBeNull();
    type("retail_price", "");
    expect(says()).toBeNull(); // nothing written yet
    for (const zero of ["0", "0.00", "٠"]) {
      type("retail_price", zero);
      expect(says(), zero).toBeTruthy();
    }
    fireEvent.click(screen.getByRole("button", { name: "تفاصيل أكتر" }));
    type("wholesale_price", "12");
    expect(says()).toBeNull();
    expect(screen.getByText(/هيتباع بالجملة بس/)).toBeTruthy();
    type("wholesale_price", "");
    type("retail_price", "0");
    expect(await saved()).toMatchObject({ retail_price: "0" });
  });

  it("asks about «1,500» of a weight in the reorder point too", async () => {
    open(); await newProduct();
    fireEvent.click(screen.getByRole("button", { name: "تفاصيل أكتر" }));
    type("unit", "كجم");
    type("reorder_point", "1,500");
    const save = () => screen.getByRole("button", { name: "حفظ الصنف" }) as HTMLButtonElement;
    expect(save().disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "1500 كجم" }));
    expect(await saved()).toMatchObject({ reorder_point: "1500" });
  });

  it("saves the reorder point from the details, and none when it is left empty", async () => {
    open(); await newProduct();
    fireEvent.click(screen.getByRole("button", { name: "تفاصيل أكتر" }));
    type("reorder_point", "قليل");
    expect((screen.getByRole("button", { name: "حفظ الصنف" }) as HTMLButtonElement).disabled).toBe(true);
    type("reorder_point", "١٠");
    expect(await saved()).toMatchObject({ reorder_point: "10" });
    cleanup(); post.mockClear();
    open(); await newProduct();
    expect(await saved()).toMatchObject({ reorder_point: "0" });
  });

  it("reads prices typed in Arabic digits, and says which one it can't read", async () => {
    open(); await newProduct();
    fireEvent.click(screen.getByRole("button", { name: "تفاصيل أكتر" }));
    type("retail_price", "٣٣٫٥"); type("wholesale_price", "٣٠,٢٥"); type("cost_price", "۲۰"); type("compare_at_price", "١٬٢٥٠");
    expect(screen.queryByRole("alert")).toBeNull();
    const button = () => screen.getByRole("button", { name: "حفظ الصنف" }) as HTMLButtonElement;
    for (const bad of ["abc", "-5", "33.555"]) {
      type("retail_price", bad);
      expect(screen.getByRole("alert").textContent, bad).toMatch(/33\.50 مثلًا|بالسالب/);
      expect(screen.getByText("راجع الأرقام في: سعر التجزئة")).toBeTruthy();
      expect(button().disabled).toBe(true);
    }
    type("retail_price", "٣٣٫٥");
    expect(await saved()).toMatchObject({ retail_price: "33.5", wholesale_price: "30.25", cost_price: "20", compare_at_price: "1250" });
  });

  it("says what a missing cost does to the profits, and refuses what isn't a number", async () => {
    open(); await newProduct();
    await waitFor(() => expect(el("opening_qty")).toBeTruthy());
    expect(screen.queryByText(/هتتحسب في الأرباح/)).toBeNull();
    type("opening_qty", "١٢");
    expect(screen.getByText(/هتتحسب في الأرباح/)).toBeTruthy();
    type("cost_price", "١٠");
    expect(screen.queryByText(/هتتحسب في الأرباح/)).toBeNull();
    type("opening_qty", "تلاتة");
    expect(screen.getByRole("alert").textContent).toContain("اكتب رقم");
    expect((screen.getByRole("button", { name: "حفظ الصنف" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

it("never shows 0 for a product that has no quantity", async () => {
  open();
  await screen.findByText("كراسة");
  const cell = (name: string) => screen.getByText(name).closest("tr")!.textContent!;
  expect(cell("كراسة")).toContain("0 قطعة");
  expect(cell("قلم")).toContain("لسه ما اتجردش");
  expect(cell("تصوير")).toContain("خدمة");
  expect(cell("أكياس")).toContain("ما بيتعدّش");
});

describe("the cost of a product already bought", { timeout: 15_000 }, () => {
  it("says beside the field that the average cost isn't changed by it", async () => {
    open();
    const list = get.getMockImplementation()!;
    get.mockImplementation((url: string, ...rest: unknown[]) =>
      url === "/products/p1" ? Promise.resolve(row("p1", "كراسة", { cost_price: "12.00", avg_cost: "12.0000" })) : list(url, ...rest));
    fireEvent.click(await screen.findByText("كراسة"));
    fireEvent.click(await screen.findByRole("button", { name: "تعديل" }));
    await waitFor(() => expect(el("cost_price")?.value).toBe("12.00"));
    expect(screen.queryByText(/محسوبة على متوسط التكلفة/)).toBeNull();
    type("cost_price", "20");
    expect(screen.getByText(/محسوبة على متوسط التكلفة 12\.00،/)).toBeTruthy();
    type("cost_price", "");
    expect(screen.queryByText(/محسوبة على متوسط التكلفة/)).toBeNull();
  });
});
