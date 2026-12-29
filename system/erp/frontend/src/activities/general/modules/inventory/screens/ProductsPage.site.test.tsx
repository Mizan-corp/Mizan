// @vitest-environment jsdom
// «يظهر في الموقع» on the products page (ADR-017 D3.4): the form's switch, the list's mark and
// ticks, and the shop-wide «اعرض الأسعار» / «اعرض الصور». They show only where the server says the
// switches apply (the Simple Studio is on and the user holds site.design and inventory); the
// switch is written after the product saves, and a refused switch reads as "saved, but not put on
// the site", never as a refused product.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const state = vi.hoisted(() => ({
  perms: new Set<string>(["inventory", "site.design"]),
  get: vi.fn(),
  put: vi.fn(),
  post: vi.fn(),
  toast: vi.fn(),
}));

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { get: state.get, put: state.put, post: state.post, postForm: vi.fn() },
}));
vi.mock("@/stores/auth", () => ({
  useAuth: (sel: any) => sel({ can: (p: string) => state.perms.has(p), tenant: null, user: { id: "u1" } }),
}));
vi.mock("@/components/ui", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/components/ui")>()),
  useToast: () => ({ toast: state.toast }),
}));
vi.mock("@/components/kit/switch", () => ({
  Switch: ({ checked, onCheckedChange, id, disabled, "aria-label": label }: any) => (
    <input id={id} aria-label={label} type="checkbox" checked={!!checked} disabled={disabled} onChange={(e) => onCheckedChange(e.target.checked)} />
  ),
}));
vi.mock("@activities/general/modules/inventory/components/ProductDetail", () => ({
  ProductDetailModal: ({ productId, site }: any) => (productId ? <div role="dialog">{site}</div> : null),
}));
vi.mock("@activities/general/modules/inventory/components/ProductAddress", () => ({
  PUBLIC_ADDRESS_KEY: "public-address",
  ProductAddressField: () => null,
}));

import { ApiError } from "@/lib/api";
import ProductsPage from "./ProductsPage";
import { SITE_CONSENT_VERSION, SITE_WORDING, SITE_WORDING_ID } from "../components/ProductSite";

const P1 = "00000000-0000-4000-8000-000000000001";
const P2 = "00000000-0000-4000-8000-000000000002";
const row = (id: string, name: string) => ({
  id, name, code: "C1", barcode: null, unit: "قطعة", retail_price: "100.00", wholesale_price: "90.00", cost_price: null,
  company: null, category_id: null, subcategory_id: null, is_active: true, current_qty: null, image_url: null,
});
const SITE = {
  consent_version: SITE_CONSENT_VERSION, wording: SITE_WORDING_ID, recorded_schema: SITE_CONSENT_VERSION,
  show_prices: true, show_images: false, currency: "EGP", on_site: [P1],
  counts: { active: 2, on_site: 1, no_photo: 2 }, limit: 200, needs_align: [], public_ready: true,
};

function serve(site: unknown) {
  state.get.mockImplementation((url: string) => {
    if (url === "/products") return Promise.resolve({ items: [row(P1, "شاي"), row(P2, "قهوة")], total: 2, pages: 1 });
    if (url === "/site/module-settings/inventory/simple") return site instanceof Error ? Promise.reject(site) : Promise.resolve(site);
    if (url === "/categories" || url === "/subcategories") return Promise.resolve([]);
    return Promise.reject(new Error("unexpected " + url));
  });
}

function mount() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter><ProductsPage /></MemoryRouter>
    </QueryClientProvider>,
  );
}

async function openNewForm() {
  fireEvent.click((await screen.findAllByRole("button", { name: /صنف جديد/ }))[0]);
  fireEvent.click(await screen.findByRole("button", { name: "تفاصيل أكتر" }));
  const name = await waitFor(() => {
    const input = document.getElementById("f-product-name");
    if (!input) throw new Error("the form is not open yet");
    return input;
  });
  fireEvent.change(name, { target: { value: "عصير" } });
  fireEvent.change(document.getElementById("f-product-retail_price")!, { target: { value: "25" } });
}

// A busy machine draws the first screen in more than the usual second.
configure({ asyncUtilTimeout: 10_000 });
vi.setConfig({ testTimeout: 30_000 });

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  state.perms = new Set(["inventory", "site.design"]);
});

describe("the products page where the site switches do not apply", () => {
  it("shows no switch and no panel when the Simple Studio is off (404)", async () => {
    serve(new ApiError(404, "off"));
    mount();
    await screen.findByText("شاي");
    expect(screen.queryByText(/إعدادات الموقع/)).toBeNull();
    expect(screen.queryByText("يظهر في الموقع")).toBeNull();
    await openNewForm();
    expect(screen.queryByText("يظهر في الموقع")).toBeNull();
  });

  it("does not even ask without site.design", async () => {
    state.perms = new Set(["inventory"]);
    serve(SITE);
    mount();
    await screen.findByText("شاي");
    expect(state.get).not.toHaveBeenCalledWith("/site/module-settings/inventory/simple");
    expect(screen.queryByText(/إعدادات الموقع/)).toBeNull();
  });
});

