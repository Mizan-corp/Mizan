// @vitest-environment jsdom
// The tax authority's codes of what a shop sells (ETA slice R2): a category's code stands in for its
// products', a product's own wins once it is ready, factory barcodes are offered and never taken by
// themselves, and units with more than one meaning are asked about.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { arabicShown } from "@app/testing/arabicShown";

const calls = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn(), postForm: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: calls }));

import { ApiError } from "@/lib/api";
import { useI18nStore } from "@/i18n";
import EtaCodesPage from "./EtaCodesPage";

const CODES = {
  products: { all: 120, own: 3, category: 80, waiting: 2, without: 37, barcodes: 12 },
  categories: [{ id: "c1", name: "لابتوب", name_en: "Laptops", code: null, products: 40, without: 37 }, { id: "c2", name: "شاشات", name_en: "Monitors", code: "10001101", products: 1, without: 0 }],
  delivery: { code: null, needed: false },
  units: [{ unit: "Piece", products: 118, code: "EA" }, { unit: "Tin", products: 2, code: null }],
  unit_choices: [{ code: "EA", ar: "قطعة / عدد", en: "Each" }, { code: "BOX", ar: "صندوق / علبة", en: "Box" }],
};
const LAPTOP = { id: "p1", name: "لابتوب HP", name_en: "HP laptop", barcode: "6221031490958", code: null, approved: null, uses: null };
const list = (items: object[], total = items.length) => ({ total, page: 1, size: 50, items });

function mount(codes: object | Error = CODES, products: object = list([LAPTOP]), locale: "ar" | "en" = "en") {
  useI18nStore.setState({ locale });
  document.documentElement.lang = locale;
  calls.get.mockImplementation((path: string) => path.startsWith("/eta/codes/products") ? Promise.resolve(products) : codes instanceof Error ? Promise.reject(codes) : Promise.resolve(codes));
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><EtaCodesPage /></MemoryRouter></QueryClientProvider>);
}
const part = (name: string) => within(screen.getByRole("region", { name }));

beforeEach(() => { for (const m of ["put", "post"] as const) calls[m].mockResolvedValue(CODES); });
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); document.documentElement.lang = "ar"; });

