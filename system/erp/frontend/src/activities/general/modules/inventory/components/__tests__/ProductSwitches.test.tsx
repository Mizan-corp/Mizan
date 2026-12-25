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

import { LeadDaysField, BackorderSwitch, TrackingSwitch, leadDaysBody, leadDaysProblem } from "../ProductSwitches";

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

describe("the preparation time when sold without stock (sf3 trial)", () => {
  it("is from-to days; one number alone is that many days; empty clears it on an edit only", () => {
    expect(leadDaysBody("2", "4", true)).toEqual({ lead_days_min: 2, lead_days_max: 4 });
    expect(leadDaysBody("", "3", false)).toEqual({ lead_days_min: 3, lead_days_max: 3 });
    expect(leadDaysBody(" ", "", true)).toEqual({ clear_lead_days: true });
    expect(leadDaysBody("", "", false)).toEqual({});
  });

  it("names what is wrong in plain words", () => {
    expect(leadDaysProblem("", "")).toBeNull();
    expect(leadDaysProblem("1", "3")).toBeNull();
    expect(leadDaysProblem("4", "2")).toContain("«من»");
    expect(leadDaysProblem("91", "")).toContain("من 0 لـ 90");
    expect(leadDaysProblem("x", "")).toContain("من 0 لـ 90");
    expect(leadDaysProblem("٣", "٥")).toBeNull();
    expect(leadDaysBody("٢", "٤", false)).toEqual({ lead_days_min: 2, lead_days_max: 4 });
  });

  it("reports both boxes and says what the site does with it", () => {
    const onChange = vi.fn();
    render(<LeadDaysField id="d" min="1" max="" onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("مدة التجهيز: إلى"), { target: { value: "3" } });
    expect(onChange).toHaveBeenCalledWith("1", "3");
    expect(screen.getByText(/الموقع بيضيف المدة دي على أيام التوصيل/)).toBeTruthy();
  });
});
