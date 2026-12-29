// The people who signed in on this device, for the sign-in page's names («اختار اسمك»). Kept in this
// browser only, one list per shop: the server never lists staff to someone who hasn't signed in, and
// nothing here opens anything (never a password, never a session).
import type { User } from "@/stores/auth";

export interface Person {
  username: string;
  name: string;
  role: string;
  role_en?: string;
  colour: string;
}

/** As many as fit the page; anyone else signs in by username. */
export const MOST = 8;
// White writing reads on each of these.
export const COLOURS = ["#8A3B62", "#2F5D8C", "#7A5A1E", "#35694A", "#5B4A9C", "#9A4326", "#1F6B70", "#5A5F6E"];

const key = (shop: string | undefined) => `mizan.signin.people.${shop || "device"}`;

const isPerson = (p: unknown): p is Person => {
  const x = p as Person | null;
  return !!x && typeof x.username === "string" && !!x.username && typeof x.name === "string" && !!x.name
    && typeof x.role === "string" && COLOURS.includes(x.colour);
};

export function peopleHere(shop: string | undefined): Person[] {
  try {
    const kept: unknown = JSON.parse(localStorage.getItem(key(shop)) ?? "[]");
    return Array.isArray(kept) ? kept.filter(isPerson).slice(0, MOST) : [];
  } catch {
    return [];
  }
}

function keep(shop: string | undefined, people: Person[]): Person[] {
  try {
    if (people.length) localStorage.setItem(key(shop), JSON.stringify(people));
    else localStorage.removeItem(key(shop));
  } catch { /* a browser that keeps nothing asks for the username each time */ }
  return people;
}

const colourOf = (username: string) =>
  COLOURS[[...username].reduce((sum, c) => (sum * 31 + c.codePointAt(0)!) >>> 0, 7) % COLOURS.length];

/** Puts who has just signed in first, with the name and role they have now. */
export function rememberPerson(shop: string | undefined, user: User): Person[] {
  if (user.role === "superadmin") return peopleHere(shop); // Mizan's own staff, not the shop's
  const person: Person = {
    username: user.username,
    name: user.full_name?.trim() || user.username,
    role: user.acting_role?.name ?? "",
    role_en: user.acting_role?.name_en ?? undefined,
    colour: colourOf(user.username),
  };
  const others = peopleHere(shop).filter((p) => p.username !== person.username);
  return keep(shop, [person, ...others].slice(0, MOST));
}

export const forgetPerson = (shop: string | undefined, username: string): Person[] =>
  keep(shop, peopleHere(shop).filter((p) => p.username !== username));
