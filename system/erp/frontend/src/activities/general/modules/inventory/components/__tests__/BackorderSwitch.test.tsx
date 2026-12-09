// @vitest-environment jsdom
// The per-product backorder switch: it shows the stored flag, and a toggle reaches the
// save payload as a real boolean either way (off must travel too, or the flag could
// never be turned back off).
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";

vi.mock("@/components/kit/switch", () => ({
  Switch: ({ checked, onCheckedChange, id }: any) => (
    <input id={id} type="checkbox" checked={!!checked} onChange={(e) => onCheckedChange(e.target.checked)} />
  ),
}));

import { BACKORDER_KEY, BackorderSwitch } from "../BackorderSwitch";
import { cleanExtra } from "@app/framework/forms";

afterEach(cleanup);

describe("the product backorder switch", () => {
  it("reads the stored flag: off when absent, on when true", () => {
    const { rerender } = render(<BackorderSwitch id="f" value={undefined} onChange={() => {}} />);
    expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(false);
    rerender(<BackorderSwitch id="f" value={true} onChange={() => {}} />);
    expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(true);
  });

  it("reports a switch-on and a switch-off", () => {
    const onChange = vi.fn();
    const { rerender } = render(<BackorderSwitch id="f" value={false} onChange={onChange} />);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(onChange).toHaveBeenCalledWith(true);
    rerender(<BackorderSwitch id="f" value={true} onChange={onChange} />);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(onChange).toHaveBeenLastCalledWith(false);
  });

  it("keeps both booleans in the saved extra, and drops only empty values", () => {
    // cleanExtra is what the page sends: `false` must survive so a merchant can turn
    // the flag back off, and the key is the one the storefront guard reads.
    expect(BACKORDER_KEY).toBe("allow_backorder");
    expect(cleanExtra({ [BACKORDER_KEY]: true })).toEqual({ allow_backorder: true });
    expect(cleanExtra({ [BACKORDER_KEY]: false })).toEqual({ allow_backorder: false });
    expect(cleanExtra({ [BACKORDER_KEY]: undefined, other: "" })).toEqual({});
  });
});
