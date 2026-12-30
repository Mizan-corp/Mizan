// Contract between the backend module manifests and the ERP frontend (docs/modular-core-exploration.md,
// migration step 1). Pure checks over files: no behaviour change.
//  1. every screen an active manifest declares has a route (App.tsx or its module);
//  2. every active module has a frontend index.ts (ModuleDefinition) in the expected folder;
//  3. a planned module has no screen: 24 hospital ones did, and told every clinic things nobody had measured.
import { describe, expect, it } from "vitest";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { moduleDefinitions } from "./registry";

const ROOT = resolve(__dirname, "../../../../..");
const BACKEND = join(ROOT, "system/core/backend/app");
const FRONTEND = join(ROOT, "system/erp/frontend/src");

interface Manifest { id: string; kind?: string; activity?: string; status?: string; system?: boolean; screens?: { id: string; path: string }[] }

function manifests(dir: string, out: Manifest[] = []): Manifest[] {
  for (const name of readdirSync(dir)) {
    if (name === "__pycache__" || name === "module_template" || name === "node_modules") continue;
    const p = join(dir, name);
    if (statSync(p).isDirectory()) manifests(p, out);
    else if (name === "manifest.json") out.push(JSON.parse(readFileSync(p, "utf8")) as Manifest);
  }
  return out;
}

const all = manifests(BACKEND);
const active = all.filter((m) => m.status === "active" && m.id);
// The archive's screen is live in the app itself; the old storefront's is opened by nothing.
const PLANNED_WITH_SCREENS = ["documents", "storefront"];
const appSource = readFileSync(join(FRONTEND, "App.tsx"), "utf8");
// "restaurant/setup/:part?" is the page "restaurant/setup" as well.
const opens = (path: string) => path.replace(/(\/:\w+\?)+$/, "");
// Routes live in App.tsx or, since migration step 2, in a module's index.ts (ModuleDefinition.routes).
const routes = new Set([
  ...[...appSource.matchAll(/path="([^"]*)"/g)].map((m) => m[1].replace(/\/\*$/, "")),
  ...moduleDefinitions.flatMap((m) => m.routes ?? []).map((r) => opens(r.path)),
]);

function indexPath(m: Manifest): string | null {
  if (m.kind === "business") return join(FRONTEND, "activities", m.activity ?? "general", "modules", m.id, "index.ts");
  if (m.kind === "platform") return join(FRONTEND, "platform", m.id, "index.ts");
  if (m.kind === "integration") return join(FRONTEND, "integrations", m.id, "index.ts");
  return null;
}

describe("module contract", () => {
  it("finds the active manifests", () => {
    expect(active.length).toBeGreaterThan(5);
  });

  it("every declared screen has a route (App.tsx or its module)", () => {
    const missing = active.flatMap((m) =>
      (m.screens ?? []).filter((s) => !routes.has(s.path.replace(/^\/+/, ""))).map((s) => `${m.id}: ${s.path}`),
    );
    expect(missing).toEqual([]);
  });

  it("every page of a module that can be turned off names it, so that it closes with it", () => {
    // Open whatever is on: the branches, and the reports, whose module is on no shop's list.
    const EVERY_SHOP = ["inventory/warehouses", "reports"];
    const guard = new Map([
      ...[...appSource.matchAll(/<Route path="([^"]*)" element=\{<Guard perm="[^"]*"(?: module="([^"]*)")?>/g)].map((m) => [m[1], m[2] ?? ""] as const),
      ...moduleDefinitions.flatMap((m) => m.routes ?? []).map((r) => [opens(r.path), r.module ?? ""] as const),
    ]);
    // Mizan's own (the plan, the activity log, the modules) are in every shop.
    const canClose = new Set(all.filter((m) => m.id !== "core" && m.kind !== "platform" && !m.system).map((m) => m.id));
    const screens = all.filter((m) => m.status !== "planned")
      .flatMap((m) => (m.screens ?? []).map((s) => ({ id: m.id, path: s.path.replace(/^\/+|\?.*$/g, "") })));
    // A page is its screen's: the kitchen's is the restaurant's, and drawn by another module.
    const pages = [
      ...screens,
      ...moduleDefinitions.flatMap((m) => (m.routes ?? []).map((r) => ({ id: m.id, path: opens(r.path) }))).filter((r) => !screens.some((s) => s.path === r.path)),
    ].filter((p) => canClose.has(p.id) && !EVERY_SHOP.includes(p.path));
    expect(pages.length).toBeGreaterThan(30);
    expect(pages.filter((p) => !(guard.get(p.path) ?? "").split("|").includes(p.id)).map((p) => `${p.id}: ${p.path}`)).toEqual([]);
  });

  it("every active module has a frontend index.ts", () => {
    const missing = active.filter((m) => indexPath(m) && !existsSync(indexPath(m) as string)).map((m) => `${m.id} (${m.kind})`);
    expect(missing).toEqual([]);
  });

  it("every table a module's seeder writes samples in has words in that module's index.ts", () => {
    const tables = moduleDefinitions.flatMap((m) => {
      const file = join(BACKEND, m.kind === "platform" ? `platform/${m.id}` : `activities/${m.activity}/modules/${m.id}`, "samples.py");
      if (!existsSync(file)) return [];
      return [...readFileSync(file, "utf8").matchAll(/Table\("(\w+)"([^\n]*)/g)]
        .filter(([, , rest]) => !rest.includes("always_kept=True"))
        .map(([, table]) => ({ id: `${m.id}: ${table}`, words: m.samples?.counts[table] }));
    });
    expect(tables.length).toBeGreaterThan(10);
    expect(tables.filter((t) => !t.words).map((t) => t.id)).toEqual([]);
    const ranks = moduleDefinitions.flatMap((m) => Object.values(m.samples?.counts ?? {}).map((w) => w.rank));
    expect(new Set(ranks).size).toBe(ranks.length);
  });

  it("no planned module has a screen", () => {
    const planned = all.filter((m) => m.status === "planned" && m.kind === "business" && !PLANNED_WITH_SCREENS.includes(m.id));
    expect(planned.length).toBeGreaterThan(20);
    const found = planned.flatMap((m) => {
      const folder = dirname(indexPath(m) as string);
      return (existsSync(folder) ? readdirSync(folder, { recursive: true }) : []).map(String).filter((f) => f.endsWith(".tsx")).map((f) => `${m.id}/${f}`);
    });
    expect(found).toEqual([]);
  });
});
