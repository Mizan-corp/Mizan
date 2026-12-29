// @vitest-environment jsdom
// The inventory page's «لسه ما اتجردش» tab: counting a branch, and saying there are none here of several.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useI18nStore } from "@/i18n";

const state = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), toast: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()), api: { get: state.get, post: state.post },
}));
vi.mock("@/components/ui", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/components/ui")>()), useToast: () => ({ toast: state.toast }),
}));

import { UncountedList } from "../components/UncountedList";
import type { CountedLine } from "../api";

const item = (id: string, name: string, name_en: string | null, sold = "0") =>
  ({ product_id: id, name, name_en, is_demo: false, code: id, barcode: null, unit: "عدد", sold });
const ITEMS = [item("p1", "كابل", "Cable", "9"), item("p2", "سماعة", null), item("p3", "شنطة", null)];
const line = (id: string, status: CountedLine["status"], more = {}): CountedLine =>
  ({ product_id: id, status, first: true, counted: "0", before: null, difference: null, ...more });

function mount(jump?: number) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><UncountedList wid="w1" branch="المعادي" jump={jump} /></QueryClientProvider>);
}
beforeEach(() => {
  state.get.mockResolvedValue({ items: ITEMS, total: 3, page: 1, pages: 1 });
  useI18nStore.setState({ locale: "ar" });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("counting what the branch hasn't", () => {
  it("saves only what was written, together, and 0 is a count", async () => {
    state.post.mockResolvedValue({ items: [line("p1", "saved"), line("p3", "saved")] });
    mount();
    fireEvent.change(await screen.findByLabelText("الموجود من كابل"), { target: { value: "١٢" } });
    fireEvent.change(screen.getByLabelText("الموجود من شنطة"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "احفظ الجرد (2)" }));
    await waitFor(() => expect(state.post).toHaveBeenCalledWith("/inventory/stock/counts", {
      warehouse_id: "w1", first_only: true, items: [{ product_id: "p1", qty: "12" }, { product_id: "p3", qty: "0" }] }));
    await waitFor(() => expect(state.toast).toHaveBeenCalledWith("success", "اتجرد في «المعادي»: 2"));
    expect(screen.queryByRole("alert")).toBeNull();
    expect((screen.getByLabelText("الموجود من كابل") as HTMLInputElement).value).toBe("");
  });

  it("says what to write when nothing is, and saves nothing", async () => {
    mount();
    await screen.findByLabelText("الموجود من كابل");
    fireEvent.click(screen.getByRole("button", { name: "احفظ الجرد" }));
    expect(state.toast).toHaveBeenCalledWith("error", "اكتب العدد الموجود قدام صنف واحد على الأقل");
    expect(state.post).not.toHaveBeenCalled();
  });

  it("won't save a number it can't read", async () => {
    mount();
    fireEvent.change(await screen.findByLabelText("الموجود من كابل"), { target: { value: "كتير" } });
    expect((screen.getByRole("button", { name: /احفظ الجرد/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("asks about «1,500» of a weight, with both to tap, and never of pieces", async () => {
    state.get.mockResolvedValue({ items: [{ ...ITEMS[0], name: "جبنة", unit: "كجم" }, ITEMS[1]], total: 2, page: 1, pages: 1 });
    state.post.mockResolvedValue({ items: [line("p1", "saved"), line("p2", "saved")] });
    mount();
    const cheese = await screen.findByLabelText("الموجود من جبنة") as HTMLInputElement;
    fireEvent.change(cheese, { target: { value: "1,500" } });
    fireEvent.change(screen.getByLabelText("الموجود من سماعة"), { target: { value: "1,500" } });
    const save = () => screen.getByRole("button", { name: "احفظ الجرد (2)" }) as HTMLButtonElement;
    expect(save().disabled).toBe(true);
    expect(screen.getAllByRole("alert").map((a) => a.textContent)).toEqual(["تقصد كام؟"]);
    expect(screen.getByRole("button", { name: "1500 كجم" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "1.5 كجم" }));
    expect(cheese.value).toBe("1.5");
    fireEvent.click(save());
    await waitFor(() => expect(state.post).toHaveBeenCalledWith("/inventory/stock/counts", {
      warehouse_id: "w1", first_only: true, items: [{ product_id: "p1", qty: "1.5" }, { product_id: "p2", qty: "1500" }] }));
  });

  it.each([[1, 1], [undefined, 0]])("comes into view only when opened from the figure at the top (%s)", async (jump, times) => {
    const seen = vi.fn();
    Element.prototype.scrollIntoView = seen;
    mount(jump);
    await screen.findByLabelText("الموجود من كابل");
    expect(seen).toHaveBeenCalledTimes(times);
  });

  it("names what a manager must approve, and keeps what was written for it", async () => {
    state.post.mockResolvedValue({ items: [line("p1", "needs_approval", { counted: "3" }), line("p2", "already_counted")] });
    mount();
    fireEvent.change(await screen.findByLabelText("الموجود من كابل"), { target: { value: "3" } });
    fireEvent.change(screen.getByLabelText("الموجود من سماعة"), { target: { value: "1" } });
    fireEvent.click(screen.getByRole("button", { name: "احفظ الجرد (2)" }));
    expect((await screen.findByRole("alert")).textContent).toContain("كابل: كتبت 3");
    expect((screen.getByLabelText("الموجود من كابل") as HTMLInputElement).value).toBe("3");
    expect(state.toast.mock.calls).toEqual([["info", "حد غيرك جردهم قبلك، ورصيدهم فضل زي ما هو: 1"]]);
  });

  it.each([["ar", "مفيش منهم هنا (3)", "أيوه، مفيش"], ["en", "None of these here (3)", "Yes, none"]] as const)(
    "zeroes several at once, only after saying what it does (%s)", async (locale, button, yes) => {
      useI18nStore.setState({ locale });
      state.post.mockResolvedValue({ items: ITEMS.map((i) => line(i.product_id, "saved")) });
      mount();
      fireEvent.click((await screen.findAllByRole("checkbox"))[0]);
      fireEvent.click(screen.getByRole("button", { name: button }));
      expect(state.post).not.toHaveBeenCalled();
      fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: yes }));
      await waitFor(() => expect(state.post).toHaveBeenCalledWith("/inventory/stock/counts", {
        warehouse_id: "w1", first_only: true, items: ["p1", "p2", "p3"].map((product_id) => ({ product_id, qty: "0" })) }));
    });
});
