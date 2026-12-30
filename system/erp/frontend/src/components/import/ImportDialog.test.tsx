// @vitest-environment jsdom
// «استيراد من Excel» (ADR-019): upload → the server's preview (counts, row problems in plain words,
// the matched columns) → change a column or an option and the preview is asked again → choose how
// to import (all or nothing blocks a file with errors; the valid rows only is an explicit choice) →
// the result, with the file of rows that were not imported.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const state = vi.hoisted(() => ({ postForm: vi.fn(), download: vi.fn(), locale: "ar" as "ar" | "en" }));

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { get: vi.fn(), post: vi.fn(), put: vi.fn(), postForm: state.postForm },
  downloadExport: state.download,
}));
vi.mock("@/i18n", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/i18n")>()),
  useI18nStore: (sel: (s: { locale: string }) => unknown) => sel({ locale: state.locale }),
}));

import { ImportDialog } from "./ImportDialog";
import { columnLetter, runBlocker, type ImportPreview } from "./importApi";

const base = {
  entity: "products",
  file_name: "items.xlsx",
  headers: ["اسم الصنف", "السعر", "ملاحظة"],
  columns: [
    { key: "name", label: "الاسم", label_en: "Name", required: true, help: "", help_en: "" },
    { key: "retail_price", label: "سعر التجزئة", label_en: "Retail price", required: false, help: "", help_en: "" },
  ],
  mapping: { name: 0, retail_price: 1 },
  options: { match_by: "barcode", create_categories: false },
  option_defs: [
    { key: "match_by", label: "نتعرف على الصنف الموجود بـ", label_en: "Find existing products by", type: "choice", default: "barcode",
      choices: [{ value: "barcode", label: "الباركود", label_en: "Barcode" }, { value: "name", label: "الاسم", label_en: "Name" }], help: "", help_en: "" },
    { key: "create_categories", label: "أنشئ التصنيفات الناقصة", label_en: "Create missing categories", type: "bool", default: false,
      choices: null, help: "", help_en: "" },
  ],
  limits: { rows: 5000, bytes: 5242880 },
  problems: [],
};
const PREVIEW = {
  ...base,
  counts: { rows: 3, create: 1, update: 1, skip: 0, errors: 1, warnings: 0 },
  issues: [{ line: 7, kind: "error", message: "«سعر التجزئة» مش رقم: «abc»", message_en: "«Retail price» is not a number: «abc»" }],
  error_file: btoa("xlsx"),
} as unknown as ImportPreview;

function setup(onImported = vi.fn()) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <ImportDialog open onClose={() => undefined} path="/products/import" entity="products" noun={["الأصناف", "Products"]} onImported={onImported} />
    </QueryClientProvider>,
  );
  return onImported;
}

function settingsOf(call: number) {
  const form = state.postForm.mock.calls[call][1] as FormData;
  return { path: state.postForm.mock.calls[call][0] as string, settings: JSON.parse(String(form.get("settings"))), file: form.get("file") as File };
}

async function upload() {
  const file = new File(["data"], "items.xlsx");
  const input = document.getElementById("import-file-products") as HTMLInputElement;
  fireEvent.change(input, { target: { files: [file] } });
  await screen.findByText("مراجعة السطور");
  return file;
}

afterEach(() => {
  cleanup();
  state.postForm.mockReset();
  state.download.mockReset();
  state.locale = "ar";
  vi.useRealTimers();
});

