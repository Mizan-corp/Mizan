// Setting the restaurant up: the calls to /restaurant/menu, /restaurant/halls, /restaurant/tables and /restaurant/stations.
import { api } from "@/lib/api";

export interface Choice { id: string; name: string; name_en?: string | null; price: string }
export interface Group { id: string; name: string; name_en?: string | null; pick: "one" | "any"; choices: Choice[]; dishes: string[] }
export interface Section { id: string; name: string; name_en: string | null }
export interface Dish {
  id: string; name: string; name_en: string | null; section_id: string | null;
  /** null: nobody wrote one, so it can't be ordered. */
  price: string | null;
  made_here: boolean; sizes: Choice[]; groups: string[];
  /** In the branch asked about, until someone says it's back. */
  sold_out: boolean;
  /** Only when the dish is made somewhere else than its section. */
  station_id: string | null;
  image_url: string | null; is_demo: boolean;
}
export interface Menu {
  sections: Section[]; dishes: Dish[]; groups: Group[];
  /** What the branch sent most in the last 30 days, most first. */
  top: string[];
}
export interface HallTable { id: string; name: string; seats: number }
export interface Hall { id: string; name: string; tables: HallTable[] }
export type How = "screen" | "paper" | "both" | "none";
/** `sections` is empty for the main one: it makes whatever no other does. `how` null: nobody said yet. */
export interface Station { id: string; name: string; how: How | null; main: boolean; sections: string[] }

export interface DishBody {
  name: string; name_en: string | null; price: string | null; section: string | null; made_here: boolean;
  sizes: { id?: string; name: string; name_en: string | null; price: string }[];
  groups: { id?: string; name: string; name_en: string | null; pick: "one" | "any"; choices: { id?: string; name: string; name_en: string | null; price: string }[] }[];
  station?: { branch_id: string; station_id: string | null };
}

export const keys = {
  menu: (branch: string) => ["restaurant", "menu", branch] as const,
  halls: (branch: string) => ["restaurant", "halls", branch] as const,
  stations: (branch: string) => ["restaurant", "stations", branch] as const,
};

type Halls = { halls: Hall[] };
type Stations = { stations: Station[] };
const MENU = "/restaurant/menu";
const DISHES = `${MENU}/dishes`;

export const setupApi = {
  menu: (branch: string) => api.get<Menu>(`${MENU}?branch_id=${branch}`),
  example: () => api.post<void>(`${MENU}/example`),
  addDish: (dish: { name: string; price: string | null; section: string | null; again?: boolean }) => api.post<{ id: string }>(DISHES, dish),
  saveDish: (id: string, body: DishBody) => api.put<void>(`${DISHES}/${id}`, body),
  removeDish: (id: string) => api.del<void>(`${DISHES}/${id}`),
  soldOut: (id: string, branch_id: string, sold_out: boolean) => api.put<void>(`${DISHES}/${id}/sold-out`, { branch_id, sold_out }),
  picture: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return api.postForm<void>(`${DISHES}/${id}/picture`, form);
  },
  removePicture: (id: string) => api.del<void>(`${DISHES}/${id}/picture`),
  putGroupOn: (id: string, dishes: string[]) => api.put<void>(`${MENU}/groups/${id}/dishes`, { dishes }),

  halls: (branch: string) => api.get<Halls>(`/restaurant/halls?branch_id=${branch}`),
  addHall: (branch_id: string, name: string) => api.post<Halls>("/restaurant/halls", { branch_id, name }),
  renameHall: (id: string, name: string) => api.put<Halls>(`/restaurant/halls/${id}`, { name }),
  removeHall: (id: string) => api.del<Halls>(`/restaurant/halls/${id}`),
  orderTables: (hall: string, tables: string[]) => api.put<Halls>(`/restaurant/halls/${hall}/order`, { tables }),
  addTables: (branch_id: string, hall_id: string | null, count: number, hall_name: string) => api.post<Halls>("/restaurant/tables", { branch_id, hall_id, count, hall_name }),
  saveTable: (id: string, body: { name: string; seats: number; hall_id: string }) => api.put<Halls>(`/restaurant/tables/${id}`, body),
  removeTable: (id: string) => api.del<Halls>(`/restaurant/tables/${id}`),

  stations: (branch: string) => api.get<Stations>(`/restaurant/stations?branch_id=${branch}`),
  saveMain: (branch_id: string, name: string, how: How) => api.put<Stations>("/restaurant/stations/main", { branch_id, name, how }),
  addStation: (branch_id: string, body: { name: string; how: How; sections: string[]; main_name: string }) => api.post<Stations>("/restaurant/stations", { branch_id, ...body }),
  saveStation: (id: string, body: { name: string; how: How; sections: string[] }) => api.put<Stations>(`/restaurant/stations/${id}`, body),
  removeStation: (id: string) => api.del<Stations>(`/restaurant/stations/${id}`),
};
