// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const get = vi.hoisted(() => vi.fn());
const samples = vi.hoisted(() => ({ records: {} as Record<string, string[]> }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get } }));
vi.mock("@app/lib/samples", () => ({ useSampleData: () => samples }));
vi.mock("@app/lib/tenant", () => ({ useTenantNav: () => ({ tenantTo: (p: string) => `/c/shop${p}` }) }));

import { useI18nStore } from "@/i18n";
import { Answer, Ready, Workshop } from "./widgets";

afterEach(() => { cleanup(); vi.clearAllMocks(); });

const open = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><Ready /><Answer /><Workshop /></MemoryRouter>
  </QueryClientProvider>);

// Each is a card, and a row of one card on a phone: jsdom has both, the page's width shows one.
it("each card says how many and opens the list on them, asking once for the three", async () => {
  get.mockResolvedValue({ ready: 4, answer: 0, workshop: 11 });
  open();
  expect(await screen.findAllByText("4")).toHaveLength(2);
  expect(screen.getAllByText("11")).toHaveLength(2);
  const links = screen.getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")]);
  expect(links).toEqual([["أجهزة جاهزة للاستلام4", "/c/shop/repairs?now=ready"], ["اعرضها ←", "/c/shop/repairs?now=ready"],
    ["أجهزة في الورشة11", "/c/shop/repairs?now=workshop"], ["اعرضها ←", "/c/shop/repairs?now=workshop"]]);
  expect(screen.getByText("مفيش سعر مستني رد.")).toBeTruthy(); // nothing to open
  expect(get).toHaveBeenCalledTimes(1);
});

it("speaks the reader's language on the home, where no ticket page was opened before", async () => {
  get.mockResolvedValue({ ready: 1, answer: 0, workshop: 2 });
  useI18nStore.setState({ locale: "en" });
  open();
  expect(await screen.findAllByText("Devices in the workshop")).toHaveLength(2);
  expect(await screen.findByText("No price is waiting for an answer.")).toBeTruthy();
  expect(screen.getAllByText("Show them →")).toHaveLength(2);
  act(() => useI18nStore.setState({ locale: "ar" }));
});

it("a card that counts sample tickets says so, and an empty one doesn't", async () => {
  samples.records = { repair_tickets: ["t1"] };
  get.mockResolvedValue({ ready: 1, answer: 0, workshop: 2 });
  open();
  await screen.findAllByText("2");
  expect(screen.getAllByText("تجريبي")).toHaveLength(4); // two cards, each also a row on a phone
  samples.records = {};
});

it("a count that didn't come is not a zero", async () => {
  get.mockRejectedValue(new Error("x"));
  open();
  expect(await screen.findAllByText("تعذر التحميل")).toHaveLength(6);
  expect(screen.queryByText("0")).toBeNull();
});
