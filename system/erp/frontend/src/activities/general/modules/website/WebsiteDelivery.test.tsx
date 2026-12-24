// @vitest-environment jsdom
// Website tab «التوصيل» (ADR-020 P2-D4): the zones table, adding and editing a zone, and pickup.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const state = vi.hoisted(() => ({ get: vi.fn(), addZone: vi.fn(), updateZone: vi.fn(), deleteZone: vi.fn(), orderZones: vi.fn(), putPickup: vi.fn() }));
vi.mock("@app/platform/site/simple/deliveryModel", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@app/platform/site/simple/deliveryModel")>()),
  createDeliveryClient: () => state,
}));

import WebsiteDelivery from "./WebsiteDelivery";
import { deliveryLine, money } from "./WebsiteOrders";
import { setUILang } from "@app/platform/site/studio/uiStrings";

const SUEZ = { id: "z1", name: "السويس", name_en: "Suez", fee: "50.00", free_above: null, active: true, position: 1 };
const NONE = { zones: [], pickup: { enabled: false, address: null, address_en: null } };
afterEach(() => { cleanup(); vi.clearAllMocks(); setUILang("en"); });

describe("Website tab delivery", () => {
  it("adds a zone and shows it with its fee", async () => {
    setUILang("ar");
    state.get.mockResolvedValue(NONE);
    state.addZone.mockResolvedValue({ ...NONE, zones: [SUEZ] });
    render(<WebsiteDelivery apiBase="/api" />);
    const section = await screen.findByRole("region", { name: "التوصيل" });
    expect(within(section).getByText("التوصيل مش متظبط: الطلبات بتتسجل من غير مصاريف توصيل.")).toBeTruthy();
    fireEvent.click(within(section).getByRole("button", { name: /منطقة توصيل/ }));
    fireEvent.change(within(section).getByLabelText("اسم المنطقة"), { target: { value: "السويس" } });
    fireEvent.change(within(section).getByLabelText("مصاريف التوصيل (ج.م)"), { target: { value: "50" } });
    fireEvent.click(within(section).getByRole("button", { name: "حفظ المنطقة" }));
    await waitFor(() => expect(state.addZone).toHaveBeenCalledWith({ name: "السويس", name_en: "", fee: "50", free_above: "", active: true, days_min: "", days_max: "" }));
    expect(await within(section).findByText("50 ج.م")).toBeTruthy();
  });

  it("turns pickup on with the shop's address", async () => {
    setUILang("ar");
    state.get.mockResolvedValue({ ...NONE, zones: [SUEZ] });
    state.putPickup.mockImplementation(async (p) => ({ zones: [SUEZ], pickup: p }));
    render(<WebsiteDelivery apiBase="/api" />);
    const section = await screen.findByRole("region", { name: "التوصيل" });
    fireEvent.click(within(section).getByLabelText(/العميل يقدر يستلم من المحل/));
    const save = within(section).getByRole("button", { name: "حفظ الاستلام" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(within(section).getByLabelText("عنوان المحل"), { target: { value: "شارع الجيش" } });
    fireEvent.click(save);
    await waitFor(() => expect(state.putPickup).toHaveBeenCalledWith({ enabled: true, address: "شارع الجيش", address_en: null }));
  });

  it("an order says its zone and fee in the orders list", () => {
    expect(deliveryLine({ delivery_type: "delivery", zone_name: "السويس", delivery_fee: 50 })).toBe(`توصيل لـ «السويس»: ${money(50)}`);
    expect(deliveryLine({ delivery_type: "pickup", zone_name: null, delivery_fee: 0 })).toBe("استلام من المحل");
    expect(deliveryLine({ delivery_type: "delivery", zone_name: null, delivery_fee: 0 })).toBe("");
  });
});
