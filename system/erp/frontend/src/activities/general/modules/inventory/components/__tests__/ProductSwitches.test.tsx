// @vitest-environment jsdom
// What a product is to the stock, on its form: goods or a service, never counted, its first count, and
// backorders. All real product columns; each switch shows the stored value and reports both directions, so
// a flag can be turned back off.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

vi.mock("@/components/kit/switch", () => ({
  Switch: ({ checked, onCheckedChange, id }: any) => (
    <input id={id} type="checkbox" checked={!!checked} onChange={(e) => onCheckedChange(e.target.checked)} />
  ),
}));

import { BackorderSwitch, KindSelect, LeadDaysField, NeverCountSwitch, OpeningQtyField, leadDaysBody, leadDaysProblem } from "../ProductSwitches";

afterEach(cleanup);

describe("what a product is to the stock", () => {
  it("is goods or a service, and a service says it has no stock", () => {
    const onChange = vi.fn();
    const { rerender } = render(<KindSelect id="k" value="stocked" onChange={onChange} />);
    expect(screen.queryByText(/من غير مخزون/)).toBeNull();
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "service" } });
    expect(onChange).toHaveBeenCalledWith("service");
    rerender(<KindSelect id="k" value="service" onChange={onChange} />);
    expect(screen.getByText("الخدمة بتتباع من غير مخزون ولا جرد.")).toBeTruthy();
  });

  it("may be never counted, both ways", () => {
    const onChange = vi.fn();
    const { rerender } = render(<NeverCountSwitch id="n" value={undefined} onChange={onChange} />);
    expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(false);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(onChange).toHaveBeenLastCalledWith(true);
    rerender(<NeverCountSwitch id="n" value={true} onChange={onChange} />);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(onChange).toHaveBeenLastCalledWith(false);
  });

  it("takes the first count, says empty isn't zero, and asks for a branch only when there are several", () => {
    const onChange = vi.fn();
    const one = [{ id: "a", name: "الفرع" }], two = [...one, { id: "b", name: "المخزن" }];
    const { rerender } = render(<OpeningQtyField id="q" qty="" unit="قطعة" warehouseId="a" warehouses={one} onChange={onChange} />);
    expect(screen.getByText(/مش عارف العدد؟ سيبها فاضية وعدّه بعدين/)).toBeTruthy();
    expect(screen.queryByRole("combobox")).toBeNull();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "٥" } });
    expect(onChange).toHaveBeenLastCalledWith("٥", "a");
    rerender(<OpeningQtyField id="q" qty="كتير" unit="قطعة" warehouseId="a" warehouses={two} onChange={onChange} />);
    expect(screen.getByRole("alert").textContent).toContain("اكتب رقم");
    fireEvent.change(screen.getByLabelText("في أنهي فرع"), { target: { value: "b" } });
    expect(onChange).toHaveBeenLastCalledWith("كتير", "b");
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
