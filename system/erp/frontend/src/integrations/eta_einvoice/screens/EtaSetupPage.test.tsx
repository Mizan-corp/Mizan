// @vitest-environment jsdom
// The e-receipt's set-up (ETA slice R1): six steps, each done or saying what it still needs. It never
// says anything is sent, and the client secret is typed in and never shown again.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { arabicShown } from "@app/testing/arabicShown";

const calls = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("@/lib/api")>()), api: calls }));

import { ApiError } from "@/lib/api";
import { useI18nStore } from "@/i18n";
import EtaSetupPage from "./EtaSetupPage";

const ADDRESS = { code: "7", governate: "Suez", region_city: "Arbaeen", street: "Army St", building_number: "17" };
const EMPTY = {
  environment: "preprod", sending: false, ready: false, tax_number: null,
  profile: { trade_name: null, activity_code: null, start_date: null },
  branches: [{ id: "b1", name: "Main", sells: true, registered: null }, { id: "b2", name: "Store", sells: false, registered: null }],
  tills: [] as object[], codes: { products: 120, without: 37, units: 1, delivery: false },
  connection: { state: "none", client_id_end: null, expires_on: null, days_left: null, saved_at: null } as object,
  steps: [
    { id: "tax_number", done: false, missing: [] }, { id: "profile", done: false, missing: ["trade_name", "activity_code", "start_date"] },
    { id: "branches", done: false, missing: ["b1"] }, { id: "codes", done: false, missing: [] }, { id: "tills", done: false, missing: ["b1"] }, { id: "connection", done: false, missing: [] },
  ],
};
const FULL = {
  ...EMPTY, ready: true, codes: { products: 120, without: 0, units: 0, delivery: false }, tax_number: "987-654-321",
  profile: { trade_name: "Nour Computers", activity_code: "4741", start_date: "2099-01-01" },
  branches: [{ ...EMPTY.branches[0], registered: ADDRESS }, EMPTY.branches[1]],
  tills: [{ id: "t1", warehouse_id: "b1", name: "Counter", serial: "SN-1", active: true }],
  connection: { state: "saved", client_id_end: "77aa", expires_on: "2099-01-31", days_left: 400, saved_at: "2026-12-28T10:00:00Z" },
  steps: EMPTY.steps.map((s) => ({ ...s, done: true, missing: [] })),
};

function mount(data: object | Error = EMPTY, locale: "ar" | "en" = "en") {
  useI18nStore.setState({ locale });
  document.documentElement.lang = locale;
  calls.get.mockImplementation(() => (data instanceof Error ? Promise.reject(data) : Promise.resolve(data)));
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><EtaSetupPage /></MemoryRouter></QueryClientProvider>);
}
const step = (name: string) => within(screen.getByRole("region", { name }));
const type = (box: ReturnType<typeof within>, label: string, value: string) => fireEvent.change(box.getByLabelText(label), { target: { value } });

