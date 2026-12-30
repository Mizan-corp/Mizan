// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: state.get } }));

import { useI18nStore } from "@/i18n";
import { RepairDevice, RepairStages } from "./Panels";

const show = (panel: React.ReactNode, records: object[]) => {
  state.get.mockResolvedValue({ records });
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{panel}</MemoryRouter></QueryClientProvider>);
};
afterEach(() => { cleanup(); vi.resetAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("the repairs page", () => {
  it("shows what a customer reads of a device's stages, and where they are changed", async () => {
    show(<RepairStages />, [{ record: "website_order", steps: [{ name: "جديد" }] }, { record: "repair_ticket", steps: [{ name: "اتسلّم", name_en: "Received" }, { name: "جاهز", name_en: "Ready" }] }]);
    expect((await screen.findAllByRole("listitem")).map((s) => s.textContent)).toEqual(["1اتسلّم", "2جاهز"]);
    expect(screen.getByRole("link", { name: "غيّر أسماء المراحل أو اخفي منها" }).getAttribute("href")).toBe("/settings/stages/repair_ticket");
  });

  it("names what a ticket asks about a device, without what is hidden", async () => {
    useI18nStore.setState({ locale: "en" });
    show(<RepairDevice />, [{ record: "repair_ticket", fields: [{ key: "a", label: "الماركة", label_en: "Brand" }, { key: "b", label: "الموديل", label_en: "Model" }, { key: "c", label: "لون", hidden: true }] }]);
    expect(await screen.findByText("Brand, Model")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Add a field or hide one" }).getAttribute("href")).toBe("/settings/fields/repair_ticket");
  });

  it("leads there with nothing to show, and says so when it can't load", async () => {
    show(<RepairDevice />, []);
    expect(await screen.findByRole("link", { name: "ضيف خانة أو اخفي واحدة" })).toBeTruthy();
    cleanup();
    state.get.mockRejectedValue(new Error("x"));
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><RepairStages /></MemoryRouter></QueryClientProvider>);
    expect((await screen.findByRole("alert")).textContent).toContain("المراحل ماتحمّلتش.");
  });
});
