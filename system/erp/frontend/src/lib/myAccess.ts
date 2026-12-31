// What somebody may do can change while their app is open: a manager gives them something, or takes it away. The server goes by
// the new at once; this makes the screens do so too, with the next answer they get (the bell asks every half a minute).
import { api, onAccess } from "@/lib/api";
import { useAuth, type User } from "@/stores/auth";
import { queryClient } from "./queryClient";

const rights = (u: User) => JSON.stringify([[...u.permissions].sort(), u.is_manager, u.all_branches ?? null, u.acting_role?.id ?? null]);

/** Asks who they are again when an answer says that what they may do isn't what this session knows. */
export function keepAccessFresh(): void {
  let asking = false;
  onAccess((access) => {
    const was = useAuth.getState().user;
    if (!was || asking || was.access === access) return;
    asking = true;
    api.get<User>("/auth/me").then((me) => {
      if (useAuth.getState().user?.id !== me.id) return; // signed out meanwhile, or somebody else is in
      useAuth.getState().setUser(me);
      // What was read with the old rights is asked for again. A session from before this mark has nothing to drop.
      if (rights(was) !== rights(me)) void queryClient.invalidateQueries();
    }).catch(() => undefined).finally(() => { asking = false; });
  });
}
