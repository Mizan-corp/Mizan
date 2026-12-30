// @vitest-environment jsdom
// Medicines a count put in stock with no expiry date: found by a scan, and written from the box, all of them or one batch at a time.
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api }));

import { useI18nStore } from "@/i18n";
import { ToastProvider } from "@/components/ui";
import { renderWithQuery } from "@app/testing/renderWithQuery";
import { UndatedList } from "./UndatedList";

const lot = (id: string, product_name: string, qty: string, more: object = {}) => ({
  id, product_id: `p-${id}`, product_name, product_name_en: null, barcode: null, unit: "علبة", warehouse_id: "w", warehouse_name: "الفرع", batch_number: null,
  qty, status: "active", is_controlled: false, ...more,
});
let stock = [lot("a", "أوجمنتين", "10.000"), lot("b", "ترامادول", "6.000", { is_controlled: true })];
const show = (mayWrite = true) => renderWithQuery(<MemoryRouter><ToastProvider><UndatedList mayWrite={mayWrite} /></ToastProvider></MemoryRouter>);
const type = (label: string | RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

beforeEach(() => {
  stock = [lot("a", "أوجمنتين", "10.000"), lot("b", "ترامادول", "6.000", { is_controlled: true })];
  api.get.mockImplementation(async (path: string, params: { search?: string } = {}) => {
    if (path !== "/pharmacy/batches/undated") return {};
    const items = stock.filter((l) => l.product_name.includes(params.search ?? ""));
    return { items, found: items.length, page: 1, pages: 1, total: stock.length, pieces: "16.000" };
  });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

it("a scanned box opens its own form, and what is on it is written for some of them, then for the rest", async () => {
  show();
  expect((await screen.findByText("ترامادول")).closest("li")!.textContent).toContain("مراقب: مش بيتصرف قبل ما تكتبهم");
  type("امسح العلبة أو ابحث بالاسم", "أوجمنتين");
  fireEvent.submit(screen.getByRole("search"));
  await screen.findByLabelText("رقم التشغيلة");
  fireEvent.click(screen.getByRole("button", { name: "احفظ" })); // nothing is written yet
  expect(screen.getByText("اكتب رقم التشغيلة")).toBeTruthy();
  expect(screen.getByText("اكتب تاريخ الصلاحية")).toBeTruthy();
  type("رقم التشغيلة", " A-1 ");
  type("تاريخ الصلاحية", "2030-05-31");
  type("الكمية من التشغيلة دي", "12");
  expect(screen.getByText("اكتب عدد من 1 لـ 10")).toBeTruthy();
  expect(api.post).not.toHaveBeenCalled();

  type("الكمية من التشغيلة دي", "٤"); // Arabic digits, as a phone may type them
  api.post.mockImplementation(async () => { stock = [{ ...stock[0]!, qty: "6.000" }, stock[1]!]; return { batch_number: "A-1", expiry_date: "2030-05-31", left: "6.000" }; });
  fireEvent.click(screen.getByRole("button", { name: "احفظ" }));
  await screen.findByText(/فاضل 6 علب من غير تاريخ/);
  expect(api.post).toHaveBeenCalledWith("/pharmacy/batches/a/date", { batch_number: "A-1", expiry_date: "2030-05-31", qty: "4", seen: "10.000" });

  // The form stays for the rest, empty; its quantity is what is left.
  await waitFor(() => expect((screen.getByLabelText("الكمية من التشغيلة دي") as HTMLInputElement).placeholder).toBe("6"));
  expect((screen.getByLabelText("رقم التشغيلة") as HTMLInputElement).value).toBe("");
  type("رقم التشغيلة", "A-2");
  type("تاريخ الصلاحية", "2031-01-31");
  api.post.mockImplementation(async () => { stock = [stock[1]!]; return { batch_number: "A-2", expiry_date: "2031-01-31", left: "0" }; });
  fireEvent.click(screen.getByRole("button", { name: "احفظ" }));
  await waitFor(() => expect(api.post).toHaveBeenLastCalledWith("/pharmacy/batches/a/date", { batch_number: "A-2", expiry_date: "2031-01-31", qty: "6", seen: "6.000" }));
  // Ready for the next box.
  await waitFor(() => expect(screen.queryByLabelText("رقم التشغيلة")).toBeNull());
  const box = screen.getByLabelText("امسح العلبة أو ابحث بالاسم") as HTMLInputElement;
  expect([box.value, document.activeElement === box]).toEqual(["", true]);
});

it("says at once that a typed date has passed, and saves it", async () => {
  show();
  const row = (await screen.findByText("ترامادول")).closest("li")!;
  fireEvent.click(within(row).getByRole("button", { name: /^اكتب التاريخ/ }));
  type("رقم التشغيلة", "T-9");
  type("تاريخ الصلاحية", "2020-01-31");
  expect(screen.getByRole("alert").textContent).toMatch(/^خلصت يوم .*2020\u2069، هتتسجّل منتهية ومش هتتباع$/);
  api.post.mockResolvedValue({ batch_number: "T-9", expiry_date: "2020-01-31", left: "0" });
  fireEvent.click(screen.getByRole("button", { name: "احفظ" }));
  await waitFor(() => expect(api.post).toHaveBeenCalledTimes(1));
});

it("shows the list and no button to who can't change stock, and says when nothing is left", async () => {
  useI18nStore.setState({ locale: "en" });
  show(false);
  expect((await screen.findByText("ترامادول")).closest("li")!.textContent).toContain("Controlled: not dispensed until you write them");
  expect(screen.queryByRole("button", { name: /Write the date/ })).toBeNull();
  cleanup();
  stock = [];
  show();
  expect(await screen.findByText("Everything in stock has an expiry date")).toBeTruthy();
});
