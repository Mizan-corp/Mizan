// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Line, Review } from "../api";

const get = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (real) => ({ ...(await real<typeof import("@/lib/api")>()), api: { get, post: vi.fn(), put: vi.fn() } }));
import ReviewPage from "../ReviewPage";

const line = (more: Partial<Line>): Line => ({
  product_id: "p1", name: "ماوس", name_en: null, unit: "عدد", shelf_number: null, status: "first", ask: null, first: true, counted: "11", expected: null,
  difference: null, on_hand: "10", unit_cost: "50", value: "500", needs_price: false, needs_cost: false, sold_soon_after: false, by_person: { u1: "11" }, parts: [], coming: [], last_at: "2026-12-28T10:00:00Z", ...more,
});
const review = (lines: Line[], more: Partial<Review> = {}): Review => ({
  id: "s1", number: 1, status: "open", version: "v", first_time: true, lines, people: [], not_counted: 1, late: 0, phones_known: true, phones: [], late_lines: [], closed_by_name: null, closed_at: null,
  left: [{ product_id: "p7", name: "شنطة", name_en: null, unit: "عدد", shelf_number: null, recorded: null, none_left: false }],
  totals: { first: { products: 1, value: "500" }, short: { products: 0, value: "0" }, over: { products: 0, value: "0" }, same: 0, left_out: 0 }, ...more,
});
const stocktake = { id: "s1", number: 1, warehouse_id: "w", warehouse_name: "الفرع الرئيسي", scope: "all", shelf: null, category_id: null, category_name: null, category_name_en: null, show_recorded: false, status: "open", started_at: "2026-12-28T09:00:00Z", closed_at: null, closed_by_name: null, counted_by: ["منى"], products: 1, net: null, late: 0, people: [], phones: [] };

function show(r: Review) {
  get.mockImplementation(async (path: string) => (path.endsWith("/review") ? r : stocktake));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={["/s/s1"]}><Routes><Route path="/s/:id" element={<ReviewPage />} /></Routes></MemoryRouter></QueryClientProvider>);
}
afterEach(cleanup);

describe("the review", () => {
  it("of a first count lists what he has, with no word of a difference or an expected number", async () => {
    show(review([line({})]));
    expect((await screen.findAllByText("ده اللي عندي")).length).toBeGreaterThan(0);
    expect(screen.getByText("اللي عندك")).toBeTruthy();
    const text = document.body.textContent ?? "";
    for (const word of ["الفرق", "المفروض", "ناقص", "زيادة", "على السيستم"]) expect(text).not.toContain(word);
    expect(document.querySelector("[class*=text-destructive-ink]")).toBeNull();
    expect(document.querySelector("[class*=text-success-ink]")).toBeNull();
  });

  it("of a later count shows each difference beside what was expected", async () => {
    show(review([line({ first: false, status: "difference", expected: "12", difference: "-1", value: "-50" })], {
      first_time: false, totals: { first: { products: 0, value: "0" }, short: { products: 1, value: "-50" }, over: { products: 0, value: "0" }, same: 3, left_out: 0 },
    }));
    expect((await screen.findAllByText("اعتمد الجرد")).length).toBeGreaterThan(0);
    expect(screen.getByText("عدّيتوا 11، والمفروض 12")).toBeTruthy();
    expect(document.body.textContent).toContain("−1");
  });

  it("asks about a later count ten times what was expected, with the way to count it again", async () => {
    show(review([line({ first: false, status: "difference", ask: "slip", counted: "110", expected: "9", difference: "101", value: "12120" })], {
      first_time: false, totals: { first: { products: 0, value: "0" }, short: { products: 0, value: "0" }, over: { products: 1, value: "12120" }, same: 0, left_out: 0 },
    }));
    expect(await screen.findByText("بصّ على دول الأول")).toBeTruthy();
    expect(screen.getByText("عدّيتوا 110، والمفروض 9. الرقم ده صح؟")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "عِدّه تاني" }).length).toBeGreaterThan(0);
  });

  it("says on the product's own line which of a surplus is a transfer's goods, and again before approving", async () => {
    show(review([line({ first: false, status: "difference", counted: "9", expected: "6", difference: "3", value: "150", coming: [{ transfer_id: "t1", number: "DSP-000006", qty: "3", received: false }] })], {
      first_time: false, totals: { first: { products: 0, value: "0" }, short: { products: 0, value: "0" }, over: { products: 1, value: "150" }, same: 0, left_out: 0 },
    }));
    const said = await screen.findAllByText("3 في تحويل DSP-000006 لسه ما دخلوش الرصيد. لو اتعدّوا، يبقوا مش زيادة.");
    expect(said).toHaveLength(2); // the phone's line and the table's
    for (const x of said) expect((x.closest("li") ?? x.closest("tr")?.previousElementSibling)?.textContent).toContain("ماوس"); // the table gives it the row under the product
    fireEvent.click(screen.getAllByRole("button", { name: "اعتمد الجرد" })[0]);
    expect(await screen.findByText("زيادة ممكن تكون بضاعة تحويل: صنف واحد. بصّ عليها قبل ما تعتمد.")).toBeTruthy();
  });
});