describe("the codes of what the shop sells", () => {
  it("says how many products have no code, and lists those first", async () => {
    mount();
    expect(await screen.findByText("37 of 120 products have no code yet")).toBeTruthy();
    expect(await part("Products").findByText("HP laptop")).toBeTruthy();
    expect(calls.get).toHaveBeenCalledWith("/eta/codes/products?show=without&q=&page=1");
    expect(part("Products").getByRole("button", { name: "No code (37)" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("saves a category's code for its products", async () => {
    mount();
    await screen.findByText("37 of 120 products have no code yet");
    const box = part("Categories");
    expect(box.queryByRole("button", { name: "Save the code of Laptops" })).toBeNull();
    fireEvent.change(box.getByLabelText("Code of Laptops"), { target: { value: "10001115" } });
    fireEvent.click(box.getByRole("button", { name: "Save the code of Laptops" }));
    await waitFor(() => expect(calls.put).toHaveBeenCalledWith("/eta/codes/categories/c1?lang=en", { code: "10001115" }));
  });

  it("asks for the categories whose products lack a code, and shows the rest on request", async () => {
    const empty = { id: "c3", name: "إكسسوارات", name_en: "Accessories", code: null, products: 0, without: 0 };
    calls.put.mockResolvedValue({ ...CODES, categories: [{ ...CODES.categories[0], code: "10001115", without: 0 }, CODES.categories[1], empty] });
    mount({ ...CODES, categories: [...CODES.categories, empty] });
    await screen.findByText("37 of 120 products have no code yet");
    const box = part("Categories");
    expect(box.getAllByRole("textbox").map((x) => x.getAttribute("aria-label"))).toEqual(["Code of Laptops"]);
    fireEvent.change(box.getByLabelText("Code of Laptops"), { target: { value: "10001115" } });
    fireEvent.click(box.getByRole("button", { name: "Save the code of Laptops" }));
    await waitFor(() => expect(calls.put).toHaveBeenCalled());
    expect((box.getByLabelText("Code of Laptops") as HTMLInputElement).value).toBe("10001115");  // it stays, to be looked at again
    fireEvent.click(box.getByRole("button", { name: "All categories (3)" }));
    expect(box.getAllByRole("textbox")).toHaveLength(3);
    expect((box.getByLabelText("Code of Monitors") as HTMLInputElement).value).toBe("10001101");
    expect(box.queryByRole("button", { name: /^All categories/ })).toBeNull();
    cleanup();
    mount({ ...CODES, categories: [CODES.categories[1]] });
    expect(await screen.findByText("No category has products without a code.")).toBeTruthy();
  });

  it("asks whether an EG- code was approved, and not about the others", async () => {
    mount();
    const box = within(await screen.findByRole("region", { name: "Products" }));
    const input = await box.findByLabelText("Code of HP laptop");
    fireEvent.change(input, { target: { value: "6221031490958" } });
    expect(box.queryByRole("switch")).toBeNull();
    fireEvent.change(input, { target: { value: "EG-987654321-LAP1" } });
    fireEvent.click(box.getByRole("switch", { name: "The tax authority approved it" }));
    fireEvent.click(box.getByRole("button", { name: "Save the code of HP laptop" }));
    await waitFor(() => expect(calls.put).toHaveBeenCalledWith("/eta/codes/products/p1?lang=en", { code: "EG-987654321-LAP1", approved: true }));
  });

  it("says which code is used while a product's own waits", async () => {
    mount(CODES, list([{ ...LAPTOP, code: "EG-987654321-LAP1", approved: false, uses: "10001101" }]));
    expect(await screen.findByText("Uses its category's code until the tax authority approves its own: 10001101")).toBeTruthy();
    cleanup();
    mount(CODES, list([{ ...LAPTOP, code: "EG-987654321-LAP1", approved: false, uses: "10001101" }]), "ar");
    expect(await screen.findByText("بيستخدم كود التصنيف لحد ما المصلحة توافق: 10001101")).toBeTruthy();
    cleanup();
    mount(CODES, list([{ ...LAPTOP, uses: "10001101" }]), "ar"); // it has none of its own
    expect(await screen.findByText("بيستخدم كود التصنيف: 10001101")).toBeTruthy();
  });

  it("offers the factory barcodes and takes them only when told to", async () => {
    mount();
    const button = await screen.findByRole("button", { name: "Use the factory barcode of 12 products" });
    expect(calls.post).not.toHaveBeenCalled();
    fireEvent.click(button);
    await waitFor(() => expect(calls.post).toHaveBeenCalledWith("/eta/codes/barcodes?lang=en", undefined));
  });

  it("searches, filters and turns pages", async () => {
    mount(CODES, list([LAPTOP], 120));
    await screen.findByText("HP laptop");
    fireEvent.click(screen.getByRole("button", { name: "Next page" }));
    await waitFor(() => expect(calls.get).toHaveBeenCalledWith("/eta/codes/products?show=without&q=&page=2"));
    fireEvent.click(screen.getByRole("button", { name: "All (120)" }));
    await waitFor(() => expect(calls.get).toHaveBeenCalledWith("/eta/codes/products?show=all&q=&page=1"));
    fireEvent.change(screen.getByRole("searchbox", { name: "Search the products" }), { target: { value: "hp &" } });
    await waitFor(() => expect(calls.get).toHaveBeenCalledWith("/eta/codes/products?show=all&q=hp%20%26&page=1"));
  });

  it("asks what a unit is when it could be several", async () => {
    mount();
    await screen.findByText("37 of 120 products have no code yet");
    const box = part("Units");
    expect((box.getByLabelText("Unit: Piece") as HTMLSelectElement).value).toBe("EA");
    expect((box.getByLabelText("Unit: Tin") as HTMLSelectElement).value).toBe("");
    fireEvent.change(box.getByLabelText("Unit: Tin"), { target: { value: "BOX" } });
    await waitFor(() => expect(calls.put).toHaveBeenCalledWith("/eta/units?lang=en", { unit: "Tin", code: "BOX" }));
  });

  it("asks for delivery's code only once the shop delivers", async () => {
    mount();
    await screen.findByText("37 of 120 products have no code yet");
    expect(screen.queryByRole("region", { name: "Delivery" })).toBeNull();
    cleanup();
    mount({ ...CODES, delivery: { code: null, needed: true } });
    const box = within(await screen.findByRole("region", { name: "Delivery" }));
    fireEvent.change(box.getByLabelText("Code of Delivery"), { target: { value: "EG-987654321-DEL" } });
    fireEvent.click(box.getByRole("button", { name: "Save the code of Delivery" }));
    await waitFor(() => expect(calls.put).toHaveBeenCalledWith("/eta/codes/delivery?lang=en", { code: "EG-987654321-DEL" }));
  });

  it("shows a refusal beside its code", async () => {
    calls.put.mockRejectedValue(new ApiError(422, "That isn't one of the tax authority's codes"));
    mount();
    await screen.findByText("37 of 120 products have no code yet");
    const box = part("Categories");
    fireEvent.change(box.getByLabelText("Code of Laptops"), { target: { value: "LAP1" } });
    fireEvent.click(box.getByRole("button", { name: "Save the code of Laptops" }));
    expect((await box.findByRole("alert")).textContent).toContain("That isn't one");
    expect((box.getByLabelText("Code of Laptops") as HTMLInputElement).value).toBe("LAP1");
  });

  it("isn't there for a workspace it is off for, and writes no Arabic of its own in English", async () => {
    mount(new ApiError(404, "Not Found"));
    expect(await screen.findByText("This page doesn't exist")).toBeTruthy();
    cleanup();
    mount();
    await screen.findByText("HP laptop");
    expect(arabicShown()).toEqual([]);
  });

  it("counts in Arabic", async () => {
    mount({ ...CODES, products: { ...CODES.products, without: 0, barcodes: 2 } }, list([]), "ar");
    expect(await screen.findByText("كل الأصناف ليها كود")).toBeTruthy();
    expect(screen.getByRole("button", { name: "استخدم باركود المصنع لصنفين" })).toBeTruthy();
    expect(await screen.findByText("مفيش أصناف هنا.")).toBeTruthy();
    cleanup();
    mount({ ...CODES, categories: [{ ...CODES.categories[1], products: 0 }] }, list([]), "ar");
    expect(await screen.findByRole("button", { name: "استخدم باركود المصنع لـ 12 صنف" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^كل التصنيفات/ }));
    expect(part("التصنيفات").getByText("مفيش أصناف")).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/EG-(?!\u200e)/); // the dash stays on its side in Arabic
  });
});
