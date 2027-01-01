/** What someone does here (GET /users/{id}/work), what is being changed of it on their page, and what that
 * comes to: the page says it before saving, and sends the whole of it. */

export interface Named { name: string; name_en?: string | null }
export interface BranchRef {
  id: string; name: string;
  /** Whoever is signed in works there: they put people in these alone. */
  mine?: boolean;
}
export interface Person {
  id: string; username: string; full_name: string; is_active: boolean; is_manager: boolean;
  /** The owner's own login here. */
  owner_account_id?: string | null;
  roles?: ({ id: string; code: string } & Named)[] | null;
  branches?: BranchRef[]; all_branches?: boolean; needs_branch?: boolean;
}
export interface Role extends Named {
  id: string; code: string; grants: string[]; standard: boolean; about: string | null; about_en: string | null;
  /** Its work is in this shop: a doctor's isn't in one with no clinic. */
  here: boolean;
  /** Someone's own: the code of the role it was made from. */
  made_from: string | null;
  /** Whoever is signed in may give it: nobody gives what their own role doesn't have. */
  may_give: boolean;
}
export interface Permission extends Named {
  id: string; about?: string | null; about_en?: string | null; is_new?: boolean; installed: boolean; area: { id: string; name: string; name_en: string }; may_give: boolean;
  /** «كل الفروع» widens it. */
  manages: boolean;
  /** The whole company's, of no branch: it opens nothing without «كل الفروع». */
  company: boolean;
}
/** `here`: false for one of another activity, listed only because someone has it from before the shop changed. */
export interface JobTitle extends Named { id: string; activity: string | null; standard: boolean; here: boolean; suggested_role_ids: string[] }

export interface Work {
  /** Goes back with a change: refused when something else changed them meanwhile. */
  seen: string;
  locked: boolean;
  role_id: string | null;
  role_code: string | null;
  permissions: string[];
  other_role_ids: string[];
  is_manager: boolean;
  position_id: string | null;
  warehouse_ids: string[];
  /** «كل الفروع»: what they manage, in every branch, those opened later too. */
  all_branches: boolean;
  /** The shop has one place: whoever manages, manages all of it, and nobody is asked. */
  one_place: boolean;
  file?: PersonFile | null;
}
/** What a module keeps under their name, in its own words; its link opens for whoever has `permission`. */
export interface PersonFile {
  title: string; title_en: string; name: string | null; about: string | null; none: string; none_en: string;
  action: string; action_en: string; to: string; permission: string;
}
/** What was touched. `flips`: permissions given or taken, over the role's or over what they have. */
export interface Draft { role?: string; flips: Record<string, boolean>; others?: string[]; manager?: boolean; position?: string | null; branches?: string[]; every?: boolean }
export const UNTOUCHED: Draft = { flips: {} };

/** Work done in a branch: with one of these nothing starts without a branch (the server's BRANCH_PERMISSIONS). */
const IN_A_BRANCH = ["pos", "shifts", "shifts:own", "sales", "inventory", "operations"];
type Held = Pick<Work, "permissions" | "is_manager">;
/** They manage something, in the branches they work in or in every one. */
export const manages = (work: Held, all: Permission[]) => work.is_manager || all.some((p) => p.manages && work.permissions.includes(p.id));
/** Everything their roles hold, whichever of them they work as now. */
export const held = (work: Pick<Work, "permissions" | "other_role_ids">, roles: Role[]) => [...work.permissions, ...roles.filter((r) => work.other_role_ids.includes(r.id)).flatMap((r) => r.grants)];
/** They reach every branch, and what is the whole company's, in the role they work as. */
export const everywhere = (work: Held & Pick<Work, "all_branches" | "one_place">, all: Permission[]) => (work.all_branches || work.one_place) && manages(work, all);
/** What they can do: what is the company's opens nothing for who works in some branches only. */
export const opened = (work: Work, all: Permission[]) => (everywhere(work, all) ? work.permissions : work.permissions.filter((id) => !all.some((p) => p.company && p.id === id)));
export const worksInBranch = (permissions: string[]) => IN_A_BRANCH.some((p) => permissions.includes(p));

