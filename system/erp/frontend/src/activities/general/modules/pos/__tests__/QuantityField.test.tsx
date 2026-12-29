// @vitest-environment jsdom
// «1,500» of what is sold in fractions was 1500 kilos where the cashier meant a kilo and a half (28 Dec 2026).
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MissedCodes } from "../components/MissedCodes";
import { QuantityField } from "../components/QuantityField";

const toast = vi.fn();
vi.mock("@/components/ui", async (original) => ({ ...(await original<typeof import("@/components/ui")>()), useToast: () => ({ toast }) }));
vi.mock("@/lib/sound", () => ({ sound: { error: vi.fn() } }));
afterEach(() => { cleanup(); toast.mockReset(); });

function show(fractions = true) {
  const onSet = vi.fn(), onDone = vi.fn();
  render(<QuantityField id="p1" name="جبنة" unit="كجم" value="1" fractions={fractions} onSet={onSet} onDone={onDone} />);
  return { onSet, onDone, box: screen.getByLabelText("كمية جبنة") as HTMLInputElement };
}
const type = (box: HTMLInputElement, value: string) => { fireEvent.focus(box); fireEvent.change(box, { target: { value } }); };

describe("a quantity that reads two ways", () => {
  it.each([["1.5 كجم", "1.5"], ["1500 كجم", "1500"]])("asks, and «%s» answers with a tap", (name, qty) => {
    const { onSet, onDone, box } = show();
    type(box, "1,500");
    fireEvent.keyDown(box, { key: "Enter" });
    expect(screen.getByRole("alert").textContent).toBe("تقصد كام؟");
    expect(onSet).not.toHaveBeenCalled();
    expect(onDone).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name }));
    expect(onSet).toHaveBeenCalledExactlyOnceWith(qty);
    expect(onDone).toHaveBeenCalled();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(toast).not.toHaveBeenCalled();
  });
  it("stays when the box is left, and holds the sale until it is answered", () => {
    const { onSet, box } = show();
    type(box, "1,500");
    fireEvent.blur(box);
    expect(box.value).toBe("1,500");
    expect(box.getAttribute("aria-invalid")).toBe("true"); // what the till looks for before it pays
    type(box, "1.5");
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.blur(box);
    expect(onSet).toHaveBeenCalledExactlyOnceWith("1.5");
  });
  it("gives it up with Escape, and doesn't ask about pieces", () => {
    const { onSet, box } = show();
    type(box, "1,500");
    fireEvent.keyDown(box, { key: "Enter" });
    fireEvent.keyDown(box, { key: "Escape" });
    expect(box.value).toBe("1");
    expect(onSet).not.toHaveBeenCalled();
    cleanup();
    const pieces = show(false);
    type(pieces.box, "1,500");
    fireEvent.keyDown(pieces.box, { key: "Enter" });
    expect(pieces.onSet).toHaveBeenCalledExactlyOnceWith("1500");
  });
  it("asks the same of a quantity typed before the code", () => {
    const onPick = vi.fn();
    render(<MissedCodes codes={[{ code: "6221", why: "two", of: { typed: "1,500", name: "جبنة", unit: "كجم" } }]} onSeen={vi.fn()} onPick={onPick} />);
    expect(screen.getByText("«جبنة» لسه ما اتضافش. كتبت 1,500.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "1.5 كجم" }));
    expect(onPick).toHaveBeenCalledExactlyOnceWith("6221", "1.5");
  });
});
