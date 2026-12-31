// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { LayoutGrid } from "lucide-react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const at = vi.hoisted(() => ({ sell: undefined as object | undefined }));
vi.mock("./api", () => ({ useRecentSales: () => ({ data: [] }), useCurrentShift: () => ({ data: null }) }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "b1" }) }));
vi.mock("@app/lib/selling", () => ({ useSelling: () => at.sell }));
import { useI18nStore } from "@/i18n";
import { RecentSales } from "./widgets";

afterEach(() => { cleanup(); useI18nStore.setState({ locale: "ar" }); });
const open = () => render(<MemoryRouter><RecentSales /></MemoryRouter>);

it("sends a shop with no invoices yet to where it sells", () => {
  open();
  expect(screen.getByRole("link", { name: /ابدأ البيع الآن/ }).getAttribute("href")).toMatch(/\/pos$/);
  cleanup();

  at.sell = { to: "/restaurant/tables", label: "الصالة والطلبات", label_en: "Tables and orders", icon: LayoutGrid };
  open();
  expect(screen.getByRole("link", { name: /الصالة والطلبات/ }).getAttribute("href")).toMatch(/\/restaurant\/tables$/);
  expect(document.body.textContent).not.toMatch(/كاشير|البيع الآن/);
  cleanup();

  useI18nStore.setState({ locale: "en" });
  open();
  expect(screen.getByRole("link", { name: /Tables and orders/ })).toBeTruthy();
});
