// @vitest-environment jsdom
// The themes on the modules page: in English nothing is left in Arabic, and a theme says what it looks like.
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const h = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", () => ({ api: { get: h.get }, ApiError: class extends Error {} }));
vi.mock("@/stores/auth", () => ({ useAuth: (sel: any) => sel({ can: () => true, tenant: null, setTenant: vi.fn() }) }));

import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";
import { ThemesSection } from "./ThemesSection";

type Theme = { id: string; name: string; name_en: string; description: string };
const FILES = import.meta.glob<Theme>("../../../../../../core/backend/app/themes/*/theme.json", { eager: true, import: "default" });
const THEMES = Object.values(FILES);
const swatches = ["#651e2c", "#faf6f0", "#2f1419", "#ccaa99", "#ffffff"];

function mount(locale: "ar" | "en") {
  useI18nStore.setState({ locale });
  h.get.mockImplementation((path: string) => Promise.resolve(
    path === "/themes" ? { current: "mizan", items: THEMES.map((t) => ({ ...t, version: "1.0.0", source: "mizan", developer: null, activity: null, current: t.id === "mizan", swatches, fonts: { body: "Tajawal" } })) }
    : path === "/themes/palettes" ? { items: [...THEMES.map((t) => t.id), "azure"].map((id) => ({ id, swatches })), families: ["Tajawal"] }
    : path === "/themes/profiles" ? { items: [] } : { id: "mizan", palette: "", fonts: {} }));
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ThemesSection /></QueryClientProvider>);
}
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

it("is all in English for an English reader, every theme of Mizan with it", async () => {
  expect(THEMES.length).toBeGreaterThan(15);
  const { container } = mount("en");
  await screen.findByRole("button", { name: "Azure" }, { timeout: 15000 });
  expect(arabicShown(container)).toEqual([]);
  expect(screen.getByRole("button", { name: "Grape" })).toBeTruthy();
});

it("names the colours in Arabic, and says nothing about what they were made from", async () => {
  const { container } = mount("ar");
  await screen.findByRole("button", { name: "لازوردي" }, { timeout: 15000 });
  expect(screen.getByRole("button", { name: "عنبي" })).toBeTruthy();
  expect(container.innerHTML).not.toMatch(/MIT|Open Color|grape/);
});
