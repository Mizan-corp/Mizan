// @vitest-environment jsdom
// The command palette's quick actions follow the installed modules, not the sector's name (PLAN E1-08):
// a clinic's actions show where the clinic is installed, a shop's where there is no clinic or where the
// till is installed too.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  api: { get: vi.fn(async () => []), post: vi.fn(async () => ({})) },
}));
vi.mock("@/lib/sound", () => ({ sound: { click: vi.fn(), success: vi.fn(), error: vi.fn() } }));

import { useAuth } from "@/stores/auth";
import { useI18nStore } from "@/i18n";
import { api } from "@/lib/api";
import { useModulesStore } from "@app/stores/modules";
import { CommandPalette } from "./shell-parts";

const SALE = "New sales invoice";
const VISIT = "Book a new appointment";

function open(sector: string, activeModules: string[]) {
  useAuth.setState({ tenant: { id: "t1", name: "x", slug: "x", sector } as never });
  useModulesStore.setState({ activeModules });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><CommandPalette open onOpenChange={() => undefined} /></MemoryRouter>
    </QueryClientProvider>,
  );
  return { sale: !!screen.queryByText(SALE), visit: !!screen.queryByText(VISIT) };
}

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn();
  useI18nStore.setState({ locale: "en" });
});
afterEach(() => {
  cleanup();
  useI18nStore.setState({ locale: "ar" });
});

describe("the palette's quick actions", () => {
  it.each([
    ["a shop", "retail", ["core", "pos", "inventory"], { sale: true, visit: false }],
    ["a clinic", "healthcare", ["core", "healthcare_clinic", "inventory"], { sale: false, visit: true }],
    ["a developer's clinic activity", "acme_dental", ["core", "healthcare_clinic"], { sale: false, visit: true }],
    ["a clinic that sells at a till", "healthcare", ["core", "healthcare_clinic", "pos"], { sale: true, visit: true }],
    ["a medical workspace without the clinic", "healthcare", ["core", "pos"], { sale: true, visit: false }],
  ] as const)("%s", (_, sector, modules, shown) => {
    expect(open(sector, [...modules])).toEqual(shown);
  });
});

it.each([["ar", "الجرد"], ["en", "Stocktake"]] as const)("finds a screen that is only a tab, and in no menu (%s)", async (locale, name) => {
  useI18nStore.setState({ locale });
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path !== "/settings/screens") throw new Error("nothing else to find");
    return { home: "/", menu: [], dashboard: [], custom: false, shell: null, screens: [{ id: "inventory.stocktakes", path: "/inventory/stocktakes", label: "الجرد", label_en: "Stocktake", icon: "ListChecks", module: "inventory" }] };
  });
  open("retail", ["core", "inventory"]);
  fireEvent.change(screen.getByRole("textbox"), { target: { value: name } });
  expect(await screen.findByText(name)).toBeTruthy();
});
