// @vitest-environment jsdom
// The two per-product switches the storefront's stock rules depend on: tracking and
// backorders, both real product columns. Each shows the stored value and reports both
// directions, so a flag can be turned back off.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

vi.mock("@/components/kit/switch", () => ({
  Switch: ({ checked, onCheckedChange, id }: any) => (
    <input id={id} type="checkbox" checked={!!checked} onChange={(e) => onCheckedChange(e.target.checked)} />
  ),
}));

import { BackorderSwitch, TrackingSwitch } from "../ProductSwitches";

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

  it("takes the flag as the product's own boolean, not an extra value", () => {
    // The column, not an `extra` key: an extra key only exists where an activity
    // variant or the workspace declares that field, and on this shop none did, so
    // the save was refused as an unknown field and the switch never persisted.
    const { rerender } = render(<BackorderSwitch id="b" value={false} onChange={() => {}} />);
    expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(false);
    rerender(<BackorderSwitch id="b" value={true} onChange={() => {}} />);
    expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(true);
  });
});
