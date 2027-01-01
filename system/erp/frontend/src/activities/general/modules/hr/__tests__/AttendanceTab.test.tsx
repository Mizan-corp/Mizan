// @vitest-environment jsdom
// The attendance file: chosen from the dialog, read before anything is saved, sent with the reader's language, a sample to download.
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";
import { ApiError } from "@/lib/api";

const { get, postForm, download } = vi.hoisted(() => ({ get: vi.fn(), postForm: vi.fn(), download: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get, postForm }, downloadExport: download }));

import { useI18nStore } from "@/i18n";
import { AttendanceTab } from "../components/AttendanceTab";

beforeEach(() => {
  get.mockImplementation(async (url: string) => (url === "/hr/attendance/choices" ? { people: [], shifts: [] } : { items: [], total: 0, page: 1, page_size: 50 }));
  download.mockResolvedValue(undefined);
});
afterEach(() => { cleanup(); [get, postForm, download].forEach((f) => f.mockReset()); useI18nStore.setState({ locale: "ar" }); });

const open = (name: string) => { renderWithQuery(<AttendanceTab />); fireEvent.click(screen.getByRole("button", { name })); return within(screen.getByRole("dialog")); };
const pick = (label: string) => fireEvent.change(screen.getByLabelText(label), { target: { files: [new File(["x"], "log.xlsx")] } });

const answers = (said: object) => postForm.mockImplementation(async (to: string) => ({ ...said, saved: !to.includes("check=true") }));

it("reads the file first, and saves one with a row it can't read only once that was seen", async () => {
  answers({ added: 20, updated: 1, skipped: 2, total: 23, errors: ["السطر 4: الوقت «تسعة» مش مقروء."] });
  const dialog = open("استيراد ملف البصمة");
  pick("ملف الحضور");
  expect(await dialog.findByText("في سطور مش هتدخل. لسه ما اتحفظش حاجة.")).toBeTruthy();
  expect(dialog.getByText("السطر 4: الوقت «تسعة» مش مقروء.")).toBeTruthy();
  expect(dialog.getByText("أيام هتتضاف: 20، وهتتحدّث: 1، وهتتساب: 2.")).toBeTruthy();
  expect(postForm.mock.calls.map(([to]) => to)).toEqual(["/hr/attendance/import-csv?lang=ar&check=true"]);
  fireEvent.click(dialog.getByRole("button", { name: "استورد الباقي" }));
  expect(await dialog.findByText("أيام اتضافت: 20، واتحدّثت: 1، واتسابت: 2.")).toBeTruthy();
  expect(postForm.mock.calls[1][0]).toBe("/hr/attendance/import-csv?lang=ar");
  expect((postForm.mock.calls[1][1] as FormData).get("file")).toBeTruthy(); // the same file again
  answers({ added: 13, updated: 0, skipped: 2, total: 15, errors: [] }); // nothing to say: it is saved at once
  pick("ملف الحضور");
  expect(await dialog.findByText("أيام اتضافت: 13، واتسابت: 2.")).toBeTruthy();
  answers({ added: 0, updated: 0, skipped: 3, total: 3, errors: ["السطر 2: الوقت «تسعة» مش مقروء."] });
  pick("ملف الحضور");
  expect(await dialog.findByText("أيام هتتساب: 3.")).toBeTruthy();
  expect(dialog.queryByRole("button", { name: "استورد الباقي" })).toBeNull(); // there is no rest
  answers({ added: 0, updated: 0, skipped: 0, total: 0, errors: [] });
  pick("ملف الحضور");
  expect(await dialog.findByText("الملف مفيهوش أيام.")).toBeTruthy();
  fireEvent.click(dialog.getByRole("button", { name: "نزّل ملف مثال" }));
  await waitFor(() => expect(download).toHaveBeenCalledWith("/hr/attendance/sample-file", undefined, "attendance-sample.xlsx"));
});

