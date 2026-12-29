// @vitest-environment jsdom
// The developers' modules on the modules page: in English nothing of ours is left in Arabic.
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const h = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", () => ({ api: { get: h.get }, ApiError: class extends Error {} }));
vi.mock("@/stores/auth", () => ({ useAuth: (sel: any) => sel({ can: () => true }) }));

import { useI18nStore } from "@/i18n";
import { arabicShown } from "@app/testing/arabicShown";
import { CommunityModules, PackageReview, type Summary } from "./CommunityModules";

const SUMMARY: Summary = {
  id: "acme.loyalty", name: "Loyalty", version: "1.0.0", developer: "Acme", description: "", permissions: [], installed_version: "0.9.0",
  entities: [{ id: "card", name: "Card", fields: 1 }], scopes: [{ id: "contacts.read", text: "قراءة العملاء", text_en: "Read customers", new: true }], sends_to: "https://acme.test",
};
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

it("lists, connects and removes a module in English", async () => {
  useI18nStore.setState({ locale: "en" });
  h.get.mockResolvedValue({ items: [{ id: SUMMARY.id, name: "Loyalty", version: "1.0.0", developer: "Acme", description: "", entities: SUMMARY.entities }] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><CommunityModules /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Remove Loyalty" }, { timeout: 15000 }));
  expect(await screen.findByText("Its screens go. Choose what happens to its records:")).toBeTruthy();
  expect(arabicShown(document.body)).toEqual([]);
});

it("says what a module has access to in English", () => {
  useI18nStore.setState({ locale: "en" });
  const { container } = render(<PackageReview summary={SUMMARY} agreed={false} onAgree={() => {}} />);
  expect(container.textContent).toContain("Read customers");
  expect(container.textContent).toContain("“Card” records (1 field)");
  expect(arabicShown(container)).toEqual([]);
});
