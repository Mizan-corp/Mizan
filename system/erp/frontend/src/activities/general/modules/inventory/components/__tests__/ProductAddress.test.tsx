// @vitest-environment jsdom
// The product form's «عنوان الصفحة» field. Without it a product's public page was addressed by its
// Arabic name only (/product/ماوس-لوجيتك-b100-سلك), and the address moved whenever the name changed.
// The field shows the full public address, the server's own normalization and refusals inline, and
// offers to keep a renamed product's current address instead of letting it change silently.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const h = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", () => ({ api: { get: h.get } }));
vi.mock("@/components/ui", () => ({
  Button: ({ children, variant: _v, size: _s, ...rest }: any) => <button {...rest}>{children}</button>,
  Input: (p: any) => <input {...p} />,
}));

import { ProductAddressField } from "../ProductAddress";
import { publicAddressKey } from "../../lib";

const BASE = "https://shop.example/site/shop/product/";

function mount(props: Partial<Parameters<typeof ProductAddressField>[0]> = {}) {
  const onChange = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ProductAddressField id="f-product-slug" value="" onChange={onChange} name="ماوس لوجيتك B100" {...props} />
    </QueryClientProvider>,
  );
  return onChange;
}
afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("the product page address field", () => {
  it("shows the full public address the typed address will have", async () => {
    h.get.mockResolvedValue({ base: BASE, slug: "logitech-b100", from_name: false, error: null });
    mount({ value: "Logitech B100" });
    await screen.findByText(BASE + "logitech-b100");
    expect(h.get).toHaveBeenCalledWith("/products/public-address", expect.objectContaining({ slug: "Logitech B100" }));
    // The server normalized it: the form says how it will be saved.
    expect(screen.getByText(/يُحفظ بهذا الشكل/)).toBeTruthy();
  });

  it("shows the name's address, and that it follows the name, when none is typed", async () => {
    h.get.mockResolvedValue({ base: BASE, slug: "ماوس-لوجيتك-b100", from_name: true, error: null });
    mount();
    await screen.findByText(BASE + "ماوس-لوجيتك-b100");
    expect(screen.getByText(/يتغيّر إذا تغيّر الاسم/)).toBeTruthy();
    expect(h.get).toHaveBeenCalledWith("/products/public-address", expect.objectContaining({ name: "ماوس لوجيتك B100", slug: undefined }));
  });

  it("shows the server's refusal inline, on the field", async () => {
    h.get.mockResolvedValue({ base: BASE, slug: "mouse", from_name: false, error: "عنوان الصفحة «mouse» مستخدم للصنف «ماوس»" });
    mount({ value: "mouse", productId: "p1" });
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("مستخدم للصنف «ماوس»");
    expect(screen.getByRole("textbox").getAttribute("aria-invalid")).toBe("true");
    expect(h.get).toHaveBeenCalledWith("/products/public-address", expect.objectContaining({ product_id: "p1" }));
  });

  it("offers to keep a renamed product's current address instead of moving its page", async () => {
    h.get.mockResolvedValue({ base: BASE, slug: "ماوس-جديد", from_name: true, error: null });
    const onChange = mount({ productId: "p1", savedName: "ماوس لوجيتك B100", savedSlug: null, name: "ماوس جديد" });
    const keep = await screen.findByRole("button", { name: "الاحتفاظ بالعنوان الحالي" });
    fireEvent.click(keep);
    expect(onChange).toHaveBeenCalledWith("ماوس-لوجيتك-b100");
  });

  it("does not offer it once the product has an address of its own", async () => {
    h.get.mockResolvedValue({ base: BASE, slug: "logitech-b100", from_name: false, error: null });
    mount({ productId: "p1", savedName: "ماوس", savedSlug: "logitech-b100", value: "logitech-b100", name: "ماوس جديد" });
    await screen.findByText(BASE + "logitech-b100");
    expect(screen.queryByRole("button", { name: "الاحتفاظ بالعنوان الحالي" })).toBeNull();
  });

  it("names the page's segment when the deployment has no public site", async () => {
    h.get.mockResolvedValue({ base: null, slug: "logitech-b100", from_name: false, error: null });
    mount({ value: "logitech-b100" });
    await waitFor(() => expect(screen.getByText("/product/logitech-b100")).toBeTruthy());
  });
});

describe("publicAddressKey", () => {
  it("normalizes like the server: lowercase, Arabic kept, one dash between words", () => {
    expect(publicAddressKey("  Dell Latitude 5490 ")).toBe("dell-latitude-5490");
    expect(publicAddressKey("ماوس لوجيتك B100 (سلك)")).toBe("ماوس-لوجيتك-b100-سلك");
    expect(publicAddressKey("a -- b__c")).toBe("a-b-c");
    expect(publicAddressKey("---")).toBe("");
    expect(publicAddressKey(null)).toBe("");
    expect(publicAddressKey("x".repeat(130)).length).toBe(120);
  });
});
