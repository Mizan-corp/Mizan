// @vitest-environment jsdom
// A shop without a website used to have no menu entry for one, and /website sent it to the module
// centre. Now the page has the one switch (28 Dec 2026).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const post = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get: vi.fn(async () => ({ screens: [] })), post } }));
vi.mock("@/lib/sound", async (original) => ({ ...(await original<typeof import("@/lib/sound")>()), sound: { click: vi.fn(), success: vi.fn(), error: vi.fn() } }));

import { useI18nStore } from "@/i18n";
import { useAuth } from "@/stores/auth";
import { useModulesStore } from "@app/stores/modules";
import { Guard } from "@app/App";
import website from "./index";
import WebsiteOff from "./WebsiteOff";

function open(permissions: string[]) {
  useAuth.setState({ token: "t", user: { id: "u1", permissions }, tenant: { id: "t1", name: "x", slug: "x", sector: "retail" } } as never);
  useModulesStore.setState({ activeModules: ["core", "pos"], isLoaded: true });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><Guard perm="site.design" module="website" off={WebsiteOff}><p>pages</p></Guard></MemoryRouter>
    </QueryClientProvider>,
  );
}
beforeEach(() => { post.mockReset(); useI18nStore.setState({ locale: "ar" }); });
afterEach(cleanup);

it("is what /website shows while the module is off, and only /website", () => {
  expect(website.routes!.filter((r) => r.off).map((r) => r.path)).toEqual(["website"]);
});

it("switches the website on with one button, then opens it", async () => {
  post.mockResolvedValue({ detail: "", active_modules: ["core", "pos", "website"] });
  open(["settings", "site.design"]);
  expect(document.body.textContent).not.toMatch(/وحدة|الوحدات|تطبيقات/); // no module-centre talk
  fireEvent.click(screen.getByRole("button", { name: "شغّل الموقع" }));
  expect(await screen.findByText("pages")).toBeTruthy();
  expect(post).toHaveBeenCalledExactlyOnceWith("/modules/website/toggle", { enabled: true });
});

it("says so when it fails, and can be tried again", async () => {
  post.mockRejectedValue(new Error("offline"));
  open(["settings", "site.design"]);
  fireEvent.click(screen.getByRole("button", { name: "شغّل الموقع" }));
  expect((await screen.findByRole("alert")).textContent).toContain("مقدرناش نشغّل الموقع");
  await waitFor(() => expect((screen.getByRole("button", { name: "شغّل الموقع" }) as HTMLButtonElement).disabled).toBe(false));
});

it("has no button for someone who can't switch it on, and reads in English", () => {
  useI18nStore.setState({ locale: "en" });
  open(["site.design"]);
  expect(screen.queryByRole("button")).toBeNull();
  expect(document.body.textContent).toContain("Ask the shop's owner");
  expect(document.body.textContent).not.toMatch(/[\u0600-\u06FF]/);
});
