// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ get: vi.fn(), addZone: vi.fn(), updateZone: vi.fn(), deleteZone: vi.fn(), orderZones: vi.fn(), country: vi.fn() }));
vi.mock("@app/platform/site/simple/deliveryModel", async (original) => ({ ...(await original<object>()), createDeliveryClient: () => state }));
vi.mock("@app/lib/currency", async (original) => ({ ...(await original<object>()), useCurrency: () => "ج.م" }));

import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import Zones from "./Zones";

const zone = (id: string, name: string, more = {}) => ({ id, name, name_en: null, fee: "50.00", free_above: null, active: true, position: 1, days_min: null, days_max: null, region: null, ...more });
const EGYPT = { code: "eg", regions_label: { ar: "المحافظة", en: "Governorate" },
  regions: [{ id: "EG-C", ar: "القاهرة", en: "Cairo" }, { id: "EG-SUZ", ar: "السويس", en: "Suez" }] };
const SUEZ = zone("z1", "السويس", { name_en: "Suez", free_above: "1000.00", days_min: 1, days_max: 2 });

const show = (zones: object[], country: object | Error = EGYPT, broken = false) => {
  state.get.mockResolvedValue({ zones, pickup: { enabled: false } });
  if (broken) state.get.mockRejectedValueOnce(new Error("x"));
  if (country instanceof Error) state.country.mockRejectedValue(country); else state.country.mockResolvedValue(country);
  for (const write of [state.addZone, state.updateZone, state.deleteZone, state.orderZones]) write.mockResolvedValue({ zones, pickup: { enabled: false } });
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ToastProvider><Zones /></ToastProvider>
    </QueryClientProvider>,
  );
};
const open = async (name: RegExp) => { fireEvent.click(await screen.findByRole("button", { name })); return within(await screen.findByRole("dialog")); };
const type = (form: ReturnType<typeof within>, label: string, value: string) => fireEvent.change(form.getByLabelText(label), { target: { value } });

afterEach(() => { cleanup(); vi.resetAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("the delivery areas", () => {
  it("say what each costs, how long it takes and which are off", async () => {
    show([SUEZ, zone("z2", "القاهرة", { fee: "0.00", days_min: 0, days_max: 0 }), zone("z3", "الغردقة", { active: false, days_min: 5, days_max: 5 })]);
    const suez = (await screen.findByRole("button", { name: /السويس/ })).textContent!;
    expect(suez).toContain("بيوصل في \u20661–2\u2069 أيام · مجاني من 1,000 ج.م");
    expect(suez).toContain("50 ج.م");
    expect(screen.getByRole("button", { name: /القاهرة/ }).textContent).toBe("القاهرةبيوصل في نفس اليوممجاني");
    expect(screen.getByRole("button", { name: /الغردقة/ }).textContent).toContain("مقفولة، مابتظهرش للعميل");
  });

  it("say what happens with none, and one is added by its governorate", async () => {
    show([]);
    expect(await screen.findByText("لسه مفيش مناطق. من غيرها العميل بيطلب، وبتتفقوا على التوصيل بعدها.")).toBeTruthy();
    const form = await open(/ضيف منطقة/);
    fireEvent.change(await form.findByLabelText("المحافظة"), { target: { value: "EG-SUZ" } });
    expect((form.getByLabelText("اسم المنطقة") as HTMLInputElement).value).toBe("السويس");
    fireEvent.click(form.getByRole("button", { name: "احفظ" }));
    expect(form.getByRole("alert").textContent).toBe("اكتب مصاريف التوصيل، أو 0 لو التوصيل مجاني.");
    expect(state.addZone).not.toHaveBeenCalled();
    type(form, "مصاريف التوصيل", "50");
    fireEvent.click(form.getByRole("button", { name: "احفظ" }));
    await waitFor(() => expect(state.addZone).toHaveBeenCalledWith(expect.objectContaining({ region: "EG-SUZ", name: "السويس", name_en: "Suez", fee: "50" })));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("keep the name the shop wrote when another governorate is picked, and offer none where there is no list", async () => {
    show([zone("z1", "وسط البلد", { region: "EG-C" })]);
    const form = await open(/وسط البلد/);
    fireEvent.change(await form.findByLabelText("المحافظة"), { target: { value: "EG-SUZ" } });
    expect((form.getByLabelText("اسم المنطقة") as HTMLInputElement).value).toBe("وسط البلد");
    cleanup();
    show([], new Error("offline"));
    expect((await open(/ضيف منطقة/)).queryByLabelText("المحافظة")).toBeNull();
  });

  it("move in the customers' list, and stay open for the next step", async () => {
    show([SUEZ, zone("z2", "القاهرة"), zone("z3", "الغردقة")]);
    const form = await open(/القاهرة/);
    expect(form.getByText("2 من 3")).toBeTruthy();
    fireEvent.click(form.getByRole("button", { name: "لفوق" }));
    await waitFor(() => expect(state.orderZones).toHaveBeenCalledWith(["z2", "z1", "z3"]));
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("are deleted at the second press, after saying what stays", async () => {
    show([SUEZ]);
    const form = await open(/السويس/);
    fireEvent.click(form.getByRole("button", { name: "امسحها" }));
    expect(form.getByRole("status").textContent).toBe("الطلبات اللي اتعملت عليها بتفضل زي ما هي.");
    expect(state.deleteZone).not.toHaveBeenCalled();
    fireEvent.click(form.getByRole("button", { name: "أيوه، امسحها" }));
    await waitFor(() => expect(state.deleteZone).toHaveBeenCalledWith("z1"));
  });

  it("keep what was typed when the shop is refused, and say why", async () => {
    show([SUEZ]);
    state.updateZone.mockRejectedValue(new Error("فيه منطقة بنفس الاسم «القاهرة»."));
    const form = await open(/السويس/);
    type(form, "اسم المنطقة", "القاهرة");
    fireEvent.click(form.getByRole("button", { name: "احفظ" }));
    expect((await form.findByRole("alert")).textContent).toBe("فيه منطقة بنفس الاسم «القاهرة».");
    expect((form.getByLabelText("اسم المنطقة") as HTMLInputElement).value).toBe("القاهرة");
  });

  it("are in English, with what is wrong said in English", async () => {
    useI18nStore.setState({ locale: "en" });
    show([SUEZ]);
    expect((await screen.findByRole("button", { name: /Suez/ })).textContent).toContain("Arrives in \u20661–2\u2069 days · free from");
    const form = await open(/Suez/);
    expect(await form.findByLabelText("Governorate")).toBeTruthy();
    type(form, "Delivery fee", "fifty"); // said once, under its box, and nothing is sent
    fireEvent.click(form.getByRole("button", { name: "Save" }));
    expect(form.getAllByRole("alert").map((a) => a.textContent)).toEqual(["Write it in digits, for example 33.50."]);
    expect([document.activeElement, state.updateZone.mock.calls.length]).toEqual([form.getByLabelText("Delivery fee"), 0]);
  });

  it("say so when they can't load, with a way to try again", async () => {
    show([SUEZ], EGYPT, true);
    fireEvent.click(await screen.findByRole("button", { name: /حاول|جرّب|retry/i }));
    expect(await screen.findByRole("button", { name: /السويس/ })).toBeTruthy();
  });
});
