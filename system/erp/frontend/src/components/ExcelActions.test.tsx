// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useI18nStore } from "@/i18n";
import { ExcelActions } from "./ExcelActions";

const download = vi.hoisted(() => vi.fn(() => Promise.resolve()));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), downloadExport: download }));

beforeEach(() => download.mockClear());
afterEach(cleanup);

it("downloads the list with the page's own search and filters", () => {
  useI18nStore.setState({ locale: "ar" });
  render(<ExcelActions list="customers" params={{ search: "هناء", include_inactive: "false" }} />);
  fireEvent.click(screen.getByRole("button", { name: "تنزيل Excel" }));
  expect(download).toHaveBeenCalledWith("/contacts/customers/export", { search: "هناء", include_inactive: "false" }, "customers.xlsx");
});

it("says while the file is being made, and once", async () => {
  useI18nStore.setState({ locale: "en" });
  let made = () => {};
  download.mockImplementationOnce(() => new Promise<void>((done) => { made = done; }));
  render(<ExcelActions list="sales" />);
  fireEvent.click(screen.getByRole("button", { name: "Download Excel" }));
  const [button, menu] = screen.getAllByRole("button", { name: "Preparing the file…" }) as HTMLButtonElement[];
  expect([button.disabled, menu.disabled]).toEqual([true, false]);  // the phone's «…» still opens
  fireEvent.click(button);
  expect(download).toHaveBeenCalledTimes(1);
  made();
  expect(((await screen.findByRole("button", { name: "Download Excel" })) as HTMLButtonElement).disabled).toBe(false);
});

it("says it in English, and is in the phone's menu beside the import", async () => {
  useI18nStore.setState({ locale: "en" });
  const onImport = vi.fn();
  render(<ExcelActions list="products" onImport={onImport} />);
  fireEvent.click(screen.getByRole("button", { name: "More" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "Import from Excel" }));
  expect(onImport).toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Download Excel" })).toBeTruthy();
});
