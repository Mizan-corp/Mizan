// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render as renderAlone, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { UncostedNotice } from "./UncostedNotice";

afterEach(cleanup);

const render = (ui: ReactElement) => renderAlone(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);

describe("UncostedNotice", () => {
  it("says how much of the profit has no cost, and that writing it corrects it", () => {
    render(<UncostedNotice uncosted={{ sales: "300.00", products: 3, without_cost: 3 }} />);
    expect(screen.getByRole("status").textContent).toMatch(/300\.00.*من غير تكلفة \(3 أصناف\)\. اكتب تكلفة الصنف في صفحته/);
  });
  it("doesn't promise a correction when the products have a cost by now", () => {
    render(<UncostedNotice uncosted={{ sales: "90.00", products: 1, without_cost: 0 }} />);
    expect(screen.getByRole("status").textContent).toMatch(/\(صنف واحد\)\.$/);
  });
  it("is silent when every sale has a cost", () => {
    render(<UncostedNotice uncosted={{ sales: "0.00", products: 0, without_cost: 0 }} />);
    expect(screen.queryByRole("status")).toBeNull();
  });
});