type Told = Named & { about: string | null; about_en: string | null };
/** The general manager's role goes by where its holder works, and so does what a role opens that holds something of the company's.
 * `every`: in every branch; null: whoever gets it may be either. */
const IN_BRANCHES: Record<string, Told> = {
  admin: { name: "مدير فرع", name_en: "Branch manager", about: "كل حاجة في فروعه، ومنها الموظفين.", about_en: "Everything in their branches, including staff." },
  manager: { name: "مشرف", name_en: "Supervisor", about: "يبيع ويلغي فواتير، ويشوف الأرباح، في فروعه. الموظفين لأ.", about_en: "Sells, cancels invoices and sees profit, in their branches. Not staff." },
  accountant: { name: "محاسب", name_en: "Accountant", about: "الخزن والمشتريات وتقارير الأرباح، في فروعه.", about_en: "Safes, purchases and profit reports, in their branches." },
};
const EITHER: Told = { name: "مدير عام أو مدير فرع", name_en: "General or branch manager",
  about: "كل حاجة في الفروع اللي تختارها له، أو في المحل كله مع «كل الفروع».", about_en: "Everything in the branches you choose, or in the whole shop with “All branches”." };
export const told = (role: Told & Pick<Role, "code" | "made_from">, every: boolean | null): Told =>
  (every ? role : every === null && role.code === "admin" ? EITHER : IN_BRANCHES[role.code] ?? role);

const same = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));

/** The permissions a flip is over: the role's own once another is chosen, else what they have. */
const over = (work: Work, draft: Draft, roles: Role[]) => (draft.role ? roles.find((r) => r.id === draft.role)?.grants ?? [] : work.permissions);

/** Their work once saved. */
export function after(work: Work, draft: Draft, roles: Role[], all: Permission[]): Work {
  const kept = over(work, draft, roles).filter((p) => draft.flips[p] !== false);
  const role_id = draft.role ?? work.role_id;
  const permissions = [...kept, ...Object.keys(draft.flips).filter((p) => draft.flips[p] && !kept.includes(p))], is_manager = draft.manager ?? work.is_manager;
  const other_role_ids = (draft.others ?? work.other_role_ids).filter((id) => id !== role_id);
  return {
    ...work, role_id, permissions, is_manager, other_role_ids,
    position_id: draft.position === undefined ? work.position_id : draft.position,
    warehouse_ids: draft.branches ?? work.warehouse_ids,
    // With nothing to widen in any of their roles, the server drops it too.
    all_branches: (draft.every ?? work.all_branches) && manages({ permissions: held({ permissions, other_role_ids }, roles), is_manager }, all),
  };
}

/** `draft` with this permission given or taken: one put back as it was is no change. */
export function flip(work: Work, draft: Draft, roles: Role[], permission: string, on: boolean): Draft {
  const { [permission]: _, ...flips } = draft.flips;
  return { ...draft, flips: over(work, draft, roles).includes(permission) === on ? flips : { ...flips, [permission]: on } };
}

/** What saving `next` over `now` changes. */
export function changes(now: Work, next: Work) {
  const role = now.role_id !== next.role_id;
  const gains = next.permissions.filter((p) => !now.permissions.includes(p)), loses = now.permissions.filter((p) => !next.permissions.includes(p));
  const branches = !same(now.warehouse_ids, next.warehouse_ids), others = !same(now.other_role_ids, next.other_role_ids);
  const every = now.all_branches !== next.all_branches, manager = now.is_manager !== next.is_manager, position = now.position_id !== next.position_id;
  // Another role is one change, whatever comes with it.
  const count = (role ? 1 : gains.length + loses.length) + [branches, every, others, manager, position].filter(Boolean).length;
  return { role, gains, loses, branches, every, others, manager, position, count };
}
