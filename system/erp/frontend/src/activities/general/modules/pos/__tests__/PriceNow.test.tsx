// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PriceNow } from "../components/PriceNow";
import { UNREAD } from "../money";

const asked = (product: object, more: { override?: boolean; mode?: "retail" | "wholesale" } = {}) => {
  const givePrice = vi.fn();
  render(<PriceNow till={{ priceNow: { product: { wholesale_price: "0", ...product } as never, qty: "1" }, setPriceNow: vi.fn(), givePrice, mode: "retail", override: false, ...more }} />);
  return givePrice;
};

describe("a price written at the till", () => {
  afterEach(cleanup);

  it("is above zero, with Arabic digits too", () => {
    const given = asked({ id: "p", name: "شاي", retail_price: "0" }, { override: true });
    const price = screen.getByRole("textbox", { name: "سعر «شاي»" });
    const add = screen.getByRole("button", { name: "ضيفه للفاتورة" });
    for (const [typed, why] of [["", "أكبر من صفر"], ["0", "أكبر من صفر"], ["0.004", UNREAD], ["abc", UNREAD], ["-5", UNREAD]]) {
      fireEvent.change(price, { target: { value: typed } });
      fireEvent.click(add);
      expect(screen.getByRole("alert").textContent).toContain(why);
    }
    expect(given).not.toHaveBeenCalled();
    fireEvent.change(price, { target: { value: "٣٠٫٥" } });
    fireEvent.click(add);
    expect(given).toHaveBeenCalledWith("30.5");
  });

  it("of a service that starts from its price has that in it, and goes below only for who may sell at another price", () => {
    const service = { id: "s", name: "تنضيف", retail_price: "80.00", price_from: true };
    const given = asked(service);
    const price = screen.getByRole<HTMLInputElement>("textbox", { name: "سعر «تنضيف»" });
    expect(price.value).toBe("80");
    fireEvent.change(price, { target: { value: "79" } });
    fireEvent.click(screen.getByRole("button", { name: "ضيفه للفاتورة" }));
    expect(screen.getByRole("alert").textContent).toContain("محتاج صلاحية");
    expect(given).not.toHaveBeenCalled();
    fireEvent.change(price, { target: { value: "120" } });
    fireEvent.click(screen.getByRole("button", { name: "ضيفه للفاتورة" }));
    expect(given).toHaveBeenCalledWith("120");
    cleanup();
    const lower = asked(service, { override: true });
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "60" } });
    fireEvent.click(screen.getByRole("button", { name: "ضيفه للفاتورة" }));
    expect(lower).toHaveBeenCalledWith("60");
  });
});
