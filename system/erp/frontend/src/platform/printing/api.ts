import { api } from "@/lib/api";

export type Width = "80mm" | "58mm";
/** What a device prints: some places of one branch, on one width of paper. */
export interface Choice { branch_id: string; places: string[]; width: Width }

export interface Place { branch_id: string; branch: string; id: string; name: string; on: boolean; device: string | null; works: boolean }
export interface Paper { id: string; times: number; title: string; place: string; test: boolean; html: string }
export interface Turn { paper: Paper | null; waiting: number; old: number; old_since: string | null; elsewhere: string[] }
export interface LastPaper { id: string; title: string; place: string; printed_at: string; times: number }
export interface LatePaper { id: string; title: string; place: string; sent_at: string; station: "on" | "off" | "none" }
export interface Late { papers: LatePaper[]; coming: boolean; watch: boolean }

const at = ({ branch_id, places }: Choice) => ({ branch_id, places });

export const printApi = {
  places: () => api.get<{ places: Place[]; width: Width }>("/print/stations"),
  turn: (c: Choice, more: { device: string; page: string; start: boolean; take: boolean; printed: { id: string; times: number }[] }) =>
    api.post<Turn>("/print/stations/turn", { ...at(c), width: c.width, ...more }, { timeoutMs: 15_000 }),
  leave: (page: string) => api.post<void>("/print/stations/leave", { page }, { keepalive: true }),
  test: (c: Choice, lang: string) => api.post<void>("/print/stations/try", { ...at(c), lang }),
  works: (c: Choice, works: boolean) => api.post<void>("/print/stations/works", { ...at(c), works }),
  old: (c: Choice, print: boolean) => api.post<void>("/print/stations/old", { ...at(c), print }),
  last: (c: Choice) => api.get<LastPaper[]>(`/print/papers?${new URLSearchParams([["branch_id", c.branch_id], ...c.places.map((p) => ["place", p])])}`),
  again: (id: string) => api.post<void>(`/print/papers/${id}/again`),
  late: () => api.get<Late>("/print/papers/late"),
  known: (papers: string[]) => api.post<void>("/print/papers/known", { papers }),
};

/** Whoever sends a paper asks again for this, so that a late one is told to them. */
export const LATE = ["print", "late"];
export const LAST = ["print", "last"];
export const PLACES = ["print", "places"];
