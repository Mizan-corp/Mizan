/** What someone does here (GET /users/{id}/work), what is being changed of it on their page, and what that
 * comes to: the page says it before saving, and sends the whole of it. */

export interface Named { name: string; name_en?: string | null }
export interface BranchRef { id: string; name: string }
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
}
export interface Permission extends Named { id: string; installed: boolean; area: { id: string; name: string; name_en: string } }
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
  file?: PersonFile | null;
}
/** What a module keeps under their name, in its own words; its link opens for whoever has `permission`. */
export interface PersonFile {
  title: string; title_en: string; name: string | null; about: string | null; none: string; none_en: string;
  action: string; action_en: string; to: string; permission: string;
}
/** What was touched. `flips`: permissions given or taken, over the role's or over what they have. */
export interface Draft { role?: string; flips: Record<string, boolean>; others?: string[]; manager?: boolean; position?: string | null; branches?: string[] }
export const UNTOUCHED: Draft = { flips: {} };

/** Work done in a branch: with one of these and without `supervise`, nothing starts without a branch (the
 * server's BRANCH_PERMISSIONS). */
const IN_A_BRANCH = ["pos", "shifts", "shifts:own", "sales", "inventory", "operations"];
export const everywhere = (work: Pick<Work, "permissions" | "is_manager">) => work.is_manager || work.permissions.includes("supervise");
/** Reads every branch's accounts: their branches are where they may add or change something. */
export const seesAccounts = (permissions: string[]) => permissions.includes("finance") || permissions.includes("reports:finance");
export const worksInBranch = (permissions: string[]) => IN_A_BRANCH.some((p) => permissions.includes(p));

/** Whether whoever is signed in may give this role: nobody gives what their own doesn't have. */
export const mayGive = (role: Role, can: (permission: string) => boolean) => role.grants.every((p) => can(p));

const same = (a: string[], b: string[]) => a.length === b.length && a.every((x) => b.includes(x));

/** The permissions a flip is over: the role's own once another is chosen, else what they have. */
const over = (work: Work, draft: Draft, roles: Role[]) => (draft.role ? roles.find((r) => r.id === draft.role)?.grants ?? [] : work.permissions);

/** Their work once saved. */
export function after(work: Work, draft: Draft, roles: Role[]): Work {
  const kept = over(work, draft, roles).filter((p) => draft.flips[p] !== false);
  const role_id = draft.role ?? work.role_id;
  return {
    ...work, role_id,
    permissions: [...kept, ...Object.keys(draft.flips).filter((p) => draft.flips[p] && !kept.includes(p))],
    other_role_ids: (draft.others ?? work.other_role_ids).filter((id) => id !== role_id),
    is_manager: draft.manager ?? work.is_manager,
    position_id: draft.position === undefined ? work.position_id : draft.position,
    warehouse_ids: draft.branches ?? work.warehouse_ids,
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
  const manager = now.is_manager !== next.is_manager, position = now.position_id !== next.position_id;
  // Another role is one change, whatever comes with it.
  const count = (role ? 1 : gains.length + loses.length) + [branches, others, manager, position].filter(Boolean).length;
  return { role, gains, loses, branches, others, manager, position, count };
}
