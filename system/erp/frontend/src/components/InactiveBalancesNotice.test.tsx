// @vitest-environment jsdom
// Stopped customers and suppliers keep their balances in the totals; the list says so and opens them.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { InactiveBalancesNotice } from "./InactiveBalancesNotice";

afterEach(cleanup);

describe("InactiveBalancesNotice", () => {
  it("says how many stopped accounts still have a balance, and opens them", () => {
    const onShow = vi.fn();
    render(<InactiveBalancesNotice count={1} total="150.00" noun="عميل" showing={false} onShow={onShow} onClear={() => undefined} />);
    expect(screen.getByRole("status").textContent).toContain("فيه أرصدة على حسابات موقوفة: 1 عميل");
    expect(screen.getByRole("status").textContent).toContain("150");
    fireEvent.click(screen.getByRole("button", { name: "اعرضهم" }));
    expect(onShow).toHaveBeenCalled();
  });

  it("offers the way back while they are shown, and says nothing when there are none", () => {
    const onClear = vi.fn();
    const { rerender } = render(<InactiveBalancesNotice count={1} total="1" noun="مورد" showing onShow={() => undefined} onClear={onClear} />);
    fireEvent.click(screen.getByRole("button", { name: "رجوع للكل" }));
    expect(onClear).toHaveBeenCalled();
    rerender(<InactiveBalancesNotice count={0} total="0" noun="مورد" showing={false} onShow={() => undefined} onClear={onClear} />);
    expect(screen.queryByRole("status")).toBeNull();
  });
});
