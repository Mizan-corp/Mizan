// @vitest-environment jsdom
// Products in English (E1-06b part 2). In English mode the products screen, its add and edit
// dialog, «الماركات والمواصفات» and a product's card write their own words in English. They name
// products, categories, brands, specs and the form's fields and sections by their English names;
// shop data with no English name shows as written, marked lang="ar". The Arabic screen is unchanged.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { arabicShown } from "@app/testing/arabicShown";

const state = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { get: state.get, put: state.put, post: state.post, del: vi.fn(), postForm: vi.fn() },
}));
vi.mock("@/stores/auth", () => ({
  useAuth: (sel: any) => sel({ can: () => true, tenant: null, user: { id: "u1" } }),
}));

import ProductsPage from "./ProductsPage";
import { useI18nStore } from "@/i18n";
import { SITE_CONSENT_VERSION, SITE_WORDING_ID } from "../components/ProductSite";

const P1 = "00000000-0000-4000-8000-000000000001";
const P2 = "00000000-0000-4000-8000-000000000002";
const DRINKS = "00000000-0000-4000-8000-00000000000a";
const GROCERY = "00000000-0000-4000-8000-00000000000b";
const TEA = "00000000-0000-4000-8000-00000000000c";
const product = (id: string, name: string, name_en: string | null, extra: object = {}) => ({
  id, name, name_en, code: id === P1 ? "TEA-1" : "CF-2", barcode: null, unit: "قطعة", retail_price: "45.00", wholesale_price: "40.00",
  cost_price: "30.00", company: null, category_id: DRINKS, subcategory_id: id === P1 ? TEA : null, is_active: true,
  current_qty: "12", image_url: null, ...extra,
});
const field = (key: string, label: string, label_en: string | null, more: object = {}) =>
  ({ key, label, label_en, builtin: true, locked: false, ...more });
const FORM = {
  record: "product", label: "المنتج", label_en: "Product", custom: false, hidden: [],
  sections: [
    { id: "main", label: "البيانات الأساسية", label_en: "Basic details", fields: [
      field("name", "الاسم", "Name", { locked: true }), field("name_en", "الاسم بالإنجليزي", "English name"),
      field("slug", "عنوان الصفحة", "Page address"), field("barcode", "الباركود", "Barcode"), field("unit", "الوحدة", "Unit"),
      field("retail_price", "سعر التجزئة", "Retail price", { locked: true }), field("wholesale_price", "سعر الجملة", "Wholesale price"),
      field("cost_price", "سعر التكلفة", "Cost price"), field("tax_code", "الضريبة", "Tax"),
      field("category_id", "التصنيف", "Category"), field("subcategory_id", "التصنيف الفرعي", "Subcategory"),
      field("kind", "منتج ولا خدمة", "Product or service"), field("never_count", "ما تعدّوش", "Don't count it"),
      field("opening_qty", "عندك كام منه دلوقتي؟", "How many do you have now?"), field("allow_backorder", "البيع بدون رصيد", "Sell when out of stock"),
      field("lead_days", "مدة التجهيز", "Lead time"), field("image", "الصورة", "Picture"), field("brand_id", "الماركة", "Brand"),
      field("compare_at_price", "السعر قبل الخصم", "Price before discount"), field("description", "الوصف", "Description"),
      field("warranty", "الضمان", "Warranty"), field("warranty_en", "الضمان بالإنجليزي", "Warranty in English"),
      field("specs", "المواصفات", "Specs"), field("gallery", "صور زيادة", "More photos"),
    ] },
    { id: "extra", label: "بيانات إضافية", label_en: "More details", fields: [
      { key: "imei", label: "رقم IMEI", label_en: "IMEI", type: "text", builtin: false, locked: false },
      // The owner's own field with no English name: shown as written.
      { key: "cover", label: "لون الغلاف", label_en: "", type: "choice", builtin: false, locked: false,
        options: [{ value: "red", label: "أحمر", label_en: "Red" }, { value: "blue", label: "أزرق", label_en: "" }] },
    ] },
  ],
};
const SITE = {
  consent_version: SITE_CONSENT_VERSION, wording: SITE_WORDING_ID, recorded_schema: SITE_CONSENT_VERSION,
  show_prices: true, show_images: true, currency: "EGP", on_site: [P1],
  counts: { active: 2, on_site: 1, no_photo: 2 }, limit: 200, needs_align: [], public_ready: true,
};

