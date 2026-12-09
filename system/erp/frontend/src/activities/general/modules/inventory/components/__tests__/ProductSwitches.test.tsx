// @vitest-environment jsdom
// The two per-product switches the storefront's stock rules depend on: tracking (a
// real column) and backorders (the flag in `extra`). Each shows the stored value and
// reports both directions, so a flag can be turned back off.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

vi.mock("@/components/kit/switch", () => ({
  Switch: ({ checked, onCheckedChange, id }: any) => (
    <input id={id} type="checkbox" checked={!!checked} onChange={(e) => onCheckedChange(e.target.checked)} />
  ),
}));

import { BACKORDER_KEY, BackorderSwitch, TrackingSwitch } from "../ProductSwitches";
import { cleanExtra } from "@app/framework/forms";

afterEach(cleanup);

describe("the product tracking switch", () => {
  it("reads the stored column: on only for tracked", () => {
    const { rerender } = render(<TrackingSwitch id="t" tracked="untracked" onChange={() => {}} />);
    expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(false);
    rerender(<TrackingSwitch id="t" tracked={undefined} onChange={() => {}} />);
    expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(false);
    rerender(<TrackingSwitch id="t" tracked="tracked" onChange={() => {}} />);
    expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(true);
  });

  it("reports both directions", () => {
    const onChange = vi.fn();
    const { rerender } = render(<TrackingSwitch id="t" tracked="untracked" onChange={onChange} />);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(onChange).toHaveBeenCalledWith(true);
    rerender(<TrackingSwitch id="t" tracked="tracked" onChange={onChange} />);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(onChange).toHaveBeenLastCalledWith(false);
  });
});

describe("the product backorder switch", () => {
  it("reads the stored flag: off when absent, on when true", () => {
    const { rerender } = render(<BackorderSwitch id="b" value={undefined} onChange={() => {}} />);
    expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(false);
    rerender(<BackorderSwitch id="b" value={true} onChange={() => {}} />);
    expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(true);
  });

  it("reports a switch-on and a switch-off", () => {
    const onChange = vi.fn();
    const { rerender } = render(<BackorderSwitch id="b" value={false} onChange={onChange} />);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(onChange).toHaveBeenCalledWith(true);
    rerender(<BackorderSwitch id="b" value={true} onChange={onChange} />);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(onChange).toHaveBeenLastCalledWith(false);
  });

  it("keeps both booleans in the saved extra, and drops only empty values", () => {
    expect(BACKORDER_KEY).toBe("allow_backorder");
    expect(cleanExtra({ [BACKORDER_KEY]: true })).toEqual({ allow_backorder: true });
    expect(cleanExtra({ [BACKORDER_KEY]: false })).toEqual({ allow_backorder: false });
    expect(cleanExtra({ [BACKORDER_KEY]: undefined, other: "" })).toEqual({});
  });
});
