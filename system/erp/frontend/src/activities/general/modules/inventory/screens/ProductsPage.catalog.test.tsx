// @vitest-environment jsdom
// What a product sells online with (ADR-020 P2-D1), on the product form: the brand (picked or
// added right there), the shop's own previous price, a value per spec in two languages, and the
// extra photos. Specs and photos are written once the product exists, like the main picture; an
// edit sends the clear flags for a brand or a previous price taken off.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const state = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn(), postForm: vi.fn(), del: vi.fn(), toast: vi.fn(),
  row: null as unknown }));

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { get: state.get, put: state.put, post: state.post, postForm: state.postForm, del: state.del },
}));
vi.mock("@/stores/auth", () => ({
  useAuth: (sel: any) => sel({ can: (p: string) => p === "inventory", tenant: null, user: { id: "u1" } }),
}));
vi.mock("@/components/ui", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/components/ui")>()),
  useToast: () => ({ toast: state.toast }),
}));
vi.mock("@app/components/AppShell", () => ({
  useBranch: () => ({ branchId: "w1", warehouses: [{ id: "w1", name: "المعادي" }, { id: "w2", name: "الدقي" }] }),
}));
vi.mock("@activities/general/modules/inventory/components/ProductDetail", () => ({
  ProductDetailModal: ({ productId, onEdit }: any) => productId ? <button type="button" onClick={() => onEdit(state.row)}>عدّل من الكارت</button> : null,
}));
vi.mock("@activities/general/modules/inventory/components/ProductAddress", () => ({
  PUBLIC_ADDRESS_KEY: "public-address", ProductAddressField: () => null,
}));

import ProductsPage from "./ProductsPage";
import { specsBody } from "../components/ProductCatalog";

const P1 = "00000000-0000-4000-8000-000000000001";
const NEW = "00000000-0000-4000-8000-000000000009";
const BRAND = "00000000-0000-4000-8000-0000000000b1";
const RAM = { id: "00000000-0000-4000-8000-0000000000a1", key: "ram", name: "الرامات", name_en: "RAM", unit: "GB", on_card: true, position: 1, products: 3 };
const SCREEN = { id: "00000000-0000-4000-8000-0000000000a2", key: "screen", name: "الشاشة", name_en: "Screen", unit: null, on_card: false, position: 2, products: 1 };
const row = { id: P1, name: "لابتوب", code: "C1", barcode: null, unit: "قطعة", retail_price: "21000.00", wholesale_price: "0.00",
  cost_price: null, company: null, category_id: null, subcategory_id: null, is_active: true, current_qty: null, image_url: null,
  brand_id: BRAND, compare_at_price: "23000.00", reorder_point: "7.000" };
state.row = row;

function serve() {
  state.get.mockImplementation((url: string) => {
    if (url === "/products") return Promise.resolve({ items: [row], total: 1, pages: 1 });
    if (url === "/brands") return Promise.resolve([{ id: BRAND, name: "Lenovo", name_en: null, products: 1 }]);
    if (url === "/product-specs") return Promise.resolve([RAM, SCREEN]);
    if (url === `/products/${P1}/specs`) return Promise.resolve([{ attribute_id: RAM.id, key: "ram", name: "الرامات", name_en: "RAM", unit: "GB", value: "16", value_en: null }]);
    if (url === `/products/${P1}/images`) return Promise.resolve([]);
    return Promise.reject(new Error("unexpected " + url));
  });
}

function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><MemoryRouter><ProductsPage /></MemoryRouter></QueryClientProvider>);
}

afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("shows a product's own reorder point, and clears it", async () => {
  serve();
  state.put.mockResolvedValue(row);
  mount();
  fireEvent.click((await screen.findAllByText("لابتوب"))[0]);
  fireEvent.click(await screen.findByRole("button", { name: "عدّل من الكارت" }));
  const point = () => document.getElementById("f-product-reorder_point") as HTMLInputElement;
  await waitFor(() => expect(point()?.value).toBe("7"));
  fireEvent.change(point(), { target: { value: "" } });
  fireEvent.click(screen.getByRole("button", { name: "حفظ الصنف" }));
  await waitFor(() => expect(state.put).toHaveBeenCalledWith(`/products/${P1}`, expect.objectContaining({ reorder_point: "0" })));
});

