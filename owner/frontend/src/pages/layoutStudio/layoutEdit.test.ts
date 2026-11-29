import { describe, expect, it } from "vitest";
import {
  addGroup, addItem, addWidget, moveGroup, moveItem, moveWidget, normalize, removeGroup,
  removeItem, removeWidget, renameGroup, sameLayout, setHome, setWidgetSize, toPayload,
  type RoleLayout,
} from "./layoutEdit";

const base: RoleLayout = {
  home: "pos.pos",
  menu: [
    { id: "main", label: "رئيسي", items: [{ screen: "pos.pos" }, { screen: "pos.sales" }] },
    { id: "stock", label: "المخزون", items: [{ screen: "inventory.products" }] },
  ],
  dashboard: [{ id: "reporting.sales_today" }, { id: "pos.shift_status", size: "s" }],
};

describe("layoutEdit", () => {
  it("normalize deep-copies and fills defaults", () => {
    const out = normalize(base);
    expect(out).toEqual(base);
    expect(out).not.toBe(base);
    expect(out.menu[0]).not.toBe(base.menu[0]);
    expect(normalize(null)).toEqual({ home: undefined, menu: [], dashboard: [] });
  });

  it("adds, renames, moves and removes groups", () => {
    let l = addGroup(base, "جديدة");
    expect(l.menu).toHaveLength(3);
    expect(l.menu[2].label).toBe("جديدة");
    expect(new Set(l.menu.map((g) => g.id)).size).toBe(3);
    l = renameGroup(l, 2, "معدّلة");
    expect(l.menu[2].label).toBe("معدّلة");
    l = moveGroup(l, 2, -1);
    expect(l.menu.map((g) => g.label)).toEqual(["رئيسي", "معدّلة", "المخزون"]);
    expect(moveGroup(l, 0, -1)).toEqual(l); // edges are no-ops
    l = removeGroup(l, 1);
    expect(l.menu.map((g) => g.label)).toEqual(["رئيسي", "المخزون"]);
  });

  it("adds items once, moves and removes them", () => {
    let l = addItem(base, 1, "pos.pos");
    expect(l.menu[1].items.map((i) => i.screen)).toEqual(["inventory.products", "pos.pos"]);
    l = addItem(l, 1, "pos.pos"); // no duplicates
    expect(l.menu[1].items).toHaveLength(2);
    l = moveItem(l, 1, 1, -1);
    expect(l.menu[1].items.map((i) => i.screen)).toEqual(["pos.pos", "inventory.products"]);
    l = removeItem(l, 1, 0);
    expect(l.menu[1].items.map((i) => i.screen)).toEqual(["inventory.products"]);
  });

  it("manages the dashboard: add once, size, move, remove", () => {
    let l = addWidget(base, "inventory.low_stock");
    expect(l.dashboard).toHaveLength(3);
    l = addWidget(l, "inventory.low_stock");
    expect(l.dashboard).toHaveLength(3);
    l = setWidgetSize(l, 2, "l");
    expect(l.dashboard[2].size).toBe("l");
    l = moveWidget(l, 2, -1);
    expect(l.dashboard[1].id).toBe("inventory.low_stock");
    l = removeWidget(l, 0);
    expect(l.dashboard.map((d) => d.id)).toEqual(["inventory.low_stock", "pos.shift_status"]);
  });

  it("sets home and builds the draft payload", () => {
    const l = setHome(base, "core.home");
    expect(l.home).toBe("core.home");
    const payload = toPayload(l);
    expect(payload.home).toBe("core.home");
    expect(payload.menu).toHaveLength(2);
    expect(toPayload(setHome(base, undefined)).home).toBeUndefined();
  });

  it("sameLayout compares by payload", () => {
    expect(sameLayout(normalize(base), base)).toBe(true);
    expect(sameLayout(setHome(base, "core.home"), base)).toBe(false);
  });
});
