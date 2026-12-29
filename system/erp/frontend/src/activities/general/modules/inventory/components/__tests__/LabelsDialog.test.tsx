// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { arabicShown } from "@app/testing/arabicShown";

const calls = vi.hoisted(() => ({ post: vi.fn(), print: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { post: calls.post } }));
vi.mock("@app/lib/documents", () => ({ printDocument: calls.print }));

import { useI18nStore } from "@/i18n";
import { LabelsDialog } from "../LabelsDialog";

const ALL = ["38x25", "40x30", "50x25", "50x30", "60x40", "a4-65", "a4-24", "a4-21"];
const MOUSE = { id: "p1", name: "ماوس", name_en: "Mouse", barcode: "6221001234563", sizes: ALL };
const BARE = { id: "p2", name: "كابل", name_en: "Cable", barcode: null, sizes: [] };
const LONG = { id: "p3", name: "حامل", name_en: "Stand", barcode: "SUPPLIER-0042", sizes: ["50x25", "50x30", "60x40"] };

const show = (ids: string[], copies = 1) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <LabelsDialog items={ids.map((id) => ({ id, copies }))} onClose={() => undefined} />
  </QueryClientProvider>,
);
const printed = () => calls.print.mock.lastCall as [string, Record<string, string | number>];

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  calls.post.mockReset();
  calls.print.mockReset();
  useI18nStore.getState().setLocale("ar");
});

describe("the barcode labels dialog", () => {
  it("prints as many as asked, at the chosen size, and remembers the roll", async () => {
    calls.post.mockResolvedValue({ items: [MOUSE] });
    show(["p1"], 3);
    fireEvent.click(await screen.findByRole("button", { name: "اطبع الملصقات (3)" }));
    expect(printed()).toEqual(["/inventory/labels/print", { items: "p1:3", size: "38x25", lang: "ar", price: "true", shop: "true", start: 1 }]);
    fireEvent.change(screen.getByLabelText("مقاس الملصق (مم)"), { target: { value: "50x30" } });
    fireEvent.click(screen.getByLabelText("السعر"));
    fireEvent.change(screen.getByLabelText("عدد ملصقات ماوس"), { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "اطبع الملصقات (12)" }));
    expect(printed()[1]).toMatchObject({ items: "p1:12", size: "50x30", price: "false" });
    cleanup();
    show(["p1"]);
    await screen.findByText("ماوس");
    expect((screen.getByLabelText("مقاس الملصق (مم)") as HTMLSelectElement).value).toBe("50x30");
    expect((screen.getByLabelText("السعر") as HTMLInputElement).checked).toBe(false);
  });

  it("makes barcodes for products without one, only when asked, then prints them", async () => {
    calls.post.mockResolvedValueOnce({ items: [MOUSE, BARE] });
    show(["p1", "p2"]);
    await screen.findByText(/أصناف من غير باركود: 1/);
    expect(screen.getByRole("button", { name: "اطبع الملصقات (1)" })).toBeTruthy();
    calls.post.mockResolvedValueOnce({ given: 1, items: [MOUSE, { ...BARE, barcode: "4182736450", sizes: ALL }] });
    fireEvent.click(screen.getByRole("button", { name: "اعمل الباركود" }));
    await screen.findByText("4182736450");
    expect(calls.post).toHaveBeenLastCalledWith("/inventory/labels/barcodes", { product_ids: ["p1", "p2"] });
    fireEvent.click(screen.getByRole("button", { name: "اطبع الملصقات (2)" }));
    expect(printed()[1].items).toBe("p1:1,p2:1");
  });

  it("leaves out a barcode too long for the size and says so, and starts a used A4 sheet where asked, in English", async () => {
    useI18nStore.getState().setLocale("en");
    calls.post.mockResolvedValue({ items: [MOUSE, LONG] });
    show(["p1", "p3"]);
    await screen.findByText("The barcode is too long for this size. Choose a wider one.");
    expect((screen.getByLabelText("Labels for Stand") as HTMLInputElement).disabled).toBe(true);
    expect(screen.queryByLabelText("Start at label no.")).toBeNull();
    fireEvent.change(screen.getByLabelText("Label size (mm)"), { target: { value: "a4-24" } });
    fireEvent.change(screen.getByLabelText("Start at label no."), { target: { value: "99" } });
    expect(screen.getByRole("alert").textContent).toBe("Write a number from 1 to 24.");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Print labels (1)" }).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Start at label no."), { target: { value: "24" } });
    fireEvent.click(screen.getByRole("button", { name: "Print labels (1)" }));
    expect(printed()[1]).toMatchObject({ items: "p1:1", size: "a4-24", lang: "en", start: 24 });
    expect(arabicShown()).toEqual([]);
  });

  it("prints nothing for no labels or too many", async () => {
    calls.post.mockResolvedValue({ items: [MOUSE] });
    show(["p1"], 2001);
    await screen.findByText("الحد الأقصى 2000 ملصق في المرة");
    expect((screen.getByRole("button", { name: "اطبع الملصقات (2001)" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("عدد ملصقات ماوس"), { target: { value: "" } });
    await waitFor(() => expect((screen.getByRole("button", { name: "اطبع الملصقات (0)" }) as HTMLButtonElement).disabled).toBe(true));
  });

  it("prints a long list in parts of a hundred, and says which have no label", async () => {
    const ids = Array.from({ length: 130 }, (_, i) => `x${i}`);
    calls.post.mockImplementation(async (_path: string, body: { product_ids: string[] }) => ({
      items: body.product_ids.filter((id) => id !== "x5").map((id) => ({ ...MOUSE, id, name: id })) }));
    show(ids);
    await screen.findByText("أصناف موقوفة مالهاش ملصق: 1.");
    expect(screen.getByRole("button", { name: "اطبع الملصقات (99)" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("الأصناف 130: بتتطبع على دفعات"), { target: { value: "1" } });
    fireEvent.click(await screen.findByRole("button", { name: "اطبع الملصقات (30)" }));
    expect(calls.post).toHaveBeenLastCalledWith("/inventory/labels/products", { product_ids: ids.slice(100) });
    expect(String(printed()[1].items).split(",")).toHaveLength(30);
  });
});
