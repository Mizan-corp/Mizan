/**
 * Layout Studio editing operations on a role layout ({home, menu, dashboard}), pure so the
 * page and the tests share them. Shapes match the backend: menu groups of {id, label, items:
 * [{screen, label?}]}, dashboard entries {id, size?}.
 */
export interface MenuItem { screen: string; label?: string; icon?: string }
export interface MenuGroup { id: string; label: string; items: MenuItem[] }
export interface DashboardEntry { id: string; size?: "s" | "m" | "l" }
export interface RoleLayout { home?: string; menu: MenuGroup[]; dashboard: DashboardEntry[] }

export function normalize(input: Partial<RoleLayout> | null | undefined): RoleLayout {
  return {
    home: input?.home,
    menu: (input?.menu ?? []).map((g) => ({ id: g.id, label: g.label, items: (g.items ?? []).map((i) => ({ ...i })) })),
    dashboard: (input?.dashboard ?? []).map((d) => ({ ...d })),
  };
}

function moved<T>(list: T[], index: number, delta: number): T[] {
  const to = index + delta;
  if (index < 0 || to < 0 || to >= list.length) return list;
  const out = [...list];
  const [x] = out.splice(index, 1);
  out.splice(to, 0, x);
  return out;
}

let n = 0;
export function newGroupId(menu: MenuGroup[]): string {
  const used = new Set(menu.map((g) => g.id));
  for (;;) {
    const id = `group-${++n}`;
    if (!used.has(id)) return id;
  }
}

export function addGroup(l: RoleLayout, label: string): RoleLayout {
  return { ...l, menu: [...l.menu, { id: newGroupId(l.menu), label, items: [] }] };
}
export function renameGroup(l: RoleLayout, index: number, label: string): RoleLayout {
  return { ...l, menu: l.menu.map((g, i) => (i === index ? { ...g, label } : g)) };
}
export function moveGroup(l: RoleLayout, index: number, delta: number): RoleLayout {
  return { ...l, menu: moved(l.menu, index, delta) };
}
export function removeGroup(l: RoleLayout, index: number): RoleLayout {
  return { ...l, menu: l.menu.filter((_, i) => i !== index) };
}
export function addItem(l: RoleLayout, group: number, screen: string): RoleLayout {
  return {
    ...l,
    menu: l.menu.map((g, i) =>
      i === group && !g.items.some((it) => it.screen === screen) ? { ...g, items: [...g.items, { screen }] } : g),
  };
}
export function removeItem(l: RoleLayout, group: number, index: number): RoleLayout {
  return { ...l, menu: l.menu.map((g, i) => (i === group ? { ...g, items: g.items.filter((_, j) => j !== index) } : g)) };
}
export function moveItem(l: RoleLayout, group: number, index: number, delta: number): RoleLayout {
  return { ...l, menu: l.menu.map((g, i) => (i === group ? { ...g, items: moved(g.items, index, delta) } : g)) };
}
export function setHome(l: RoleLayout, screen: string | undefined): RoleLayout {
  return { ...l, home: screen };
}
export function addWidget(l: RoleLayout, id: string): RoleLayout {
  return l.dashboard.some((d) => d.id === id) ? l : { ...l, dashboard: [...l.dashboard, { id }] };
}
export function removeWidget(l: RoleLayout, index: number): RoleLayout {
  return { ...l, dashboard: l.dashboard.filter((_, i) => i !== index) };
}
export function moveWidget(l: RoleLayout, index: number, delta: number): RoleLayout {
  return { ...l, dashboard: moved(l.dashboard, index, delta) };
}
export function setWidgetSize(l: RoleLayout, index: number, size: "s" | "m" | "l"): RoleLayout {
  return { ...l, dashboard: l.dashboard.map((d, i) => (i === index ? { ...d, size } : d)) };
}

/** The body PUT /draft accepts: only keys that carry a value (backend replaces per key). */
export function toPayload(l: RoleLayout): Record<string, unknown> {
  const out: Record<string, unknown> = { menu: l.menu, dashboard: l.dashboard };
  if (l.home) out.home = l.home;
  return out;
}

export function sameLayout(a: RoleLayout, b: RoleLayout): boolean {
  return JSON.stringify(toPayload(a)) === JSON.stringify(toPayload(b));
}
