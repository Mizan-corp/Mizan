// @vitest-environment jsdom
// The attendance file: chosen from the dialog, sent with the reader's language, what was left out said beside it, a sample to download.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";
import { ApiError } from "@/lib/api";

const { get, postForm, download } = vi.hoisted(() => ({ get: vi.fn(), postForm: vi.fn(), download: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, postForm }, downloadExport: download }));

import { useI18nStore } from "@/i18n";
import { AttendanceTab } from "../components/AttendanceTab";

beforeEach(() => {
  get.mockImplementation(async (url: string) => (url === "/hr/shifts" ? [] : { items: [], total: 0, page: 1, page_size: 50 }));
  download.mockResolvedValue(undefined);
});
afterEach(() => { cleanup(); [get, postForm, download].forEach((f) => f.mockReset()); useI18nStore.setState({ locale: "ar" }); });

const open = (name: string) => { renderWithQuery(<AttendanceTab />); fireEvent.click(screen.getByRole("button", { name })); return within(screen.getByRole("dialog")); };
const pick = (label: string) => fireEvent.change(screen.getByLabelText(label), { target: { files: [new File(["x"], "log.xlsx")] } });

it("imports the file and says what was left out", async () => {
  postForm.mockResolvedValue({ added: 20, updated: 1, skipped: 2, total: 23, errors: ["السطر 4: الوقت «1700» مش مقروء."] });
  const dialog = open("استيراد ملف البصمة");
  pick("ملف الحضور");
  expect(await dialog.findByText("أيام اتضافت: 20، واتحدّثت: 1، واتسابت: 2.")).toBeTruthy();
  expect(dialog.getByText("السطر 4: الوقت «1700» مش مقروء.")).toBeTruthy();
  expect(postForm.mock.calls[0][0]).toBe("/hr/attendance/import-csv?lang=ar");
  postForm.mockResolvedValue({ added: 13, updated: 0, skipped: 2, total: 15, errors: [] });
  pick("ملف الحضور");
  expect(await dialog.findByText("أيام اتضافت: 13، واتسابت: 2.")).toBeTruthy();
  postForm.mockResolvedValue({ added: 0, updated: 0, skipped: 0, total: 0, errors: [] });
  pick("ملف الحضور");
  expect(await dialog.findByText("الملف مفيهوش أيام.")).toBeTruthy();
  fireEvent.click(dialog.getByRole("button", { name: "نزّل ملف مثال" }));
  await waitFor(() => expect(download).toHaveBeenCalledWith("/hr/attendance/sample-file", undefined, "attendance-sample.xlsx"));
});

it("is all in English for an English reader, the refusal too", async () => {
  useI18nStore.setState({ locale: "en" });
  postForm.mockRejectedValue(new ApiError(400, "The file has no column for: date."));
  const dialog = open("Import the attendance file");
  pick("Attendance file");
  expect(await dialog.findByText("The file has no column for: date.")).toBeTruthy();
  expect(postForm.mock.calls[0][0]).toBe("/hr/attendance/import-csv?lang=en");
  await screen.findByText("No attendance recorded this month");
  expect(document.body.textContent).not.toMatch(/[ء-ي]/);
});

it("says of a day only what isn't usual, and opens it to change", async () => {
  const day = { employee_id: "e1", emp_name: "منى علي", work_date: "2026-12-07", check_in: "2026-12-07T09:11:00Z", check_out: null, edited: false, edit_reason: null, notes: null, shift_override: null };
  get.mockImplementation(async (url: string) => (url === "/hr/shifts" ? [] : url === "/hr/employees" ? { items: [{ id: "e1", name: "منى علي" }], total: 1 }
    : { items: [{ ...day, id: "1", status: "present" }, { ...day, id: "2", status: "leave", check_in: null, edited: true, edit_reason: "تعديل يدوي" }], total: 2, page: 1, page_size: 50 }));
  renderWithQuery(<AttendanceTab />);
  const table = within(await screen.findByRole("table"));
  expect(table.queryByText("حاضر")).toBeNull();
  expect(table.getByText("إجازة · يدوي")).toBeTruthy();
  fireEvent.click(within(screen.getByRole("list")).getAllByRole("button")[0]);
  expect((within(screen.getByRole("dialog")).getByLabelText("الحضور") as HTMLInputElement).value).toBe("09:11");
});