function serve() {
  state.get.mockImplementation(async (url: string) => {
    if (url === "/products") return { items: [product(P1, "شاي العروسة", "Arousa tea"), product(P2, "بن محوج", null)], total: 2, pages: 1 };
    if (url === "/categories") return [{ id: DRINKS, name: "مشروبات", name_en: "Drinks", code: null },
                                       { id: GROCERY, name: "بقالة", name_en: null, code: null }];
    if (url === "/subcategories") return [{ id: TEA, name: "شاي", name_en: "Tea", code: null, category_id: DRINKS }];
    if (url === "/site/module-settings/inventory/simple") return SITE;
    if (url === "/settings/forms/product") return FORM;
    if (url === "/settings/vat") return { vat_registered: true, prices_include_vat: true, tax_number: "", tax_number_display: "",
      default_code: "standard", codes: [{ code: "standard", label: "خاضع للضريبة (14%)", rate: 0.14 },
        { code: "zero", label: "خاضع بنسبة صفر", rate: 0 }, { code: "exempt", label: "معفى من الضريبة", rate: 0 }] };
    if (url === "/brands") return [{ id: "b1", name: "العروسة", name_en: "Arousa", products: 1 }, { id: "b2", name: "الدوحة", name_en: null, products: 0 }];
    if (url === "/product-specs") return [
      { id: "s1", key: "weight", name: "الوزن", name_en: "Weight", unit: "جم", on_card: true, position: 0, products: 1 },
      { id: "s2", key: "origin", name: "بلد المنشأ", name_en: null, unit: null, on_card: false, position: 1, products: 0 }];
    if (url === "/products/public-address") return { base: "https://shop.example/site/s/product/", slug: "arousa-tea", from_name: true, error: null };
    if (url === `/products/${P1}`) return { ...product(P1, "شاي العروسة", "Arousa tea"), avg_cost: "30.00",
      barcodes: [{ id: "bc1", barcode: "6221234567890", is_primary: false, created_at: "2026-12-20T10:00:00Z" }] };
    if (url === `/products/${P1}/specs` || url === `/products/${P1}/images`) return [];
    if (url === `/stock/balance/breakdown/${P1}`) return [{ warehouse_name: "المخزن الرئيسي", warehouse_type: "warehouse", qty: "12" }];
    if (url === `/products/${P1}/movements`) return { items: [
      { id: "m1", product_id: P1, warehouse_id: "w1", warehouse_name: "المخزن الرئيسي", movement_type: "purchase", qty: "12",
        unit_cost: "30.00", ref_type: null, note: null, created_by_name: "Ammar", created_at: "2026-12-20T10:00:00Z" },
      { id: "m2", product_id: P1, warehouse_id: "w1", warehouse_name: "المخزن الرئيسي", movement_type: "sale", qty: "2",
        unit_cost: "30.00", ref_type: null, note: null, created_by_name: "Ammar", created_at: "2026-12-21T10:00:00Z" },
    ], total: 2, page: 1, pages: 2 };
    if (url === `/purchases/price-history/${P1}`) return [
      { id: "ph1", created_at: "2026-12-20T10:00:00Z", supplier_name: null, po_number: "PO-1", old_cost: "28.00", new_cost: "30.00" }];
    throw new Error("unexpected " + url);
  });
}

async function mount(locale: "ar" | "en") {
  useI18nStore.getState().setLocale(locale);
  serve();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><MemoryRouter><ProductsPage /></MemoryRouter></QueryClientProvider>);
  await screen.findByText(locale === "en" ? "Arousa tea" : "شاي العروسة");
  await waitFor(() => expect(document.querySelectorAll('[aria-busy="true"]').length).toBe(0));
}

// The shop's names with no English, which controls' English names may hold ("Select بن محوج").
const DATA = ["بن محوج", "الدوحة", "بلد المنشأ"];

async function settled() {
  await waitFor(() => expect(document.querySelectorAll('[aria-busy="true"]').length).toBe(0));
}

afterEach(() => {
  cleanup();
  useI18nStore.getState().setLocale("ar");
  vi.clearAllMocks();
});

