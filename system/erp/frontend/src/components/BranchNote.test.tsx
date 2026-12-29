// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { useI18nStore } from "@/i18n";
import { AwayNote, BranchNote } from "./BranchNote";

afterEach(() => { cleanup(); useI18nStore.setState({ locale: "ar" }); });

const show = (places: { name: string; seen?: boolean; mine?: boolean }[], what = <BranchNote />) => {
  const client = new QueryClient();
  client.setQueryData(["warehouses"], places.map((p, i) => ({ id: String(i), ...p })));
  return render(<QueryClientProvider client={client}>{what}</QueryClientProvider>).container.textContent;
};

const MAADI = { name: "المعادي", seen: true }, STORE = { name: "المخزن الرئيسي", seen: true }, DOKKI = { name: "الدقي", seen: false };

describe("BranchNote", () => {
  it("names the branches a limited user sees", () => {
    expect(show([MAADI, DOKKI])).toBe("بتشوف فرع المعادي بس");
    cleanup();
    expect(show([MAADI, STORE, DOKKI])).toBe("بتشوف فرع المعادي والمخزن الرئيسي بس");
    cleanup();
    expect(show([MAADI, STORE, { name: "فرع طنطا", seen: true }, DOKKI])).toBe("بتشوف 3 فروع بس: فرع المعادي، المخزن الرئيسي، فرع طنطا");
  });
  it("says it in English", () => {
    useI18nStore.setState({ locale: "en" });
    show([{ name: "Maadi", seen: true }, DOKKI]);
    expect(screen.getByText("You see only Maadi")).toBeTruthy();
  });
  it("is silent to who sees them all, in a shop with one branch, and when the answer doesn't say", () => {
    for (const places of [[MAADI, STORE], [MAADI], [{ name: "المعادي" }, { name: "الدقي" }], [DOKKI], []]) {
      expect(show(places)).toBe("");
      cleanup();
    }
  });
});

describe("AwayNote", () => {
  const places = [{ name: "المعادي", mine: false }, { name: "الدقي", mine: true }, { name: "المخزن الرئيسي", mine: false }, { name: "طنطا" }];
  const says = (branches: (string | null)[], what?: string) => { cleanup(); return show(places, <AwayNote what={what} branches={branches} />); };
  it("says which branch a record is on and what to do, in the server's words", () => {
    expect(says(["0"], "المصروف ده")).toBe("المصروف ده على فرع المعادي، وانت مش مضاف عليه. اطلب من المدير يضيفك.");
    expect(says(["1", "0", "2", null], "القيد ده")).toBe("القيد ده على فرع المعادي والمخزن الرئيسي، وانت مش مضاف عليهم. اطلب من المدير يضيفك.");
    expect(says(["0"])).toBe("انت مش مضاف على فرع المعادي. اطلب من المدير يضيفك.");
  });
  it("says it in English, with the names as the shop wrote them", () => {
    useI18nStore.setState({ locale: "en" });
    expect(says(["0"])).toBe("You aren't added to \u2068المعادي\u2069. Ask your manager to add you.");
    expect(says(["0"], "This expense")).toBe("This expense belongs to \u2068المعادي\u2069, and you aren't added to it. Ask your manager to add you.");
    expect(says(["0", "2"], "This entry")).toBe("This entry belongs to \u2068المعادي\u2069 and \u2068المخزن الرئيسي\u2069, and you aren't added to them. Ask your manager to add you.");
  });
  it("is silent on their own branch, on the company's records, and when the answer doesn't say", () => {
    for (const branches of [["1"], [null], ["3"], []]) expect(says(branches, "المصروف ده")).toBe("");
  });
});
