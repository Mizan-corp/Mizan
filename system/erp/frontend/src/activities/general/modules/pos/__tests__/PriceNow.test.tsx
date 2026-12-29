// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PriceNow } from "../components/PriceNow";
import { UNREAD } from "../money";

describe("a price written at the till", () => {
  afterEach(cleanup);

  it("is above zero, with Arabic digits too", () => {
    const onPrice = vi.fn();
    render(<PriceNow name="شاي" onPrice={onPrice} onClose={vi.fn()} />);
    const price = screen.getByRole("textbox", { name: "سعر «شاي»" });
    const add = screen.getByRole("button", { name: "ضيفه للفاتورة" });
    for (const [typed, why] of [["", "أكبر من صفر"], ["0", "أكبر من صفر"], ["0.004", UNREAD], ["abc", UNREAD], ["-5", UNREAD]]) {
      fireEvent.change(price, { target: { value: typed } });
      fireEvent.click(add);
      expect(screen.getByRole("alert").textContent).toContain(why);
    }
    expect(onPrice).not.toHaveBeenCalled();
    fireEvent.change(price, { target: { value: "٣٠٫٥" } });
    fireEvent.click(add);
    expect(onPrice).toHaveBeenCalledWith("30.5");
  });
});