describe("the product form's website part", () => {
  it("sends the brand, the previous price and the specs of a new product once it exists", async () => {
    serve();
    state.post.mockResolvedValue({ id: NEW });
    state.put.mockResolvedValue([]);
    mount();
    fireEvent.click((await screen.findAllByRole("button", { name: /صنف جديد/ }))[0]);
    fireEvent.click(await screen.findByRole("button", { name: "تفاصيل أكتر" }));
    await waitFor(() => expect(document.getElementById("f-product-name")).toBeTruthy());
    fireEvent.change(document.getElementById("f-product-name")!, { target: { value: "لابتوب ديل" } });
    fireEvent.change(document.getElementById("f-product-retail_price")!, { target: { value: "18500" } });
    await screen.findByRole("option", { name: "Lenovo" });
    fireEvent.change(document.getElementById("f-product-brand_id")!, { target: { value: BRAND } });
    fireEvent.change(document.getElementById("f-product-compare_at_price")!, { target: { value: "20000" } });
    fireEvent.change(await screen.findByLabelText("الرامات (GB)"), { target: { value: "16" } });
    fireEvent.change(screen.getByLabelText("RAM (English)"), { target: { value: "16" } });
    // sf3 trial: "800 DPI" typed in the Arabic box reads left to right, not «DPI 800»; empty, the
    // box stays right to left for its Arabic placeholder.
    expect(screen.getByLabelText("الرامات (GB)").getAttribute("dir")).toBe("auto");
    expect(screen.getByLabelText("الشاشة").getAttribute("dir")).toBe("rtl");
    fireEvent.change(document.getElementById("f-product-lead_days")!, { target: { value: "2" } });
    fireEvent.change(screen.getByLabelText("مدة التجهيز: إلى"), { target: { value: "4" } });
    fireEvent.click(screen.getByRole("button", { name: "حفظ الصنف" }));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith(`/products/${NEW}/specs`, {
      values: [{ attribute_id: RAM.id, value: "16", value_en: "16" }] }));
    expect(state.post).toHaveBeenCalledWith("/products", expect.objectContaining({ brand_id: BRAND, compare_at_price: "20000",
      lead_days_min: 2, lead_days_max: 4 }));
  }, 15_000); // the whole form, typed field by field: already ~4.5 s on a quiet machine

  it("sends what is on the shelf with a new product, only when it was written and there is stock to have", async () => {
    serve();
    state.post.mockResolvedValue({ id: NEW });
    mount();
    fireEvent.click((await screen.findAllByRole("button", { name: /صنف جديد/ }))[0]);
    fireEvent.click(await screen.findByRole("button", { name: "تفاصيل أكتر" }));
    await waitFor(() => expect(document.getElementById("f-product-opening_qty")).toBeTruthy());
    fireEvent.change(document.getElementById("f-product-name")!, { target: { value: "كابل" } });
    fireEvent.change(document.getElementById("f-product-retail_price")!, { target: { value: "50" } });
    const save = screen.getByRole("button", { name: "حفظ الصنف" }) as HTMLButtonElement;
    const qty = () => document.getElementById("f-product-opening_qty") as HTMLInputElement | null;
    fireEvent.change(qty()!, { target: { value: "كتير" } });
    expect(save.disabled).toBe(true);
    fireEvent.change(qty()!, { target: { value: "٠" } });
    fireEvent.change(screen.getByLabelText("في أنهي فرع"), { target: { value: "w2" } });
    // A service or a product nobody counts isn't asked, and what was typed before isn't sent.
    fireEvent.change(document.getElementById("f-product-kind")!, { target: { value: "service" } });
    expect([qty(), document.getElementById("f-product-never_count")]).toEqual([null, null]);
    fireEvent.click(save);
    await waitFor(() => expect(state.post).toHaveBeenCalledWith("/products", expect.objectContaining({ kind: "service", never_count: false })));
    expect(state.post.mock.calls[0][1]).not.toHaveProperty("opening_qty");

    fireEvent.click((await screen.findAllByRole("button", { name: /صنف جديد/ }))[0]);
    fireEvent.click(await screen.findByRole("button", { name: "تفاصيل أكتر" }));
    await waitFor(() => expect(qty()).toBeTruthy());
    fireEvent.change(document.getElementById("f-product-name")!, { target: { value: "شاحن" } });
    fireEvent.change(document.getElementById("f-product-retail_price")!, { target: { value: "50" } });
    fireEvent.change(qty()!, { target: { value: "٠" } });
    fireEvent.click(screen.getByRole("button", { name: "حفظ الصنف" }));
    await waitFor(() => expect(state.post).toHaveBeenLastCalledWith("/products", expect.objectContaining({
      kind: "stocked", opening_qty: "0", opening_warehouse_id: "w1" })));
  }, 15_000);

  it("adds a new brand from the field itself", async () => {
    serve();
    state.post.mockImplementation((url: string) => url === "/brands"
      ? Promise.resolve({ id: "00000000-0000-4000-8000-0000000000b2", name: "Dell", name_en: null, products: 0 })
      : Promise.resolve({ id: NEW }));
    mount();
    fireEvent.click((await screen.findAllByRole("button", { name: /صنف جديد/ }))[0]);
    fireEvent.click(await screen.findByRole("button", { name: "تفاصيل أكتر" }));
    await screen.findByRole("option", { name: "Lenovo" });
    fireEvent.change(document.getElementById("f-product-brand_id")!, { target: { value: "__new__" } });
    fireEvent.change(await screen.findByPlaceholderText("اسم الماركة"), { target: { value: "Dell" } });
    fireEvent.click(screen.getByRole("button", { name: "أضف" }));
    await waitFor(() => expect(state.post).toHaveBeenCalledWith("/brands", { name: "Dell" }));
  });

  it("an edit loads the saved specs and clears a brand and a previous price taken off", async () => {
    serve();
    state.put.mockResolvedValue({ ...row });
    mount();
    fireEvent.click(await screen.findByText("لابتوب"));
    fireEvent.click(await screen.findByRole("button", { name: "عدّل من الكارت" }));
    await waitFor(() => expect((screen.getByLabelText("الرامات (GB)") as HTMLInputElement).value).toBe("16"));
    expect((document.getElementById("f-product-compare_at_price") as HTMLInputElement).value).toBe("23000.00");
    fireEvent.change(document.getElementById("f-product-brand_id")!, { target: { value: "" } });
    fireEvent.change(document.getElementById("f-product-compare_at_price")!, { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("الشاشة"), { target: { value: "15.6" } });
    fireEvent.click(screen.getByRole("button", { name: "حفظ الصنف" }));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith(`/products/${P1}/specs`, { values: [
      { attribute_id: RAM.id, value: "16", value_en: null }, { attribute_id: SCREEN.id, value: "15.6", value_en: null }] }));
    expect(state.put).toHaveBeenCalledWith(`/products/${P1}`, expect.objectContaining({ clear_brand: true, clear_compare_at: true,
      clear_lead_days: true }));
  });

  it("writes every spec with an Arabic value, in the specs' order, and drops empty ones", () => {
    expect(specsBody([RAM, SCREEN] as never, {
      [SCREEN.id]: { value: " 15.6 بوصة ", value_en: "15.6 in" }, [RAM.id]: { value: "  ", value_en: "x" },
    })).toEqual({ values: [{ attribute_id: SCREEN.id, value: "15.6 بوصة", value_en: "15.6 in" }] });
  });
});

