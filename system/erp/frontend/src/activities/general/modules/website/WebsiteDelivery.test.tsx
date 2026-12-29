// @vitest-environment jsdom
// Website tab «التوصيل» (ADR-020 P2-D4): the zones table, adding and editing a zone, and pickup.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { renderWithQuery } from "@app/testing/renderWithQuery";

const state = vi.hoisted(() => ({ get: vi.fn(), addZone: vi.fn(), updateZone: vi.fn(), deleteZone: vi.fn(), orderZones: vi.fn(), putPickup: vi.fn(), country: vi.fn() }));
vi.mock("@app/platform/site/simple/deliveryModel", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@app/platform/site/simple/deliveryModel")>()),
  createDeliveryClient: () => state,
}));

import WebsiteDelivery from "./WebsiteDelivery";
import { deliveryLine } from "./WebsiteOrders";
import { setUILang } from "@app/platform/site/studio/uiStrings";

const SUEZ = { id: "z1", name: "السويس", name_en: "Suez", fee: "50.00", free_above: null, active: true, position: 1 };
const NONE = { zones: [], pickup: { enabled: false, address: null, address_en: null } };
// The workspace's country profile (E1-03): the governorates a zone can be.
const EGYPT = { code: "eg", regions_label: { ar: "المحافظة", en: "Governorate" },
  regions: [{ id: "EG-C", ar: "القاهرة", en: "Cairo" }, { id: "EG-SUZ", ar: "السويس", en: "Suez" }] };
afterEach(() => { cleanup(); vi.clearAllMocks(); setUILang("en"); });

/** The screen once its areas have loaded. */
const loaded = async () => (await screen.findByRole("group", { name: "الاستلام من المحل" })).closest("section")!;

