// A button that writes money or stock writes once, however many times it is pressed.
//
// `disabled={isPending}` alone doesn't do it: React draws it a moment after the press, and the second click of a
// double click can come before (a file was imported twice, 0.09 seconds apart). And when the connection is cut
// the answer is lost, not the write: pressed again, it would be written again.
import { useRef } from "react";
import { type UseMutationOptions, type UseMutationResult, useMutation } from "@tanstack/react-query";
import { newLocalId } from "./offline";

/** The id to send as `client_id` with what is being written: the same one while the same thing is sent again, so
 *  the server (app/framework/idempotency.py) answers what it did the first time. */
export type IdFor = (what: unknown) => string;

// How long after a quick answer a click is still the second one of the same double click.
const DOUBLE_CLICK_MS = 500;

type Options<T, V> = Omit<UseMutationOptions<T, Error, V>, "mutationFn"> & { mutationFn: (vars: V, idFor: IdFor) => Promise<T> };
type Once<T, V> = Pick<UseMutationResult<T, Error, V>, "mutate" | "reset" | "isPending" | "isError" | "isSuccess" | "error" | "data" | "variables">;

/** `useMutation` for a write that must not happen twice. `mutate` is dead from the press itself until the answer.
 *  Call `reset` when the window opens or closes: what is typed in it after that is another write. */
export function useWriteOnce<T, V = void>({ mutationFn, ...options }: Options<T, V>): Once<T, V> {
  const attempt = useRef<{ what: string; id: string } | null>(null);
  const sending = useRef(false);
  const done = useRef<{ at: number; vars: string | undefined } | null>(null);

  const idFor: IdFor = (what) => {
    const now = JSON.stringify(what);
    if (attempt.current?.what !== now) attempt.current = { what: now, id: newLocalId() };
    return attempt.current.id;
  };
  const { mutate, reset, isPending, isError, isSuccess, error, data, variables } = useMutation<T, Error, V>({
    ...options,
    mutationFn: (vars) => mutationFn(vars, idFor),
    onSuccess: (...args) => {
      attempt.current = null;
      done.current = { at: Date.now(), vars: JSON.stringify(args[1]) };
      return options.onSuccess?.(...args);
    },
    onSettled: (...args) => {
      sending.current = false;
      return options.onSettled?.(...args);
    },
  });
  return {
    isPending, isError, isSuccess, error, data, variables,
    mutate: (vars, more) => {
      const last = done.current;
      if (sending.current || (last && last.vars === JSON.stringify(vars) && Date.now() - last.at < DOUBLE_CLICK_MS)) return;
      sending.current = true;
      mutate(vars, more);
    },
    reset: () => {
      attempt.current = null;
      sending.current = false;
      done.current = null;
      reset();
    },
  };
}