describe("ImportDialog", () => {
  it("downloads the template", async () => {
    state.download.mockResolvedValue(undefined);
    setup();
    fireEvent.click(screen.getByRole("button", { name: /تنزيل القالب/ }));
    expect(state.download).toHaveBeenCalledWith("/products/import/template", undefined, "products-template.xlsx");
  });

  it("previews the uploaded file, counts and says what is wrong on which line", async () => {
    state.postForm.mockResolvedValue(PREVIEW);
    setup();
    const file = await upload();
    const first = settingsOf(0);
    expect(first.path).toBe("/products/import/preview");
    expect(first.file).toBe(file);
    expect(first.settings).toEqual({});
    expect(screen.getByText("السطر 7:")).toBeTruthy();
    expect(screen.getByText(/«سعر التجزئة» مش رقم: «abc»/)).toBeTruthy();
    const name = screen.getByRole("combobox", { name: "الاسم" }) as HTMLSelectElement;
    expect(name.value).toBe("0");
    expect([...name.options].map((o) => o.textContent)).toEqual(["— مش موجود في الملف —", "A · اسم الصنف", "B · السعر", "C · ملاحظة"]);
  });

  it("asks again when a column or an option changes", async () => {
    state.postForm.mockResolvedValue(PREVIEW);
    setup();
    await upload();
    fireEvent.change(screen.getByRole("combobox", { name: "سعر التجزئة" }), { target: { value: "" } });
    await waitFor(() => expect(state.postForm).toHaveBeenCalledTimes(2));
    expect(settingsOf(1).settings.mapping).toEqual({ name: 0, retail_price: null });
    fireEvent.click(screen.getByRole("checkbox", { name: /أنشئ التصنيفات الناقصة/ }));
    await waitFor(() => expect(state.postForm).toHaveBeenCalledTimes(3));
    expect(settingsOf(2).settings.options).toMatchObject({ create_categories: true });
  });

  it("all or nothing is blocked by errors; the valid rows only imports and reports", async () => {
    state.postForm.mockResolvedValueOnce(PREVIEW);
    const onImported = setup();
    await upload();
    const button = screen.getByRole("button", { name: /استورد 2 سطر/ }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(screen.getByText(/فيه سطور فيها أخطاء/)).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: /استورد السطور السليمة بس/ }));
    expect(button.disabled).toBe(false);
    state.postForm.mockResolvedValueOnce({
      ...base, committed: true, mode: "valid", counts: { rows: 3, created: 1, updated: 1, skipped: 0, errors: 1, warnings: 0 },
      issues: PREVIEW.issues, error_file: btoa("xlsx"),
    });
    fireEvent.click(button);
    await screen.findByText("خلص الاستيراد");
    const run = settingsOf(1);
    expect(run.path).toBe("/products/import/run");
    expect(run.settings).toMatchObject({ mode: "valid", mapping: { name: 0, retail_price: 1 } });
    expect(onImported).toHaveBeenCalled();
    expect(screen.getByRole("button", { name: /تنزيل السطور اللي ما اتستوردتش/ })).toBeTruthy();
  });

  it("a double click imports once, and a press after a cut connection asks for the same import", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const good = { ...PREVIEW, counts: { rows: 2, create: 2, update: 0, skip: 0, errors: 0, warnings: 0 }, issues: [], error_file: null };
    const done = { ...base, committed: true, mode: "all", counts: { rows: 2, created: 2, updated: 0, skipped: 0, errors: 0, warnings: 0 }, issues: [], error_file: null };
    const sent = () => state.postForm.mock.calls.filter(([path]) => path === "/products/import/run").map(([, form]) => (form as FormData).get("client_id"));
    let cut = (_: Error) => {};
    state.postForm.mockResolvedValueOnce(good).mockImplementationOnce(() => new Promise((_, reject) => { cut = reject; }));
    setup();
    await upload();
    const button = () => screen.getByRole<HTMLButtonElement>("button", { name: /استورد 2 سطر/ });
    // Both clicks in one go: React hasn't drawn the button disabled between them.
    act(() => { button().click(); button().click(); });
    await waitFor(() => expect(sent()).toHaveLength(1));
    await act(async () => cut(new Error("الاتصال اتقطع")));
    await screen.findByText("الاتصال اتقطع");

    // Pressed again: the same id, so the server answers what the first one did.
    state.postForm.mockRejectedValueOnce(new Error("الاتصال اتقطع تاني"));
    fireEvent.click(button());
    await screen.findByText("الاتصال اتقطع تاني");
    // Other choices are another import.
    fireEvent.click(screen.getByRole("radio", { name: /استورد السطور السليمة بس/ }));
    state.postForm.mockResolvedValueOnce(done);
    fireEvent.click(button());
    fireEvent.click(await screen.findByRole("button", { name: "استيراد ملف تاني" }));
    // So is the same file, wanted again once the window is done with the first.
    state.postForm.mockResolvedValueOnce(good).mockResolvedValueOnce(done);
    await upload();
    vi.setSystemTime(Date.now() + 5000);
    fireEvent.click(button());
    await screen.findByText("خلص الاستيراد");
    const [first, again, chosen, wanted] = sent();
    expect(sent()).toHaveLength(4);
    expect(first).toMatch(/^[0-9a-f-]{36}$/);
    expect(again).toBe(first);
    expect(new Set([first, chosen, wanted]).size).toBe(3);
  });

  it("a file problem stops the import with the server's reason", async () => {
    state.postForm.mockResolvedValue({ ...PREVIEW, problems: [{ message: "عمود «الاسم» مطلوب", message_en: "The «Name» column is required" }] });
    setup();
    await upload();
    expect(screen.getByRole("alert").textContent).toContain("عمود «الاسم» مطلوب");
    expect((screen.getByRole("button", { name: /استورد/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("asks once how a column's numbers are read, and shows nothing else until then", async () => {
    const asked = { key: "retail_price", label: "سعر التجزئة", label_en: "Retail price", count: 17, answer: null,
      examples: [{ line: 3, text: "1,500", dot: "1500", comma: "1.5" }, { line: 4, text: "٢٬٢٥٠", dot: "2250", comma: "2.25" }] };
    const unclear = { ...PREVIEW, numbers: [asked] };
    state.postForm.mockResolvedValueOnce(unclear);
    setup();
    fireEvent.change(document.getElementById("import-file-products")!, { target: { files: [new File(["data"], "items.csv")] } });
    const question = await screen.findByRole("group", { name: "أرقام «سعر التجزئة» بتتقري إزاي؟" });
    const [thousands, decimals] = within(question).getAllByRole<HTMLInputElement>("radio");
    expect([thousands.checked, decimals.checked]).toEqual([false, false]);
    expect(thousands.closest("label")!.textContent).toContain("السطر 3: 1,500 يعني 1500");
    expect(decimals.closest("label")!.textContent).toContain("السطر 4: ٢٬٢٥٠ يعني 2.25");
    expect(screen.queryByText("مراجعة السطور")).toBeNull();
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "استورد" }).disabled).toBe(true);
    expect(screen.getByText("اختار الأرقام بتتقري إزاي الأول")).toBeTruthy();

    state.postForm.mockResolvedValue({ ...unclear, numbers: [{ ...asked, answer: "comma" }] });
    fireEvent.click(decimals);
    await screen.findByText("مراجعة السطور");
    expect(settingsOf(1).settings.numbers).toEqual({ retail_price: "comma" });
    // Another option keeps the answer, and the import sends it.
    fireEvent.click(screen.getByRole("checkbox", { name: /أنشئ التصنيفات الناقصة/ }));
    await waitFor(() => expect(state.postForm).toHaveBeenCalledTimes(3));
    expect(settingsOf(2).settings.numbers).toEqual({ retail_price: "comma" });
    // Another column of the sheet is another question.
    fireEvent.change(screen.getByRole("combobox", { name: "سعر التجزئة" }), { target: { value: "2" } });
    await waitFor(() => expect(state.postForm).toHaveBeenCalledTimes(4));
    expect(settingsOf(3).settings.numbers).toEqual({});
  });

  it("asks once what the rows found by their name are, and sends the answer with the import", async () => {
    const mine = [2, 3, 4, 5].map((line) => ({ line, name: `صنف ${line}`, seen: 1, unclear: false, as_new: false }));
    const same_names = [...mine, { line: 8, name: "تيشيرت", seen: 0, unclear: true, as_new: false }, { line: 9, name: "تيشيرت", seen: 0, unclear: true, as_new: false }];
    state.postForm.mockResolvedValue({ ...PREVIEW, same_names });
    setup();
    await upload();
    const found = screen.getByRole("group", { name: "أصناف من غير باركود، واسمها موجود عندك (4 سطور)" });
    const unclear = screen.getByRole("group", { name: "أسماء متكررة من غير باركود (سطرين)" });
    expect(found.textContent).toContain("السطر 2: صنف 2");
    expect(found.textContent).toContain("و1 كمان");
    const [same, other] = within(found).getAllByRole<HTMLInputElement>("radio");
    const [leave, add] = within(unclear).getAllByRole<HTMLInputElement>("radio");
    expect([same, other, leave, add].map((r) => r.checked)).toEqual([true, false, true, false]);

    fireEvent.click(add);
    await waitFor(() => expect(state.postForm).toHaveBeenCalledTimes(2));
    expect(settingsOf(1).settings.as_new).toEqual({ 8: 0, 9: 0 });
    await waitFor(() => expect(other.matches(":disabled")).toBe(false));
    expect([same, other, leave, add].map((r) => r.checked)).toEqual([true, false, false, true]);
    fireEvent.click(other);
    await waitFor(() => expect(state.postForm).toHaveBeenCalledTimes(3));
    expect(settingsOf(2).settings.as_new).toEqual({ 2: 1, 3: 1, 4: 1, 5: 1, 8: 0, 9: 0 });
    await waitFor(() => expect(same.matches(":disabled")).toBe(false));
    fireEvent.click(same);
    await waitFor(() => expect(state.postForm).toHaveBeenCalledTimes(4));

    // The import sends what was said. Refused, it shows what is there by now, and an answer about before isn't one.
    await waitFor(() => expect(same.matches(":disabled")).toBe(false));
    fireEvent.click(screen.getByRole("radio", { name: /استورد السطور السليمة بس/ }));
    const now = same_names.map((r) => (r.unclear ? { ...r, seen: 2 } : r));
    state.postForm.mockResolvedValueOnce({ ...PREVIEW, same_names: now, committed: false, mode: "valid" });
    fireEvent.click(screen.getByRole("button", { name: /^استورد \d/ }));
    await waitFor(() => expect(state.postForm).toHaveBeenCalledTimes(5));
    expect(settingsOf(4).settings.as_new).toEqual({ 8: 0, 9: 0 });
    await waitFor(() => expect(leave.checked).toBe(true));
    // Another column of the sheet: the answers go.
    fireEvent.change(screen.getByRole("combobox", { name: "سعر التجزئة" }), { target: { value: "2" } });
    await waitFor(() => expect(state.postForm).toHaveBeenCalledTimes(6));
    expect(settingsOf(5).settings.as_new).toBeUndefined();
  });

  it("speaks English", async () => {
    state.locale = "en";
    state.postForm.mockResolvedValue(PREVIEW);
    setup();
    const input = document.getElementById("import-file-products") as HTMLInputElement;
    fireEvent.change(input, { target: { files: [new File(["x"], "items.xlsx")] } });
    await screen.findByText("Row check");
    expect(screen.getByText("Line 7:")).toBeTruthy();
    expect(screen.getByText(/«Retail price» is not a number/)).toBeTruthy();
    expect(screen.getByRole("radio", { name: /Import the valid rows only/ })).toBeTruthy();
  });
});

describe("ImportDialog review (owner trial)", () => {
  it("folds the matching when every column found its field, and opens it on «راجع»", async () => {
    state.postForm.mockResolvedValue({ ...PREVIEW, headers: ["اسم الصنف", "السعر"] });
    setup();
    await upload();
    expect(screen.getByText("كل الأعمدة اتطابقت (2 عمود)")).toBeTruthy();
    expect(screen.queryByRole("combobox", { name: "الاسم" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "راجع" }));
    expect(screen.getByRole("combobox", { name: "الاسم" })).toBeTruthy();
  });

  it("says which columns of the file are left over", async () => {
    state.postForm.mockResolvedValue(PREVIEW);
    setup();
    await upload();
    expect(screen.getByText(/أعمدة في ملفك مش متربطة بأي حقل \(هتتجاهل\): ملاحظة/)).toBeTruthy();
  });

  it("lists the rows that will be written, ten at a time, and the import's notes", async () => {
    const sample = Array.from({ length: 12 }, (_, i) => ({
      line: i + 2, action: i === 0 ? "update" : "create",
      values: { name: `صنف ${i + 1}`, retail_price: "45.00", category: "مشروبات", stock: i % 2 ? "24" : null },
    }));
    state.postForm.mockResolvedValue({
      ...PREVIEW, sample,
      counts: { rows: 12, create: 11, update: 1, skip: 0, errors: 0, warnings: 0 }, issues: [], error_file: null,
      preview_columns: [{ key: "name", label: "الاسم", label_en: "Name" }, { key: "retail_price", label: "السعر", label_en: "Price" },
                        { key: "category", label: "التصنيف", label_en: "Category" }, { key: "stock", label: "الرصيد الافتتاحي", label_en: "Opening stock" }],
      notes: [{ message: "هيتفعّل تتبع المخزون في 6 منتج عشان ليهم رصيد افتتاحي: …", message_en: "…" }],
    });
    setup();
    await upload();
    const table = screen.getByRole("table", { name: "السطور اللي هتتستورد" });
    expect(table.querySelectorAll("tbody tr")).toHaveLength(10);
    expect(table.textContent).toContain("تحديث");
    expect(table.textContent).toContain("صنف 1");
    fireEvent.click(screen.getByRole("button", { name: "التالي" }));
    expect(screen.getByRole("table", { name: "السطور اللي هتتستورد" }).querySelectorAll("tbody tr")).toHaveLength(2);
    expect(screen.getByRole("note").textContent).toContain("هيتفعّل تتبع المخزون");
  });
});

describe("import helpers", () => {
  it("names spreadsheet columns", () => {
    expect([0, 1, 25, 26, 27, 51, 52].map(columnLetter)).toEqual(["A", "B", "Z", "AA", "AB", "AZ", "BA"]);
  });
  it("says why the import can't run", () => {
    expect(runBlocker(PREVIEW, "valid")).toBeNull();
    expect(runBlocker(PREVIEW, "all")?.[0]).toContain("أخطاء");
    expect(runBlocker({ ...PREVIEW, counts: { ...PREVIEW.counts, create: 0, update: 0 } }, "valid")?.[0]).toBe("مفيش سطور هتتستورد");
  });
});