describe("Website tab delivery", () => {
  it("adds a zone and shows it with its fee", async () => {
    setUILang("ar");
    state.get.mockResolvedValue(NONE);
    state.country.mockResolvedValue(EGYPT);
    state.addZone.mockResolvedValue({ ...NONE, zones: [SUEZ] });
    renderWithQuery(<WebsiteDelivery apiBase="/api" />);
    const section = await loaded();
    expect(within(section).getByText("التوصيل مش متظبط: الموقع بيقول للعميل إنكم هتتفقوا معاه على التوصيل.")).toBeTruthy();
    fireEvent.click(within(section).getByRole("button", { name: /منطقة توصيل/ }));
    fireEvent.change(within(section).getByLabelText("اسم المنطقة"), { target: { value: "السويس" } });
    fireEvent.change(within(section).getByLabelText("مصاريف التوصيل (ج.م)"), { target: { value: "50" } });
    fireEvent.click(within(section).getByRole("button", { name: "حفظ المنطقة" }));
    await waitFor(() => expect(state.addZone).toHaveBeenCalledWith({ name: "السويس", name_en: "", fee: "50", free_above: "", active: true, days_min: "", days_max: "", region: "" }));
    expect((await within(section).findAllByText("50 ج.م")).length).toBe(2); // in its column, and under the name on a phone
  });

  it("says an amount can't be read once, under its box", async () => {
    setUILang("ar");
    state.get.mockResolvedValue(NONE);
    state.country.mockResolvedValue(EGYPT);
    renderWithQuery(<WebsiteDelivery apiBase="/api" />);
    const section = await loaded();
    fireEvent.click(within(section).getByRole("button", { name: /منطقة توصيل/ }));
    fireEvent.change(within(section).getByLabelText("اسم المنطقة"), { target: { value: "السويس" } });
    fireEvent.change(within(section).getByLabelText("مصاريف التوصيل (ج.م)"), { target: { value: "33x" } });
    expect(within(section).getAllByRole("alert").map((a) => a.textContent)).toEqual(["اكتبه بالأرقام، 33.50 مثلًا."]);
    expect((within(section).getByRole("button", { name: "حفظ المنطقة" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("offers the country's governorates and a picked one names the zone", async () => {
    setUILang("ar");
    state.get.mockResolvedValue(NONE);
    state.country.mockResolvedValue(EGYPT);
    state.addZone.mockResolvedValue({ ...NONE, zones: [{ ...SUEZ, region: "EG-SUZ" }] });
    renderWithQuery(<WebsiteDelivery apiBase="/api" />);
    const section = await loaded();
    fireEvent.click(within(section).getByRole("button", { name: /منطقة توصيل/ }));
    const pick = await within(section).findByLabelText("المحافظة") as HTMLSelectElement;
    expect([...pick.options].map((o) => o.textContent)).toEqual(["منطقة من عندك", "القاهرة", "السويس"]);
    fireEvent.change(pick, { target: { value: "EG-SUZ" } });
    expect((within(section).getByLabelText("اسم المنطقة") as HTMLInputElement).value).toBe("السويس");
    expect((within(section).getByLabelText("الاسم بالإنجليزي (اختياري)") as HTMLInputElement).value).toBe("Suez");
    fireEvent.change(within(section).getByLabelText("مصاريف التوصيل (ج.م)"), { target: { value: "50" } });
    fireEvent.click(within(section).getByRole("button", { name: "حفظ المنطقة" }));
    await waitFor(() => expect(state.addZone).toHaveBeenCalledWith(expect.objectContaining({ region: "EG-SUZ", name: "السويس", name_en: "Suez" })));
    // The table says which governorate a zone is.
    expect(await within(section).findByText("محافظة السويس")).toBeTruthy();
  });

  it("a governorate never renames a zone the owner named (sf7 trial)", async () => {
    setUILang("ar");
    const INSIDE = { ...SUEZ, name: "داخل السويس", name_en: "Inside Suez" };
    state.get.mockResolvedValue({ ...NONE, zones: [INSIDE] });
    state.country.mockResolvedValue(EGYPT);
    state.updateZone.mockResolvedValue({ ...NONE, zones: [{ ...INSIDE, region: "EG-SUZ" }] });
    renderWithQuery(<WebsiteDelivery apiBase="/api" />);
    const section = await loaded();
    fireEvent.click(await within(section).findByRole("button", { name: /عدّل|تعديل/ }));
    const name = () => (within(section).getByLabelText("اسم المنطقة") as HTMLInputElement).value;
    const nameEn = () => (within(section).getByLabelText("الاسم بالإنجليزي (اختياري)") as HTMLInputElement).value;
    fireEvent.change(await within(section).findByLabelText("المحافظة"), { target: { value: "EG-SUZ" } });
    expect([name(), nameEn()]).toEqual(["داخل السويس", "Inside Suez"]);
    fireEvent.click(within(section).getByRole("button", { name: "حفظ المنطقة" }));
    await waitFor(() => expect(state.updateZone).toHaveBeenCalledWith("z1", expect.objectContaining({
      region: "EG-SUZ", name: "داخل السويس", name_en: "Inside Suez" })));
  });

  it("fills only the empty name, and follows a governorate it filled", async () => {
    setUILang("ar");
    state.get.mockResolvedValue(NONE);
    state.country.mockResolvedValue(EGYPT);
    renderWithQuery(<WebsiteDelivery apiBase="/api" />);
    const section = await loaded();
    fireEvent.click(within(section).getByRole("button", { name: /منطقة توصيل/ }));
    const pick = await within(section).findByLabelText("المحافظة");
    const name = within(section).getByLabelText("اسم المنطقة") as HTMLInputElement;
    const nameEn = within(section).getByLabelText("الاسم بالإنجليزي (اختياري)") as HTMLInputElement;
    // An English name of the owner's own stays; the empty Arabic one takes the governorate's.
    fireEvent.change(nameEn, { target: { value: "Suez downtown" } });
    fireEvent.change(pick, { target: { value: "EG-SUZ" } });
    expect([name.value, nameEn.value]).toEqual(["السويس", "Suez downtown"]);
    // The name the governorate gave follows the next governorate; the owner's own doesn't.
    fireEvent.change(pick, { target: { value: "EG-C" } });
    expect([name.value, nameEn.value]).toEqual(["القاهرة", "Suez downtown"]);
    // Back to an area of the owner's own: the names stay as they are.
    fireEvent.change(pick, { target: { value: "" } });
    expect([name.value, nameEn.value]).toEqual(["القاهرة", "Suez downtown"]);
  });

  it("works without the profile: the zone is the owner's own area", async () => {
    setUILang("ar");
    state.get.mockResolvedValue(NONE);
    state.country.mockRejectedValue(new Error("offline"));
    renderWithQuery(<WebsiteDelivery apiBase="/api" />);
    const section = await loaded();
    fireEvent.click(within(section).getByRole("button", { name: /منطقة توصيل/ }));
    expect(within(section).queryByLabelText("المحافظة")).toBeNull();
    expect(within(section).getByLabelText("اسم المنطقة")).toBeTruthy();
  });

  it("turns pickup on with the shop's address", async () => {
    setUILang("ar");
    state.get.mockResolvedValue({ ...NONE, zones: [SUEZ] });
    state.country.mockResolvedValue(EGYPT);
    state.putPickup.mockImplementation(async (p) => ({ zones: [SUEZ], pickup: p }));
    renderWithQuery(<WebsiteDelivery apiBase="/api" />);
    const section = await loaded();
    fireEvent.click(within(section).getByLabelText(/العميل يقدر يستلم من المحل/));
    const save = within(section).getByRole("button", { name: "حفظ الاستلام" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(within(section).getByLabelText("عنوان المحل"), { target: { value: "شارع الجيش" } });
    fireEvent.click(save);
    await waitFor(() => expect(state.putPickup).toHaveBeenCalledWith({ enabled: true, address: "شارع الجيش", address_en: null }));
  });

  it("an order says its zone and fee in the orders list", () => {
    setUILang("ar");
    expect(deliveryLine({ delivery_type: "delivery", zone_name: "السويس", delivery_fee: "50.00" })).toBe("توصيل لـ «\u2068السويس\u2069»: \u206850 ج.م\u2069");
    expect(deliveryLine({ delivery_type: "delivery", zone_name: "السويس", delivery_fee: "12.50" })).toBe("توصيل لـ «\u2068السويس\u2069»: \u206812.50 ج.م\u2069");
    expect(deliveryLine({ delivery_type: "delivery", zone_name: "السويس", delivery_fee: "0.00" })).toBe("توصيل لـ «\u2068السويس\u2069»: \u2068مجاني\u2069");
    expect(deliveryLine({ delivery_type: "pickup", zone_name: null, delivery_fee: "0.00" })).toBe("استلام من المحل");
    expect(deliveryLine({ delivery_type: "delivery", zone_name: null, delivery_fee: "0.00" })).toBe("التوصيل: اتفق عليه مع العميل");
  });

  it("an order says its zone and fee in English, by the zone's English name when it has one (E1-06b)", () => {
    setUILang("en");
    const suez = { delivery_type: "delivery", zone_name: "داخل السويس", zone_name_en: "Inside Suez" };
    expect(deliveryLine({ ...suez, delivery_fee: "50.00" })).toBe("Delivery to “\u2068Inside Suez\u2069”: \u206850 EGP\u2069");
    expect(deliveryLine({ ...suez, delivery_fee: "1250.50" })).toBe("Delivery to “\u2068Inside Suez\u2069”: \u20681,250.50 EGP\u2069");
    expect(deliveryLine({ ...suez, delivery_fee: "0.00" })).toBe("Delivery to “\u2068Inside Suez\u2069”: \u2068Free\u2069");
    expect(deliveryLine({ delivery_type: "pickup", zone_name: null, delivery_fee: "0.00" })).toBe("Pickup at the shop");
  });
});
