// @vitest-environment jsdom
// Where money goes: whose each safe and wallet is, in what order they come, and which is already chosen.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { type ComponentProps, useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

const world = vi.hoisted(() => ({ safes: [] as Record<string, unknown>[], wallets: [] as Record<string, unknown>[], asked: [] as unknown[] }));
vi.mock("@/lib/api", () => ({ api: { get: async (path: string, params?: unknown) => { world.asked.push([path, params]); return path === "/safes" ? world.safes : world.wallets; } } }));

import { ofBranch } from "./accounts";
import { PaySourceSelect, type SourceKind, useOnlySource } from "./PaySourceSelect";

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

describe("a way of paying that goes into one kind", () => {
  const Only = ({ kinds, into }: { kinds?: readonly SourceKind[]; into?: boolean }) => <output>{useOnlySource(undefined, kinds, into) || "none"}</output>;
  const only = async (kinds?: readonly SourceKind[], into?: boolean) => {
    render(<QueryClientProvider client={new QueryClient()}><Only kinds={kinds} into={into} /></QueryClientProvider>);
    await waitFor(() => expect(world.asked.length).toBeGreaterThanOrEqual(2));
    await new Promise((done) => setTimeout(done));
    const said = screen.getByRole("status").textContent;
    cleanup();
    world.asked = [];
    return said;
  };

  it("offers that kind alone, in the same order, and starts on the branch's safe only where cash goes in", async () => {
    world.safes = [nasr, main, bank, maadi];
    world.wallets = [theirs, ours];
    show({ branch: "w1", kinds: ["bank"] });
    expect(await groups()).toEqual([["الحسابات البنكية", ["safe:b"]]]);
    expect(box().value).toBe("");
    cleanup();
    show({ branch: "w1", kinds: ["wallet"] });
    expect(await groups()).toEqual([["فرع مدينة نصر", ["wallet:x"]], ["كل الشركة", ["wallet:v"]]]);
    expect(box().value).toBe("");
    cleanup();
    show({ branch: "w1", kinds: ["cash", "wallet"] });
    expect(await groups()).toEqual([["فرع مدينة نصر", ["safe:n", "wallet:x"]], ["كل الشركة", ["safe:m", "wallet:v"]], ["فروع تانية", ["safe:d"]]]);
    await waitFor(() => expect(box().value).toBe("safe:n"));
  });

  it("lets go of a choice of the kind before, so what isn't seen is never sent", async () => {
    world.safes = [main, bank];
    world.wallets = [ours];
    const sent = vi.fn();
    const client = new QueryClient();
    const form = (value: string, kinds?: readonly SourceKind[]) => <QueryClientProvider client={client}><PaySourceSelect value={value} onChange={sent} kinds={kinds} /></QueryClientProvider>;
    const page = render(form("safe:b", ["bank"]));
    await groups();
    expect(sent).not.toHaveBeenCalled();
    page.rerender(form("safe:b", ["wallet"]));
    await waitFor(() => expect(sent).toHaveBeenCalledWith(""));
    sent.mockReset();
    page.rerender(form("wallet:v", ["bank"]));
    await waitFor(() => expect(sent).toHaveBeenCalledWith(""));
    sent.mockReset();
    // One the list doesn't have (stopped since) is the form's to show, and with no kinds nothing is let go.
    page.rerender(form("safe:gone", ["bank"]));
    page.rerender(form("wallet:v"));
    await groups();
    expect(sent).not.toHaveBeenCalled();
  });

  it("isn't asked about where the shop has one of it", async () => {
    world.safes = [main, bank];
    world.wallets = [ours, theirs];
    expect(await only()).toBe("none");
    expect(await only(["bank"])).toBe("safe:b");
    expect(await only(["wallet"])).toBe("none");
    world.wallets = [ours];
    expect(await only(["wallet"])).toBe("wallet:v");
    expect(await only(["cash", "bank"])).toBe("none");
    world.safes = [{ ...bank, theirs: false }];
    expect(await only(["bank"])).toBe("none");
    expect(await only(["bank"], true)).toBe("safe:b");
  });
});

it("who works in a branch pays from its accounts, and puts money into the company's too", async () => {
  world.safes = [{ ...nasr, theirs: true }, { ...main, theirs: false }];
  world.wallets = [{ ...ours, theirs: false }];
  show({ branch: "w1" });
  expect(await groups()).toEqual([["فرع مدينة نصر", ["safe:n"]]]);
  cleanup();
  show({ branch: "w1", into: true });
  expect(await groups()).toEqual([["فرع مدينة نصر", ["safe:n"]], ["كل الشركة", ["safe:m", "wallet:v"]]]);
  cleanup();
  world.safes = [{ ...main, theirs: false }];
  show({ branch: "w1" });
  expect(await screen.findByText(/مفيش خزنة تبع فرعك تصرف منها/)).toBeTruthy();
  expect(await groups()).toEqual([]);
});

it("a way of paying and whose the account is are two questions", async () => {
  // A card a customer pays with goes into the company's bank; a supplier isn't paid from it.
  world.safes = [{ ...nasr, theirs: true }, { ...bank, theirs: false }];
  world.wallets = [];
  show({ branch: "w1", kinds: ["bank"], into: true });
  expect(await groups()).toEqual([["الحسابات البنكية", ["safe:b"]]]);
  cleanup();
  show({ branch: "w1", kinds: ["bank"] });
  expect(await groups()).toEqual([]);
  expect(screen.getByText(/مفيش خزنة تبع فرعك تصرف منها/)).toBeTruthy();
  cleanup();
  // The shop has no bank at all: nothing is said of the branch.
  world.safes = [{ ...nasr, theirs: true }];
  show({ branch: "w1", kinds: ["bank"] });
  expect(await groups()).toEqual([]);
  expect(screen.queryByText(/مفيش خزنة تبع فرعك/)).toBeNull();
  cleanup();
  // The company's, already on what is being changed, isn't let go because they may not pay from it.
  world.safes = [{ ...bank, theirs: false }];
  const sent = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}><PaySourceSelect value="safe:b" onChange={sent} kinds={["bank"]} /></QueryClientProvider>);
  await groups();
  expect(sent).not.toHaveBeenCalled();
});
