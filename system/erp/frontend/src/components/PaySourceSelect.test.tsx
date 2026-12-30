// @vitest-environment jsdom
// Where money goes: whose each safe and wallet is, in what order they come, and which is already chosen.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { type ComponentProps, useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

const world = vi.hoisted(() => ({ safes: [] as Record<string, unknown>[], wallets: [] as Record<string, unknown>[], asked: [] as unknown[] }));
vi.mock("@/lib/api", () => ({ api: { get: async (path: string, params?: unknown) => { world.asked.push([path, params]); return path === "/safes" ? world.safes : world.wallets; } } }));

import { ofBranch } from "./accounts";
import { PaySourceSelect } from "./PaySourceSelect";

const main = { id: "m", name: "الخزينة الرئيسية", safe_type: "permanent", warehouse_id: null, branch: null, balance: null };
const bank = { id: "b", name: "بنك مصر", safe_type: "bank", warehouse_id: null, branch: null, balance: "70.00" };
const nasr = { id: "n", name: "خزنة مدينة نصر", safe_type: "permanent", warehouse_id: "w1", branch: "مدينة نصر", balance: "50.00" };
const maadi = { id: "d", name: "الدرج الكبير", safe_type: "permanent", warehouse_id: "w2", branch: "المعادي", balance: "5.00" };
const ours = { id: "v", name: "فودافون الشركة", warehouse_id: null, branch: null, balance: "1.00" };
const theirs = { id: "x", name: "فودافون مدينة نصر", warehouse_id: "w1", branch: "مدينة نصر", balance: "2.00" };

function Form(props: Partial<ComponentProps<typeof PaySourceSelect>>) {
  const [value, setValue] = useState("");
  return <PaySourceSelect {...props} value={value} onChange={setValue} />;
}
const show = (props: Partial<ComponentProps<typeof PaySourceSelect>> = {}) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><Form {...props} /></QueryClientProvider>);
const box = () => screen.getByRole("combobox") as HTMLSelectElement;
const groups = async () => {
  await waitFor(() => expect(box().disabled).toBe(false));
  return [...box().querySelectorAll("optgroup")].map((g) => [g.label, [...g.querySelectorAll("option")].map((o) => o.value)]);
};

afterEach(() => { cleanup(); world.asked = []; });

describe("a form that knows its branch", () => {
  it("offers the branch's accounts, then the company's, then the others', and starts on the branch's safe", async () => {
    world.safes = [nasr, main, bank, maadi];
    world.wallets = [theirs, ours];
    show({ branch: "w1" });
    expect(await groups()).toEqual([["فرع مدينة نصر", ["safe:n", "wallet:x"]], ["كل الشركة", ["safe:m", "safe:b", "wallet:v"]], ["فروع تانية", ["safe:d"]]]);
    await waitFor(() => expect(box().value).toBe("safe:n"));
    expect(world.asked).toEqual([["/safes", { branch: "w1" }], ["/wallets", { branch: "w1" }]]);
    expect(screen.getByRole("option", { name: /الدرج الكبير/ }).textContent).toContain("المعادي");
    expect(screen.getByRole("option", { name: /الخزينة الرئيسية/ }).textContent).toBe("الخزينة الرئيسية");
  });

  it("chooses nothing where the branch has two safes, or the form starts on a place of its own", async () => {
    world.safes = [nasr, { ...nasr, id: "n2", name: "خزنة تانية" }, main];
    world.wallets = [];
    show({ branch: "w1" });
    await groups();
    expect(box().value).toBe("");
    cleanup();
    world.safes = [nasr, main];
    show({ branch: "w1", emptyLabel: "درج ورديتك" });
    await groups();
    expect(box().value).toBe("");
  });
});

it("a shop that gave no account a branch sees the list it always saw", async () => {
  world.safes = [main, bank];
  world.wallets = [ours];
  show({ branch: "w1" });
  expect(await groups()).toEqual([["الخزائن", ["safe:m"]], ["الحسابات البنكية", ["safe:b"]], ["المحافظ", ["wallet:v"]]]);
  expect(box().value).toBe("");
});

it("a form of the whole company names each branch", async () => {
  world.safes = [main, nasr, maadi];
  world.wallets = [];
  show();
  expect((await groups()).map(([label]) => label)).toEqual(["كل الشركة", "فرع مدينة نصر", "فرع المعادي"]);
  expect(world.asked[0]).toEqual(["/safes", undefined]);
});

it("a till and a drawer take money into the branch's and the company's only", () => {
  expect(ofBranch([ours, { ...theirs, id: "o", warehouse_id: "w2" }, theirs], "w1").map((w) => w.id)).toEqual(["x", "v"]);
  expect(ofBranch([{ id: "old", name: "محفظة" }], "w1").map((w) => w.id)).toEqual(["old"]); // an answer remembered from before branches
});
