// @vitest-environment jsdom
// What sits in drawers nobody counted: how much, whether it is in the total beside it, and the way to the count for whoever may count.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useI18nStore } from "@/i18n";
import { useModulesStore } from "@app/stores/modules";
import { UncountedDrawers } from "./UncountedDrawers";

const may = vi.hoisted(() => ({ rights: [] as string[], manager: true }));
const get = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api: { get } }));
vi.mock("@/stores/auth", () => ({ useAuth: (pick: any) => pick({ can: (p: string) => may.rights.includes(p), tenant: null, user: { id: "u1", is_manager: may.manager } }) }));

const OLDEST = { id: "s1", cashier_name: "سارة" };
beforeEach(() => {
  may.rights = ["shifts"]; may.manager = true;
  get.mockResolvedValue({ count: 1, total: "2509.50", oldest: OLDEST });
  useModulesStore.setState({ hasModule: () => true } as never);
});
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

function Shifts() { return <pre>{JSON.stringify(useLocation().state)}</pre>; }
const show = (props: Parameters<typeof UncountedDrawers>[0] = {}) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><Routes>
    <Route path="/" element={<UncountedDrawers {...props} />} /><Route path="*" element={<Shifts />} />
  </Routes></MemoryRouter></QueryClientProvider>);
const said = async () => (await screen.findByRole("status")).textContent;

it("says how much, that the total leaves it out, and opens that drawer's count", async () => {
  show({ total: true });
  expect(await said()).toBe("2,509.50 ج.م في درج اتقفل من غير عدّ، ومش محسوبة في الإجمالي. عِدّ الدرج");
  fireEvent.click(screen.getByRole("link", { name: "عِدّ الدرج" }));
  expect(JSON.parse((await screen.findByText(/viewShift/)).textContent!)).toEqual({ viewShift: OLDEST });
});

it("says no total where there is none, and counts the drawers", async () => {
  get.mockResolvedValue({ count: 3, total: "7200", oldest: OLDEST });
  show({ asked: { ready: true, branch: "b2" } });
  expect(await said()).toBe("7,200.00 ج.م في 3 أدراج اتقفلت من غير عدّ. عِدّ أقدمهم");
  expect(get).toHaveBeenCalledWith("/shifts/uncounted", { warehouse_id: "b2" });
});

it("reads in English", async () => {
  useI18nStore.setState({ locale: "en" });
  show({ total: true });
  expect(await said()).toMatch(/^2,509\.50 .* is in a drawer that was closed without a count, and isn’t in the total\. Count the drawer$/);
});

it("has no way to the count for who only reads the money, and is not asked for anybody else", async () => {
  may.rights = ["finance"]; may.manager = false;
  show({ total: true });
  expect(await said()).toContain("2,509.50");
  expect(screen.queryByRole("link")).toBeNull();
  cleanup(); get.mockClear(); may.rights = ["pos", "shifts"]; // a cashier
  show();
  await new Promise((r) => setTimeout(r, 30));
  expect(get).not.toHaveBeenCalledWith("/shifts/uncounted", expect.anything());
});

it("is silent when every drawer was counted", async () => {
  get.mockResolvedValue({ count: 0, total: "0", oldest: null });
  show({ total: true });
  await waitFor(() => expect(get).toHaveBeenCalledWith("/shifts/uncounted", expect.anything()));
  await new Promise((r) => setTimeout(r, 30));
  expect(screen.queryByRole("status")).toBeNull();
});
