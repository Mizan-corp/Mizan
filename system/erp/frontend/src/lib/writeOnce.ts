// A button that writes money or stock writes once, however many times it is pressed.
//
// `disabled={isPending}` alone doesn't do it: React draws it a moment after the press, and the second click of a
// double click can come before (a file was imported twice, 0.09 seconds apart). And when the connection is cut
// the answer is lost, not the write: pressed again, it would be written again.
import { useRef } from "react";
import { type UseMutationOptions, type UseMutationResult, useMutation } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { newLocalId } from "./offline";

export interface Once {
  /** The id to send as `client_id` with what is being written: the same one while the same thing is sent again,
   *  so the server (app/framework/idempotency.py) answers what it did the first time. */
  idFor: (what: unknown) => string;
  /** `api.post` with that id in the body. */
  post: <R>(path: string, body: Record<string, unknown>) => Promise<R>;
}

// How long after a good answer the same thing sent again is still the second click of one double click, on a
// server fast enough to answer between the two.
const DOUBLE_CLICK_MS = 500;

interface Attempt { what: string; id: string; doneAt?: number }
type Options<T, V> = Omit<UseMutationOptions<T, Error, V>, "mutationFn"> & { mutationFn: (vars: V, once: Once) => Promise<T> };
type Write<T, V> = Pick<UseMutationResult<T, Error, V>, "mutate" | "reset" | "isPending" | "isError" | "isSuccess" | "error" | "data" | "variables">;

/** `useMutation` for a write that must not happen twice. `mutate` is dead from the press itself until the answer.
 *  Call `reset` when the window opens or closes: what is typed in it after that is another write. */
export function useWriteOnce<T, V = void>({ mutationFn, ...options }: Options<T, V>): Write<T, V> {
  const attempt = useRef<Attempt | null>(null);
  const sending = useRef<object | null>(null); // the press being answered

  const { mutate, reset, isPending, isError, isSuccess, error, data, variables } = useMutation<T, Error, V>({
    ...options,
    mutationFn: async (vars) => {
      const press = sending.current;
      let mine: Attempt | undefined;
      const idFor = (what: unknown) => {
        const now = JSON.stringify(what), last = attempt.current;
        const same = last?.what === now && (last.doneAt === undefined || Date.now() - last.doneAt < DOUBLE_CLICK_MS);
        attempt.current = mine = same ? last : { what: now, id: newLocalId() };
        return mine.id;
      };
      try {
        const result = await mutationFn(vars, { idFor, post: (path, body) => api.post(path, { ...body, client_id: idFor([path, body]) }) });
        if (mine) mine.doneAt ??= Date.now();
        return result;
      } finally {
        if (sending.current === press) sending.current = null;
      }
    },
  });
  return {
    isPending, isError, isSuccess, error, data, variables,
    mutate: (...args: Parameters<typeof mutate>) => {
      if (sending.current) return;
      sending.current = {};
      mutate(...args);
    },
    reset: () => {
      if (attempt.current?.doneAt === undefined) attempt.current = null;
      sending.current = null;
      reset();
    },
  };
}
