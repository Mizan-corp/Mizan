// @vitest-environment jsdom
// «محتاج مراجعة» and the notice of a sale the stock didn't cover open the count on that product, in that branch.
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (real) => ({ ...(await real<object>()), api }));
vi.mock("@app/components/AppShell", () => ({ useBranch: () => ({ branchId: "w1", noBranch: false, total: 2, warehouses: [] }) }));

import { ToastProvider } from "@/components/ui";
import { useAuth } from "@/stores/auth";
import { renderWithQuery } from "@app/testing/renderWithQuery";
import AdjustmentsPage from "../screens/AdjustmentsPage";

afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("opens on the product and the branch it is asked for, and saves the count there", async () => {
  useAuth.setState({ user: { id: "u", full_name: "أحمد" } as never, can: () => true });
  api.get.mockImplementation(async (path: string, params: { ids?: string } = {}) => {
    if (path === "/stock/warehouses") return [{ id: "w1", name: "الأول", is_active: true }, { id: "w2", name: "التاني", is_active: true }];
    if (path === "/products" && params.ids === "p1") return { items: [{ id: "p1", name: "شاحن سريع", unit: "قطعة", kind: "stocked" }], total: 1, page: 1, pages: 1 };
    return { items: [], total: 0, page: 1, pages: 1 };
  });
  api.post.mockResolvedValue({ items: [{ product_id: "p1", status: "saved", before: "-1", counted: "3" }] });
  renderWithQuery(<MemoryRouter initialEntries={["/inventory/adjustments?count=p1&branch=w2"]}><ToastProvider><AdjustmentsPage /></ToastProvider></MemoryRouter>);
  expect((await screen.findAllByText("شاحن سريع")).length).toBeGreaterThan(0);
  await waitFor(() => expect((document.getElementById("adj-wh") as HTMLSelectElement).value).toBe("w2"));
  expect((document.getElementById("adj-type") as HTMLSelectElement).value).toBe("count");
  fireEvent.change(document.getElementById("adj-qty")!, { target: { value: "3" } });
  fireEvent.click(screen.getByRole("button", { name: "احفظ الجرد" }));
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/inventory/stock/counts", expect.objectContaining({ warehouse_id: "w2", items: [{ product_id: "p1", qty: "3" }] })));
});
