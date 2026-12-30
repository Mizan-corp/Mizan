// @vitest-environment jsdom
// The boxes #743 left: a branch's request of "1,5" answered «[DecimalError] Invalid argument», and a role's maximum discount or
// a medicine's price typed with a comma was refused by the server.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(async () => ({})), put: vi.fn(async () => ({})) }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api }));

import { LabelsDialog } from "@activities/general/modules/inventory/components/LabelsDialog";
import { amountProblem } from "@app/lib/amount";
import AdjustmentsPage from "@activities/general/modules/inventory/screens/AdjustmentsPage";
import { useAuth } from "@/stores/auth";

const draw = (page: React.ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter><ToastProvider>{page}</ToastProvider></MemoryRouter></QueryClientProvider>);
const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "a", name: "المعادي" }, { id: "b", name: "الدقي" }],
  "/products": { items: [{ id: "p1", name: "جبنة", code: null }] },
};
beforeEach(() => { api.get.mockImplementation(async (path: string) => ANSWERS[path] ?? { items: [], total: 0, page: 1, pages: 1 }); });
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("a whole number refuses 1,5 in words, and never makes 15 of it", () => {
  for (const typed of ["1,5", "1.5", "٣٣٫٥", "1,2,3"]) expect(amountProblem(typed, { places: 0 }), typed).toBe("اكتب رقم صحيح من غير كسور، 5 مثلًا.");
  for (const typed of ["15", "٣٣", " 7 "]) expect(amountProblem(typed, { places: 0 }), typed).toBeNull();
  expect(amountProblem("0", { places: 0, min: 1, max: 31 })).toBe("اكتب رقم من {min} لـ {max}.");
});

it("prints no labels while a count can't be read", async () => {
  api.post.mockImplementation(async () => ({ items: [{ id: "p1", name: "جبنة", name_en: null, barcode: "622", sizes: ["38x25"] }] }) as never);
  draw(<LabelsDialog items={[{ id: "p1", copies: 1 }]} onClose={() => {}} />);
  const box = await screen.findByLabelText("عدد ملصقات جبنة");
  fireEvent.change(box, { target: { value: "1,2" } });
  expect(box.closest("li")!.textContent).toContain("اكتب رقم صحيح من غير كسور، 5 مثلًا.");
  expect(screen.getByRole<HTMLButtonElement>("button", { name: /اطبع الملصقات/ }).disabled).toBe(true);
  fireEvent.change(box, { target: { value: "١٢" } });
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "اطبع الملصقات (12)" }).disabled).toBe(false);
});

it("a stock adjustment says under the quantity that it can't be read", async () => {
  useAuth.setState({ user: { id: "u", permissions: ["operations", "inventory"] } as never });
  draw(<AdjustmentsPage />);
  const box = (await screen.findAllByLabelText(/^(الكمية|الموجود) \*$/))[0]!;
  fireEvent.change(box, { target: { value: "نص" } });
  expect(box.parentElement!.textContent).toContain("اكتبه بالأرقام، 33.50 مثلًا.");
});

it("asks which «1,500» a count of what is weighed means, in the box that also says what it can't read", async () => {
  api.get.mockImplementation(async (path: string) => path === "/products" ? { items: [{ id: "p1", name: "جبنة", unit: "كجم", code: null }] } : ANSWERS[path] ?? { items: [], total: 0, page: 1, pages: 1 });
  draw(<AdjustmentsPage />);
  fireEvent.change(screen.getAllByLabelText("بحث عن صنف")[0], { target: { value: "جبنة" } });
  fireEvent.click(await screen.findByText("جبنة", undefined, { timeout: 20_000 }));
  const box = screen.getByLabelText<HTMLInputElement>("الموجود *");
  const save = () => screen.getByRole<HTMLButtonElement>("button", { name: "احفظ الجرد" });
  fireEvent.change(box, { target: { value: "نص" } });
  expect(screen.getByText("اكتبه بالأرقام، 33.50 مثلًا.")).toBeTruthy();
  fireEvent.change(box, { target: { value: "1,500" } });
  expect(screen.getByText("تقصد كام؟")).toBeTruthy();
  expect([box.getAttribute("aria-invalid"), save().disabled]).toEqual(["true", true]);
  fireEvent.click(screen.getByRole("button", { name: /1\.5/ }));
  expect([box.value, screen.queryByText("تقصد كام؟"), save().disabled]).toEqual(["1.5", null, false]);
  fireEvent.click(save());
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/inventory/stock/counts", expect.objectContaining({ items: [{ product_id: "p1", qty: "1.5" }] })));
});
