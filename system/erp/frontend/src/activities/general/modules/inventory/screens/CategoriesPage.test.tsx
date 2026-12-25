// @vitest-environment jsdom
// Categories and subcategories take an English name (E1-06): the form shows Arabic and English side
// by side, an edit opens with both, "" clears the English, and the list shows it under the name.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const state = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn(), del: vi.fn(), toast: vi.fn() }));

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { get: state.get, put: state.put, post: state.post, del: state.del },
}));
vi.mock("@/stores/auth", () => ({
  useAuth: (sel: any) => sel({ can: (p: string) => p === "inventory", tenant: null, user: { id: "u1" } }),
}));
vi.mock("@/components/ui", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/components/ui")>()),
  useToast: () => ({ toast: state.toast }),
}));

import CategoriesPage from "./CategoriesPage";

const LAPTOPS = { id: "c1", name: "لابتوبات", name_en: "Laptops", code: "01" };
const SCREENS = { id: "c2", name: "شاشات", name_en: null, code: null };
const GAMING = { id: "s1", name: "جيمنج", name_en: "Gaming", code: null, category_id: "c1" };

function mount() {
  state.get.mockImplementation((url: string) => {
    if (url === "/categories") return Promise.resolve([LAPTOPS, SCREENS]);
    if (url === "/subcategories") return Promise.resolve([GAMING]);
    return Promise.reject(new Error("unexpected " + url));
  });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<MemoryRouter><QueryClientProvider client={qc}><CategoriesPage /></QueryClientProvider></MemoryRouter>);
}

afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("categories in two languages", () => {
  it("lists the English names under the Arabic ones", async () => {
    mount();
    const laptops = (await screen.findByRole("heading", { name: "لابتوبات" })).closest("section")!;
    expect(within(laptops).getByText("Laptops").getAttribute("lang")).toBe("en");
    expect(within(laptops).getByText("Gaming")).toBeTruthy();
  });

  it("adds a category with its English name", async () => {
    state.post.mockResolvedValue({ id: "c3" });
    mount();
    fireEvent.click((await screen.findAllByRole("button", { name: /تصنيف جديد/ }))[0]);
    fireEvent.change(screen.getByLabelText("الاسم بالعربي"), { target: { value: "إكسسوارات" } });
    fireEvent.change(screen.getByLabelText("الاسم بالإنجليزي"), { target: { value: " Accessories " } });
    fireEvent.click(screen.getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(state.post).toHaveBeenCalledWith("/categories", { name: "إكسسوارات", name_en: "Accessories", code: null }));
  });

  it("edits a category with both names, and an emptied English name clears it", async () => {
    state.put.mockResolvedValue({});
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "تعديل لابتوبات" }));
    const en = screen.getByLabelText("الاسم بالإنجليزي") as HTMLInputElement;
    expect(en.value).toBe("Laptops");
    fireEvent.change(en, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/categories/c1", { name: "لابتوبات", name_en: "", code: "01" }));
  });

  it("gives a subcategory an English name", async () => {
    state.put.mockResolvedValue({});
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "تعديل جيمنج" }));
    fireEvent.change(screen.getByLabelText("الاسم بالإنجليزي"), { target: { value: "Gaming laptops" } });
    fireEvent.click(screen.getByRole("button", { name: "حفظ" }));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/subcategories/s1",
      { name: "جيمنج", name_en: "Gaming laptops", code: null, category_id: "c1" }));
  });
});
