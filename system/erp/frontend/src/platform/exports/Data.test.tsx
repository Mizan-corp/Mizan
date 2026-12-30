// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useI18nStore } from "@/i18n";
import Files from "./Files";
import Sample from "./Sample";

const m = vi.hoisted(() => ({ get: vi.fn(), download: vi.fn(), samples: { any: false, counts: {}, records: {}, can_remove: true } as unknown }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get: m.get }, downloadExport: m.download }));
vi.mock("@app/lib/samples", async (original) => ({ ...(await original<typeof import("@app/lib/samples")>()), useSampleData: () => m.samples }));

const FILES = [{ id: "customers", name: "العملاء", name_en: "Customers", icon: "Users", rows: 212 }, { id: "expenses", name: "المصروفات", name_en: "Expenses", icon: "Wallet", rows: 1 }];
const show = (page: React.ReactElement, locale = "ar") => {
  useI18nStore.setState({ locale: locale as "ar" | "en" });
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{page}</QueryClientProvider>);
};
beforeEach(() => { m.get.mockReset().mockResolvedValue(FILES); m.download.mockReset().mockResolvedValue(undefined); });
afterEach(() => { cleanup(); useI18nStore.setState({ locale: "ar" }); });

it("downloads everything in one file, and says it is being prepared", async () => {
  let ready: () => void = () => undefined;
  m.download.mockReturnValue(new Promise<void>((done) => { ready = done; }));
  show(<Files />);
  fireEvent.click(screen.getByRole("button", { name: "نزّل الكل" }));
  expect((await screen.findByRole("button", { name: "بنجهّز الملف…" }) as HTMLButtonElement).disabled).toBe(true);
  expect(m.download).toHaveBeenCalledWith("/exports/everything", { lang: "ar" }, "mizan-data.zip");
  ready();
  await screen.findByRole("button", { name: "نزّل الكل" });
});

it("downloads one file, each with how many rows it has", async () => {
  show(<Files />);
  fireEvent.click(screen.getByRole("button", { name: "أو ملف لوحده" }));
  fireEvent.click(await screen.findByRole("button", { name: "نزّل العملاء، 212 سطر" }));
  await waitFor(() => expect(m.download).toHaveBeenCalledWith("/exports/files/customers", undefined, "customers.xlsx"));
  expect(screen.getByRole("button", { name: "نزّل المصروفات، سطر واحد" })).toBeTruthy();
});

it("says so when a file doesn't come, beside it", async () => {
  m.download.mockRejectedValue(new Error("no"));
  show(<Files />, "en");
  fireEvent.click(screen.getByRole("button", { name: "Or one at a time" }));
  fireEvent.click(await screen.findByRole("button", { name: "Download Expenses, 1 row" }));
  expect((await screen.findByRole("alert")).textContent).toBe("The file didn't download. Try again.");
});

it("shows what the samples are, and that there are none when there are none", async () => {
  m.samples = { any: true, counts: {}, records: {}, can_remove: true };
  const { unmount } = show(<Sample />);
  expect(screen.getByRole("button", { name: "شوف هيتمسح إيه" })).toBeTruthy();
  unmount();
  m.samples = { any: false, counts: {}, records: {}, can_remove: true };
  show(<Sample />);
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.getByText("مفيش بيانات تجريبية: كل اللي هنا شغلك.")).toBeTruthy();
});