describe("Products in English", () => {
  it("writes the list in English and names products and categories by their English names", async () => {
    await mount("en");
    expect(screen.getByRole("heading", { name: "Products" })).toBeTruthy();
    expect(screen.getByText("2 active products")).toBeTruthy();
    expect(screen.getByRole("columnheader", { name: "Retail" })).toBeTruthy();
    const arousa = screen.getByText("Arousa tea").closest("tr") as HTMLElement;
    expect(within(arousa).getByText("Tea")).toBeTruthy();
    // A product with no English name: as written, marked as Arabic.
    expect(screen.getByText("بن محوج").closest('[lang="ar"]')).toBeTruthy();
    const filter = screen.getByLabelText("Category") as HTMLSelectElement;
    expect([...filter.options].map((o) => o.textContent)).toEqual(["All categories", "Drinks", "بقالة"]);
    expect(filter.options[2].getAttribute("lang")).toBe("ar");
    expect(arabicShown(document.body, DATA)).toEqual([]);
  });

  it("writes the add dialog in English, with the form's fields and sections by their English names", async () => {
    await mount("en");
    fireEvent.click(screen.getAllByRole("button", { name: /New product/ })[0]);
    const dialog = await screen.findByRole("dialog", { name: "New product" });
    fireEvent.click(await within(dialog).findByRole("button", { name: "Other details" }));
    await within(dialog).findByText("Basic details");
    await settled();
    expect(within(dialog).getByText("More details")).toBeTruthy();
    expect(within(dialog).getByLabelText(/^Retail price/)).toBeTruthy();
    expect(within(dialog).getByLabelText("IMEI")).toBeTruthy();
    // The owner's field with no English name, and its option with none.
    expect(within(dialog).getByText("لون الغلاف").closest('[lang="ar"]')).toBeTruthy();
    const tax = within(dialog).getByLabelText("Tax") as HTMLSelectElement;
    expect([...tax.options].map((o) => o.textContent)).toEqual(["Taxable (14%)", "Zero-rated", "Exempt from VAT"]);
    expect((within(dialog).getByLabelText("Unit") as HTMLInputElement).value).toBe("Piece");
    expect(arabicShown(document.body, DATA)).toEqual([]);
  });

  it("writes «الماركات والمواصفات» in English", async () => {
    await mount("en");
    fireEvent.click(screen.getByRole("button", { name: /Brands and specs/ }));
    const dialog = await screen.findByRole("dialog", { name: "Brands and specs" });
    await within(dialog).findByText("Arousa");
    expect(within(dialog).getByText("الدوحة").closest('[lang="ar"]')).toBeTruthy();
    expect(arabicShown(document.body, DATA)).toEqual([]);
    fireEvent.click(within(dialog).getByRole("tab", { name: "Specs" }));
    expect((await within(dialog).findAllByText("Weight")).length).toBe(2); // listed, and named in the card line
    expect(within(dialog).getByText("بلد المنشأ").closest('[lang="ar"]')).toBeTruthy();
    expect(arabicShown(document.body, DATA)).toEqual([]);
  });

  it("writes a product's card in English, tab by tab", async () => {
    await mount("en");
    fireEvent.click(screen.getByText("Arousa tea"));
    const card = await screen.findByRole("dialog", { name: "Arousa tea" });
    await within(card).findByText("المخزن الرئيسي");
    expect(within(card).getByRole("tab", { name: "Stock by branch" })).toBeTruthy();
    expect(arabicShown(document.body, DATA)).toEqual([]);
    for (const [tab, shows] of [["Barcodes", "6221234567890"], ["Picture", "No picture"], ["Movement log", "Purchase received"],
                                ["Purchase prices", "PO-1"]] as const) {
      fireEvent.click(within(card).getByRole("tab", { name: tab }));
      await within(card).findByText(shows);
      await settled();
      if (tab === "Movement log") expect(within(card).getByText("Page 1 of 2")).toBeTruthy();
      expect(arabicShown(document.body, DATA)).toEqual([]);
    }
  });

  it("keeps the Arabic screen as it was", async () => {
    await mount("ar");
    expect(screen.getByRole("heading", { name: "الأصناف" })).toBeTruthy();
    expect(screen.getByText("صنفين نشطين")).toBeTruthy();
    expect(screen.queryByText("Arousa tea")).toBeNull();
    fireEvent.click(screen.getAllByRole("button", { name: /صنف جديد/ })[0]);
    const dialog = await screen.findByRole("dialog", { name: "صنف جديد" });
    fireEvent.click(await within(dialog).findByRole("button", { name: "تفاصيل أكتر" }));
    await within(dialog).findByText("البيانات الأساسية");
    expect(within(dialog).getByLabelText(/^سعر التجزئة/)).toBeTruthy();
    expect((within(dialog).getByLabelText("الوحدة") as HTMLInputElement).value).toBe("قطعة");
  });
});
