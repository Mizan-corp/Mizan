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

it("says it in English, and is in the phone's menu beside the import", async () => {
  useI18nStore.setState({ locale: "en" });
  const onImport = vi.fn();
  render(<ExcelActions list="products" onImport={onImport} />);
  fireEvent.click(screen.getByRole("button", { name: "More" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "Import from Excel" }));
  expect(onImport).toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Download Excel" })).toBeTruthy();
});