describe("the product's description in two languages (E1-06)", () => {
  it("writes the Arabic and the English side by side, as rich text", async () => {
    serve();
    state.post.mockResolvedValue({ id: NEW });
    state.put.mockResolvedValue([]);
    mount();
    fireEvent.click((await screen.findAllByRole("button", { name: /صنف جديد/ }))[0]);
    fireEvent.click(await screen.findByRole("button", { name: "تفاصيل أكتر" }));
    await waitFor(() => expect(document.getElementById("f-product-name")).toBeTruthy());
    fireEvent.change(document.getElementById("f-product-name")!, { target: { value: "لابتوب ديل" } });
    fireEvent.change(document.getElementById("f-product-retail_price")!, { target: { value: "18500" } });
    const ar = screen.getByRole("textbox", { name: "الوصف بالعربي" });
    const en = screen.getByRole("textbox", { name: "الوصف بالإنجليزي" });
    expect([ar.getAttribute("dir"), en.getAttribute("dir"), en.getAttribute("lang")]).toEqual(["rtl", "ltr", "en"]);
    ar.innerHTML = "<p>لابتوب <strong>خفيف</strong></p>";
    fireEvent.input(ar);
    en.innerHTML = "<ul><li>16 GB RAM</li></ul>";
    fireEvent.input(en);
    fireEvent.click(screen.getByRole("button", { name: "حفظ الصنف" }));
    await waitFor(() => expect(state.post).toHaveBeenCalledWith("/products", expect.objectContaining({
      description: "<p>لابتوب <strong>خفيف</strong></p>", description_en: "<ul><li>16 GB RAM</li></ul>" })));
  });

  it("an edit opens both, and an emptied English description is cleared", async () => {
    serve();
    state.row = { ...row, description: "سطر أول\nسطر تاني", description_en: "<p>A light laptop</p>" };
    state.put.mockResolvedValue({ ...row });
    try {
      mount();
      fireEvent.click(await screen.findByText("لابتوب"));
      fireEvent.click(await screen.findByRole("button", { name: "عدّل من الكارت" }));
      const ar = await screen.findByRole("textbox", { name: "الوصف بالعربي" });
      const en = screen.getByRole("textbox", { name: "الوصف بالإنجليزي" });
      // A description written as plain text before the editor opens as its lines.
      expect(ar.innerHTML).toBe("<p>سطر أول</p><p>سطر تاني</p>");
      expect(en.innerHTML).toBe("<p>A light laptop</p>");
      en.innerHTML = "<p><br></p>";
      fireEvent.input(en);
      fireEvent.click(screen.getByRole("button", { name: "حفظ الصنف" }));
      await waitFor(() => expect(state.put).toHaveBeenCalledWith(`/products/${P1}`, expect.objectContaining({
        description: "سطر أول\nسطر تاني", description_en: "" })));
    } finally {
      state.row = row;
    }
  });
});

describe("the products a profit has no cost for", () => {
  it("lists those only, until all are asked for", async () => {
    serve();
    const plain = state.get.getMockImplementation()!;
    state.get.mockImplementation((url: string) => plain(url.split("?")[0]));
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[`/products?no_cost=${P1},${NEW}`]}><ProductsPage /></MemoryRouter></QueryClientProvider>);
    await screen.findByText("الأصناف دي اتباعت من غير تكلفة. افتح الصنف واكتب تكلفته.");
    expect(state.get).toHaveBeenCalledWith(`/products?ids=${P1}&ids=${NEW}`, expect.objectContaining({ status: "active", page: 1 }));
    fireEvent.click(screen.getByRole("button", { name: "اعرض كل الأصناف" }));
    await waitFor(() => expect(state.get).toHaveBeenCalledWith("/products", expect.objectContaining({ page: 1 })));
    expect(screen.queryByText(/اتباعت من غير تكلفة/)).toBeNull();
  });
});