beforeEach(() => { for (const m of ["put", "post", "del"] as const) calls[m].mockResolvedValue(FULL); });
afterEach(() => { cleanup(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

describe("the e-receipt's set-up", () => {
  it("says how far the shop is, and that nothing is sent", async () => {
    mount();
    expect(await screen.findByText("0 of 6 steps done")).toBeTruthy();
    expect(screen.getByText(/Mizan doesn't send anything to the tax authority yet/)).toBeTruthy();
    expect(step("Tax number").getByText("Not written yet")).toBeTruthy();
    expect(step("Tax number").getByRole("link", { name: "Tax and currency" }).getAttribute("href")).toContain("/settings/tax");
    expect(step("Item codes").getByText("37 of 120 products have no code yet. Some units still need matching with the tax authority's.")).toBeTruthy();
    expect(step("Item codes").getByRole("link", { name: "Open the item codes" }).getAttribute("href")).toContain("/eta/codes");
    expect(step("Branches").getByText("Store")).toBeTruthy();
    expect(step("Branches").getByText("No sales from this store so far, so it doesn't need registering.")).toBeTruthy();
  });

  it("still says nothing is sent when every step is done", async () => {
    mount(FULL);
    expect(await screen.findByText("6 of 6 steps done")).toBeTruthy();
    expect(screen.getByText(/Mizan doesn't send anything to the tax authority yet/)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/(are|is) (now )?(being )?sent|approved by/i);
  });

  it("saves the shop's details, only what changed", async () => {
    mount({ ...EMPTY, profile: { ...FULL.profile, activity_code: null } });
    await screen.findByText("0 of 6 steps done");
    const box = step("Shop details");
    expect((box.getByRole("button", { name: "Save" }) as HTMLButtonElement).disabled).toBe(true);
    type(box, "Activity code", "4741");
    fireEvent.click(box.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.put).toHaveBeenCalledWith("/eta/profile?lang=en", { activity_code: "4741" }));
    expect(await screen.findByText("6 of 6 steps done")).toBeTruthy();
  });

  it("registers a branch, then shows its code and address", async () => {
    mount();
    await screen.findByText("0 of 6 steps done");
    const box = step("Branches");
    fireEvent.click(box.getByRole("button", { name: "Add details for Main" }));
    for (const [label, value] of [["Branch code", "7"], ["Governorate", "Suez"], ["City or district", "Arbaeen"], ["Street", "Army St"], ["Building number", "17"]]) type(box, label, value);
    fireEvent.click(box.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.put).toHaveBeenCalledWith("/eta/branches/b1?lang=en", ADDRESS));
    expect(await box.findByText("17 Army St, Arbaeen, Suez")).toBeTruthy();
    expect(box.getByRole("button", { name: "Edit details for Main" })).toBeTruthy();
  });

  it("adds a till, marks it active, and asks before removing it", async () => {
    mount({ ...FULL, tills: [{ ...FULL.tills[0], active: false }] });
    await screen.findByText("6 of 6 steps done");
    const box = step("Points of sale");
    type(box, "Name", "Second");
    type(box, "Serial number", "SN-2");
    fireEvent.click(box.getByRole("button", { name: "Add" }));
    await waitFor(() => expect(calls.post).toHaveBeenCalledWith("/eta/tills?lang=en", { warehouse_id: "b1", name: "Second", serial: "SN-2" }));
    fireEvent.click(await box.findByRole("switch", { name: "Counter is active on the tax authority's site" }));
    await waitFor(() => expect(calls.put).toHaveBeenCalledWith("/eta/tills/t1?lang=en", expect.objectContaining({ active: expect.any(Boolean) })));
    fireEvent.click(box.getByRole("button", { name: "Remove Counter" }));
    expect(calls.del).not.toHaveBeenCalled();
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(calls.del).toHaveBeenCalledWith("/eta/tills/t1?lang=en"));
  });

  it("takes the connection, hides the secret and forgets it once saved", async () => {
    mount();
    await screen.findByText("0 of 6 steps done");
    const box = step("Connection details");
    expect(box.getByLabelText("Client Secret").getAttribute("type")).toBe("password");
    type(box, "Client ID", "id-77aa");
    type(box, "Client Secret", "s3cret");
    type(box, "End date", "2099-01-31");
    fireEvent.click(box.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.put).toHaveBeenCalledWith("/eta/connection?lang=en", { client_id: "id-77aa", client_secret: "s3cret", expires_on: "2099-01-31" }));
    expect(await box.findByText(/Saved, encrypted/)).toBeTruthy();
    expect(box.getByText(/77aa/).closest("p")?.textContent).toMatch(/Client ID ending in 77aa · Ends on .*31 Jan 2099/);
    expect(box.queryByLabelText("Client Secret")).toBeNull();
    fireEvent.click(box.getByRole("button", { name: "Replace" }));
    expect((box.getByLabelText("Client Secret") as HTMLInputElement).value).toBe("");
  });

  it("removes the connection only after asking", async () => {
    mount(FULL);
    await screen.findByText("6 of 6 steps done");
    fireEvent.click(step("Connection details").getByRole("button", { name: "Remove" }));
    expect(calls.del).not.toHaveBeenCalled();
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(calls.del).toHaveBeenCalledWith("/eta/connection?lang=en"));
  });

  it.each([
    [{ state: "saved", days_left: 30 }, /ends in 30 days/],
    [{ state: "saved", days_left: 1 }, /ends tomorrow/],
    [{ state: "saved", days_left: 0 }, /ends today/],
    [{ state: "ended", days_left: -2 }, /has ended/],
    [{ state: "unreadable", days_left: 400 }, /can't be opened/],
  ])("warns about a connection that is %o", async (connection, says) => {
    mount({ ...FULL, connection: { ...FULL.connection, ...connection } });
    await screen.findByText("6 of 6 steps done");
    expect(step("Connection details").getByRole("alert").textContent).toMatch(says);
  });

  it("doesn't warn 31 days before the end", async () => {
    mount({ ...FULL, connection: { ...FULL.connection, days_left: 31 } });
    await screen.findByText("6 of 6 steps done");
    expect(step("Connection details").queryByRole("alert")).toBeNull();
  });

  it("shows the server's refusal beside what was refused and keeps what was typed", async () => {
    mount();
    await screen.findByText("0 of 6 steps done");
    calls.put.mockRejectedValue(new ApiError(422, "The activity code is 4 digits"));
    const box = step("Shop details");
    type(box, "Activity code", "47");
    fireEvent.click(box.getByRole("button", { name: "Save" }));
    expect((await box.findByRole("alert")).textContent).toBe("The activity code is 4 digits");
    expect((box.getByLabelText("Activity code") as HTMLInputElement).value).toBe("47");
  });

  it("isn't there for a workspace it is off for", async () => {
    mount(new ApiError(404, "Not Found"));
    expect(await screen.findByText("This page doesn't exist")).toBeTruthy();
    expect(screen.queryByText(/tax/i)).toBeNull();
  });

  it("writes no Arabic of its own in English", async () => {
    mount(FULL);
    await screen.findByText("6 of 6 steps done");
    expect(arabicShown()).toEqual([]);
  });

  it("counts in Arabic", async () => {
    mount(EMPTY, "ar");
    expect(await screen.findByText("خلص 0 من 6 خطوات")).toBeTruthy();
    expect(screen.getByText(/ميزان لسه مش بيبعت أي حاجة لمصلحة الضرائب/)).toBeTruthy();
  });
});
