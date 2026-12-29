// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

const VAT = { vat_registered: false, prices_include_vat: true, tax_number: "", tax_number_display: "", codes: [{ code: "standard", label: "14%", rate: 14 }], default_code: "standard" };
vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: (path: string) => Promise.resolve(path === "/settings/vat" ? VAT : { currency: "EGP" }) } }));

import VatSample from "./VatSample";

const nothing = () => undefined;
const page = (registered: boolean, include: boolean) => (
  <QueryClientProvider client={client}><VatSample values={{ "settings.vat_registered": registered, "settings.prices_include_vat": include }} set={nothing} problems={{}} path="" onDirty={nothing} onWork={nothing} about={nothing} aboutHelp={nothing} /></QueryClientProvider>
);
let client = new QueryClient();
const amounts = () => screen.getAllByRole("definition").map((d) => parseFloat(d.textContent!));
afterEach(() => { cleanup(); client = new QueryClient(); });

describe("the invoice for example on the tax page", () => {
  it("follows both switches before they are saved", async () => {
    const { rerender } = render(page(true, true));
    await screen.findByText("مثال على فاتورة");
    expect(amounts()).toEqual([114, 100, 14, 114]);
    rerender(page(true, false));
    expect(amounts()).toEqual([114, 114, 15.96, 129.96]);
    rerender(page(false, false));
    expect(screen.queryByText("مثال على فاتورة")).toBeNull();
  });
});
