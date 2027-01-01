// @vitest-environment jsdom
// What a part that is off left: said only when there is some, and deleted only once its word is typed.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), download: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: h.get, post: h.post } }));
vi.mock("@app/lib/documents", async (original) => ({ ...(await original<object>()), downloadFile: h.download }));

import "@app/components/shellStrings"; // the shell's words come first, as in the app: its «مسح» is "Clear"
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import Left, { type LeftData } from "./Left";

configure({ asyncUtilTimeout: 10_000 });
const CLINIC: LeftData = { id: "l1", module: "clinic", name: "العيادة", name_en: "Clinic", deleted: false,
  records: [{ name: "المرضى", name_en: "Patients", many: 1240 }, { name: "الزيارات", name_en: "Visits", many: 3 }] };
const TABLES: LeftData = { id: "l2", module: "restaurant", name: "المطعم", name_en: "Restaurant", deleted: false,
  records: [{ name: "الترابيزات", name_en: "Tables", many: 12 }] };
const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider><Left /></ToastProvider></QueryClientProvider>);
const submit = (within_: HTMLElement) => within(within_).getByRole("button", { name: "امسح" }) as HTMLButtonElement;

beforeEach(() => { h.download.mockResolvedValue(undefined); });
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

const FILES = { ar: "الصور والأشعة مش في النسخة. نزّلها الأول لو محتاجها.", en: "Images and scans aren't in the copy. Download them first if you need them." };

describe("what a closed part left", () => {
  it("isn't there when nothing was left", async () => {
    h.get.mockResolvedValue([]);
    mount();
    await waitFor(() => expect(h.get).toHaveBeenCalled());
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("is deleted after its word is typed, and leaves a copy to download", async () => {
    h.get.mockResolvedValue([CLINIC]);
    h.post.mockResolvedValue([{ ...CLINIC, deleted: true }]);
    mount();
    expect(await screen.findByText("«العيادة» مقفول، واللي اتسجّل فيه لسه موجود.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "امسحها…" }));
    const dialog = await screen.findByRole("dialog");
    expect(submit(dialog).disabled).toBe(true);
    expect([...dialog.querySelectorAll("dl > div")].map((r) => r.textContent), "how many go, by kind").toEqual(["المرضى1,240", "الزيارات3"]);
    expect(within(dialog).queryByText(FILES.ar), "it has no files").toBeNull();
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: " مسح " } });
    fireEvent.click(submit(dialog));
    await waitFor(() => expect(h.post).toHaveBeenCalledWith("/modules/left/clinic/delete", { confirm: " مسح " }));
    fireEvent.click(await screen.findByRole("button", { name: "نزّل نسخة منها: «العيادة»" }));
    expect(h.download).toHaveBeenCalledWith("/modules/left/l1/copy", undefined, "clinic-data.json.gz");
    expect(screen.queryByRole("button", { name: "امسحها…" })).toBeNull();
  });

  it("asks which when there are several, and keeps the reason of a refusal in sight", async () => {
    h.get.mockResolvedValue([{ ...CLINIC, not_in_the_copy: FILES }, TABLES]);
    h.post.mockRejectedValue(new Error("مفيش بيانات تتمسح"));
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "امسحها…" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByRole("textbox"), { target: { value: "مسح" } });
    expect(submit(dialog).disabled, "none is chosen").toBe(true);
    expect(dialog.querySelector("dl"), "nothing is counted before one is chosen").toBeNull();
    fireEvent.click(within(dialog).getByRole("radio", { name: "العيادة" }));
    expect(within(dialog).getByText(FILES.ar), "its files aren't in the copy").toBeTruthy();
    fireEvent.click(within(dialog).getByRole("radio", { name: "المطعم" }));
    expect(dialog.querySelector("dl")!.textContent).toBe("الترابيزات12");
    fireEvent.click(submit(dialog));
    expect(await within(dialog).findByText("مفيش بيانات تتمسح")).toBeTruthy();
    expect(h.post).toHaveBeenCalledWith("/modules/left/restaurant/delete", { confirm: "مسح" });
  });

  it("asks an English reader for the English word, and takes it", async () => {
    useI18nStore.setState({ locale: "en" });
    h.get.mockResolvedValue([CLINIC]);
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Delete it…" }));
    const dialog = await screen.findByRole("dialog");
    const box = within(dialog).getByRole("textbox"), word = box.closest("label")!.querySelector("strong")!.textContent;
    fireEvent.change(box, { target: { value: word } });
    expect(within(dialog).getByRole<HTMLButtonElement>("button", { name: "Delete" }).disabled, `it asks for “${word}”`).toBe(false);
  });
});
