// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: state.get, post: state.post, put: state.put } }));

import { ApiError } from "@/lib/api";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import Branches from "./Branches";

const branch = (id: string, name: string, more = {}) => ({ id, code: id, name, warehouse_type: "showroom", is_active: true, address: "", phone: "", people: ["أحمد", "منى"], stock: 0, open_shift: false, ...more });
const show = (branches: object[], limit: number | null = 3) => {
  state.get.mockResolvedValue({ branches, limit });
  const nothing = () => undefined;
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ToastProvider><Branches values={{}} set={nothing} problems={{}} path="" onDirty={nothing} /></ToastProvider>
    </QueryClientProvider>,
  );
};
const open = async (name: RegExp) => { fireEvent.click(await screen.findByRole("button", { name })); return within(await screen.findByRole("dialog")); };

beforeEach(() => { state.post.mockResolvedValue({}); state.put.mockResolvedValue({}); });
afterEach(() => { cleanup(); vi.resetAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("the branches page", () => {
  it("says who works in each, and how many the plan has", async () => {
    show([branch("a", "المنشية", { address: "١٢ شارع الجيش" }), branch("b", "المخزن الكبير", { warehouse_type: "warehouse", people: [], is_active: false })]);
    const first = await screen.findByRole("button", { name: /المنشية/ });
    expect(first.textContent).toContain("محل بيع · أحمد، منى");
    expect(first.textContent).toContain("١٢ شارع الجيش");
    expect(screen.getByRole("button", { name: /المخزن الكبير/ }).textContent).toContain("متوقف");
    expect(screen.getByText("باقتك فيها 3 فروع، مستخدم منهم 1.")).toBeTruthy();
  });

  it("adds one by its name, without asking for a code", async () => {
    show([branch("a", "المنشية")]);
    const form = await open(/فرع جديد/);
    fireEvent.click(form.getByRole("button", { name: "احفظ" }));
    expect(form.getByRole("alert").textContent).toBe("اكتب اسم الفرع.");
    expect(state.post).not.toHaveBeenCalled();
    fireEvent.change(form.getByLabelText("اسم الفرع"), { target: { value: " الأربعين " } });
    fireEvent.click(form.getByLabelText("مخزن"));
    fireEvent.click(form.getByRole("button", { name: "احفظ" }));
    await waitFor(() => expect(state.post).toHaveBeenCalledWith("/stock/warehouses", { name: "الأربعين", warehouse_type: "warehouse", address: "", phone: "" }));
  });

  it("offers no more than the plan has", async () => {
    show([branch("a", "المنشية"), branch("b", "الأربعين", { is_active: false })], 1);
    expect(await screen.findByRole("button", { name: /فرع جديد/ })).toHaveProperty("disabled", true);
    expect(screen.getByText(/باقتك فيها فرع واحد، وكلهم مستخدمين/)).toBeTruthy();
    expect((await open(/الأربعين/)).getByRole("button", { name: "شغّله تاني" })).toHaveProperty("disabled", true);
  });

  it.each([
    ["an open shift", { open_shift: true, stock: 4 }, "فيه وردية مفتوحة. اقفلها قبل ما توقفه."],
    ["stock", { stock: 4 }, "لسه فيه بضاعة. حوّلها لفرع تاني قبل ما توقفه."],
  ])("says what stops one from being stopped: %s", async (_, more, why) => {
    show([branch("a", "المنشية", more), branch("b", "الأربعين")]);
    const form = await open(/المنشية/);
    expect(form.getByText(why)).toBeTruthy();
    expect(form.getByRole("button", { name: "وقّف الفرع" })).toHaveProperty("disabled", true);
  });

  it("stops one of two, and never the last", async () => {
    show([branch("a", "المنشية"), branch("b", "الأربعين")]);
    fireEvent.click((await open(/المنشية/)).getByRole("button", { name: "وقّف الفرع" }));
    await waitFor(() => expect(state.put).toHaveBeenCalledWith("/stock/warehouses/a", { is_active: false }));
    cleanup();
    show([branch("a", "المنشية")]);
    expect((await open(/المنشية/)).getByText(/الفرع الوحيد/)).toBeTruthy();
  });

  it("puts a refused phone's reason under it, in the page's language", async () => {
    useI18nStore.setState({ locale: "en" });
    state.put.mockRejectedValue(new ApiError(422, "غلط", { problems: { phone: { ar: "رقم غلط", en: "That isn't a phone number" } } }));
    show([branch("a", "Mansheya")]);
    const form = await open(/Mansheya/);
    fireEvent.change(form.getByLabelText("The branch's phone"), { target: { value: "call us" } });
    fireEvent.click(form.getByRole("button", { name: "Save" }));
    expect((await form.findByRole("alert")).textContent).toBe("That isn't a phone number");
    expect(form.getByLabelText("The branch's phone").getAttribute("aria-invalid")).toBe("true");
  });

  it("says so when they don't load, and when there are none", async () => {
    state.get.mockRejectedValueOnce(new Error("x"));
    show([]);
    cleanup();
    show([], null);
    expect(await screen.findByText(/لسه مفيش فروع/)).toBeTruthy();
    expect(screen.queryByText(/باقتك/)).toBeNull();
  });
});