describe("the products page with the site switches", () => {
  it("puts each product's own switch on its row, and the shop-wide switches in «إعدادات الموقع»", async () => {
    serve(SITE);
    state.put.mockResolvedValue({ on_site_count: 2, changed: [P2], unchanged: [], dropped_inactive: [], categories_added: [] });
    mount();
    expect(await screen.findByText(/من 2 منتج ظاهرين في الموقع/)).toBeTruthy();
    expect((screen.getByLabelText("شاي: يظهر في الموقع") as HTMLInputElement).checked).toBe(true);
    expect((screen.getByLabelText("قهوة: يظهر في الموقع") as HTMLInputElement).checked).toBe(false);
    // The shop-wide switches are not on the page itself: they sit in their own labelled dialog.
    expect(document.getElementById("site-show-prices")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /إعدادات الموقع/ }));
    expect((document.getElementById("site-show-prices") as HTMLInputElement).checked).toBe(true);
    expect((document.getElementById("site-show-images") as HTMLInputElement).checked).toBe(false);
    fireEvent.click(screen.getByLabelText("قهوة: يظهر في الموقع"));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/site/module-settings/inventory/simple/products", {
      consent_version: SITE_CONSENT_VERSION, wording: SITE_WORDING_ID, changes: [{ product_id: P2, on_site: true }],
    }));
  });

  it("asks before hiding every price, and writes nothing on cancel", async () => {
    serve(SITE);
    state.put.mockResolvedValue({ ...SITE, show_prices: false });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: /إعدادات الموقع/ }));
    fireEvent.click(document.getElementById("site-show-prices")!);
    expect(await screen.findByText("تخفي الأسعار من الموقع؟")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "إلغاء" }));
    expect(state.put).not.toHaveBeenCalled();
    fireEvent.click(document.getElementById("site-show-prices")!);
    fireEvent.click(await screen.findByRole("button", { name: "اخفي الأسعار" }));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/site/module-settings/inventory/simple/display", {
      consent_version: SITE_CONSENT_VERSION, wording: SITE_WORDING_ID, show_prices: false, show_images: false,
    }));
  });

  it("starts a new product off, and writes the switch after the product saves", async () => {
    serve(SITE);
    state.post.mockResolvedValue({ id: P2 });
    state.put.mockResolvedValue({ on_site_count: 2, changed: [P2], unchanged: [], dropped_inactive: [], categories_added: [] });
    mount();
    await screen.findByRole("button", { name: /إعدادات الموقع/ });
    await openNewForm();
    const sw = document.getElementById("f-product-on_site") as HTMLInputElement;
    expect(sw.checked).toBe(false);
    fireEvent.click(sw);
    fireEvent.click(screen.getByRole("button", { name: "حفظ الصنف" }));
    await waitFor(() => expect(state.put).toHaveBeenCalled());
    expect(state.post).toHaveBeenCalledWith("/products", expect.any(Object));
    expect(state.put).toHaveBeenCalledWith("/site/module-settings/inventory/simple/products", {
      consent_version: SITE_CONSENT_VERSION, wording: SITE_WORDING_ID, changes: [{ product_id: P2, on_site: true }],
    });
    await waitFor(() => expect(state.toast).toHaveBeenCalledWith("success", "أُضيف الصنف"));
  });

  it("does not write the switch when it was left off", async () => {
    serve(SITE);
    state.post.mockResolvedValue({ id: P2 });
    mount();
    await screen.findByRole("button", { name: /إعدادات الموقع/ });
    await openNewForm();
    fireEvent.click(screen.getByRole("button", { name: "حفظ الصنف" }));
    await waitFor(() => expect(state.toast).toHaveBeenCalledWith("success", "أُضيف الصنف"));
    expect(state.put).not.toHaveBeenCalled();
  });

  it("says plainly when the product saved but the switch did not", async () => {
    serve(SITE);
    state.post.mockResolvedValue({ id: P2 });
    state.put.mockRejectedValue(new ApiError(422, "الموقع بيعرض لحد 200 منتج دلوقتي"));
    mount();
    await screen.findByRole("button", { name: /إعدادات الموقع/ });
    await openNewForm();
    fireEvent.click(document.getElementById("f-product-on_site")!);
    fireEvent.click(screen.getByRole("button", { name: "حفظ الصنف" }));
    await waitFor(() => expect(state.toast).toHaveBeenCalledWith(
      "error", "حُفظ الصنف، لكن لم يُعرض في الموقع: الموقع بيعرض لحد 200 منتج دلوقتي"));
    expect(state.toast).not.toHaveBeenCalledWith("success", expect.anything());
  });

  it("puts many products on the site from the list's ticks", async () => {
    serve(SITE);
    state.put.mockResolvedValue({ on_site_count: 2, changed: [P2], unchanged: [P1], dropped_inactive: [], categories_added: [] });
    mount();
    await screen.findByRole("button", { name: /إعدادات الموقع/ });
    fireEvent.click(screen.getByLabelText("تحديد كل أصناف الصفحة"));
    fireEvent.click(screen.getByRole("button", { name: "اعرضها في الموقع" }));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/site/module-settings/inventory/simple/products", {
      consent_version: SITE_CONSENT_VERSION, wording: SITE_WORDING_ID,
      changes: [{ product_id: P1, on_site: true }, { product_id: P2, on_site: true }],
    }));
  });

  it("writes «اعرض الصور» for the whole shop", async () => {
    serve(SITE);
    state.put.mockResolvedValue({ ...SITE, show_images: true });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: /إعدادات الموقع/ }));
    fireEvent.click(document.getElementById("site-show-images")!);
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/site/module-settings/inventory/simple/display", {
      consent_version: SITE_CONSENT_VERSION, wording: SITE_WORDING_ID, show_prices: true, show_images: true,
    }));
  });

  it("says when the products are not public yet, and offers to fix it", async () => {
    serve({ ...SITE, recorded_schema: "mizan.inventory-website-cards.experimental.v3", public_ready: false });
    state.put.mockResolvedValue(SITE);
    mount();
    expect(await screen.findByText(/منتجاتك لسه مش ظاهرة كلها للزوار. افتح/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /إعدادات الموقع/ }));
    fireEvent.click(screen.getByRole("button", { name: "ظبّطها دلوقتي" }));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/site/module-settings/inventory/simple/display",
      expect.objectContaining({ show_prices: true, show_images: false })));
  });
});

