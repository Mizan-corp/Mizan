// @vitest-environment jsdom
// A new shop's till said «لا توجد منتجات مطابقة للبحث» with nothing searched for.
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const auth = vi.hoisted(() => ({ perms: ["pos"] as string[] }));
vi.mock("@/stores/auth", () => ({ useAuth: (sel: (s: unknown) => unknown) => sel({ can: (p: string) => auth.perms.includes(p) }) }));
vi.mock("@app/lib/tenant", () => ({ TenantLink: ({ to, ...rest }: { to: string }) => <a href={to} {...rest} /> }));

import { NoProducts } from "../components/NoProducts";

afterEach(cleanup);
const show = (searched: boolean) => render(<MemoryRouter><NoProducts searched={searched} /></MemoryRouter>);

it("says the shop has nothing to sell yet, and leads whoever may to the products", () => {
  show(false);
  expect(screen.getByText("لا توجد أصناف للبيع بعد")).toBeTruthy();
  expect(screen.queryByRole("link")).toBeNull();
  cleanup();
  auth.perms = ["pos", "inventory"];
  const { container } = show(false);
  expect(container.querySelector("a")?.getAttribute("href")).toBe("/products");
  cleanup();
  show(true);
  expect(screen.getByText("لا توجد منتجات مطابقة للبحث")).toBeTruthy();
});