it("lists the days it left as they were recorded, apart from what is wrong with the file", async () => {
  const day = "منى، الاثنين 29 ديسمبر 2025: المسجّل حضور 09:10 وانصراف 17:01، وفي الملف حضور 09:10 من غير انصراف.";
  answers({ added: 0, updated: 0, skipped: 2, total: 2, errors: [], kept: [day] });
  const dialog = open("استيراد ملف البصمة");
  pick("ملف الحضور");
  const list = await dialog.findByRole("list", { name: /^أيام المسجّل فيها غير اللي في الملف/ });
  expect(within(list).getAllByRole("listitem").map((x) => x.textContent)).toEqual([day]);
  expect(postForm).toHaveBeenCalledTimes(2); // nothing is lost by it, so it doesn't wait to be seen first
  expect(dialog.getByText("أيام اتسابت: 2.")).toBeTruthy();
});

it("is all in English for an English reader, the refusal too", async () => {
  useI18nStore.setState({ locale: "en" });
  postForm.mockRejectedValue(new ApiError(400, "The file has no column for: date."));
  const dialog = open("Import the attendance file");
  pick("Attendance file");
  expect(await dialog.findByText("The file has no column for: date.")).toBeTruthy();
  expect(postForm.mock.calls[0][0]).toBe("/hr/attendance/import-csv?lang=en&check=true");
  await screen.findByText("No attendance recorded this month");
  expect(document.body.textContent).not.toMatch(/[ء-ي]/);
});

it("says of a day only what isn't usual, and opens it to change", async () => {
  const day = { employee_id: "e1", emp_name: "منى علي", work_date: "2026-12-07", check_in: "2026-12-07T09:11:00Z", check_out: null, edited: false, edit_reason: null, notes: null, shift_override: null };
  get.mockImplementation(async (url: string) => (url === "/hr/attendance/choices" ? { people: [{ id: "e1", name: "منى علي" }], shifts: [] }
    : { items: [{ ...day, id: "1", status: "present" }, { ...day, id: "2", status: "leave", check_in: null, edited: true, edit_reason: "تعديل يدوي" }], total: 2, page: 1, page_size: 50 }));
  renderWithQuery(<AttendanceTab />);
  const table = within(await screen.findByRole("table"));
  expect(table.queryByText("حاضر")).toBeNull();
  expect(table.getByText("إجازة · يدوي")).toBeTruthy();
  fireEvent.click(within(screen.getByRole("list")).getAllByRole("button")[0]);
  expect((within(screen.getByRole("dialog")).getByLabelText("الحضور") as HTMLInputElement).value).toBe("09:11");
});

it("sends a file once however many times «استورد الباقي» is pressed, and one that failed again as the same attempt", async () => {
  answers({ added: 2, updated: 0, skipped: 2, total: 4, errors: ["السطر 3: الوقت «تسعة» مش مقروء."] });
  const dialog = open("استيراد ملف البصمة");
  pick("ملف الحضور");
  const rest = await dialog.findByRole("button", { name: "استورد الباقي" });
  postForm.mockImplementationOnce(async () => { throw new ApiError(0, "مفيش اتصال."); });
  act(() => { rest.click(); rest.click(); }); // both before the page is drawn again
  expect(await dialog.findByText("مفيش اتصال.")).toBeTruthy();
  expect(postForm).toHaveBeenCalledTimes(2); // the reading, and one press
  let answer = (_: object) => {};
  postForm.mockImplementationOnce(() => new Promise((done) => { answer = done; }));
  fireEvent.click(rest);
  await waitFor(() => expect((rest as HTMLButtonElement).disabled).toBe(true));
  fireEvent.click(rest);
  answer({ added: 2, updated: 0, skipped: 2, total: 4, errors: [], saved: true });
  expect(await dialog.findByText("أيام اتضافت: 2، واتسابت: 2.")).toBeTruthy();
  expect(postForm).toHaveBeenCalledTimes(3);
  const [first, again] = postForm.mock.calls.slice(1).map(([, form]) => (form as FormData).get("client_id"));
  expect(first).toMatch(/^[0-9a-f-]{36}$/);
  expect(again).toBe(first);
  answers({ added: 1, updated: 0, skipped: 0, total: 1, errors: [] });
  pick("ملف الحضور");
  expect(await dialog.findByText("أيام اتضافت: 1.")).toBeTruthy();
  expect((postForm.mock.calls.at(-1)![1] as FormData).get("client_id")).not.toBe(first); // a file chosen again is another
});