describe("the products list on a phone", () => {
  const LONG = "رامة لابتوب هيكسيمو 8 جيجا DDR3 1600 للابتوب";
  const onAPhone = () => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358);
    state.get.mockImplementation((url: string) => {
      if (url === "/products") return Promise.resolve({ total: 2, pages: 1, items: [
        { ...row(P1, LONG), image_url: "/uploads/t/x/product_image/p.png" }, { ...row(P2, "قهوة"), current_qty: "-2.000" }] });
      if (url === "/site/module-settings/inventory/simple") return Promise.resolve(SITE);
      return Promise.resolve([]);
    });
    mount();
    return screen.findByRole("list", { name: "الأصناف" });
  };
  afterEach(() => vi.restoreAllMocks());

  it("gives each row its whole name (owner trial 23 Dec), a small picture, the price and the quantity", async () => {
    const [first, second] = within(await onAPhone()).getAllByRole("listitem");
    // Up to three lines, never cut to a few letters.
    expect(within(first).getByText(LONG).parentElement!.className).toContain("line-clamp-3");
    expect(first.querySelector("img")?.getAttribute("src")).toMatch(/\/uploads\/t\/x\/product_image\/p\.png$/);
    expect(first.textContent).toContain("100.00");
    expect(first.textContent).toContain("لسه ما اتجردش");
    // A product without a picture gets the quiet frame, not a broken image.
    expect(second.querySelector("img")).toBeNull();
    // Sold past zero is a shortage, said in words.
    expect(second.textContent).toContain("ناقص 2");
    // Only a product on the site says so.
    expect(first.textContent).toContain("على الموقع");
    expect(second.textContent).not.toContain("الموقع");
    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
  });

  it("keeps the site switch in the opened product", async () => {
    state.put.mockResolvedValue({ changed: [P2], dropped_inactive: [] });
    const list = await onAPhone();
    fireEvent.click(within(list).getByRole("button", { name: /قهوة/ }));
    const own = within(await screen.findByRole("dialog")).getByLabelText("يظهر في الموقع") as HTMLInputElement;
    expect(own.checked).toBe(false);
    // One line about the switch; the text the consent is recorded under is behind «تفاصيل».
    expect(screen.getByText(SITE_WORDING.ar).closest("details")!.open).toBe(false);
    fireEvent.click(own);
    await waitFor(() => expect(state.put).toHaveBeenCalledWith(expect.stringContaining("site"), expect.objectContaining({ changes: [{ product_id: P2, on_site: true }] })));
  });

  it("chooses products after «اختيار», and opens them again when that is over", async () => {
    const list = await onAPhone();
    const coffee = () => within(list).getByRole("button", { name: /قهوة/ });
    fireEvent.click(screen.getByRole("button", { name: "المزيد" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "اختيار" }));
    expect(coffee().getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(coffee());
    expect(coffee().getAttribute("aria-pressed")).toBe("true");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByText("تم تحديد صنف واحد")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "اختيار الكل" }));
    expect(screen.getByText("تم تحديد صنفين")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "إلغاء التحديد" }));
    expect(coffee().getAttribute("aria-pressed")).toBeNull();
    fireEvent.click(coffee());
    expect(await screen.findByRole("dialog")).toBeTruthy();
  });
});
