/**
 * Actions a session alone must not take (E1-12) answer 428 until they carry your own proof: a code from
 * your authenticator app while two-step sign-in is on, your password while it is off.
 * `confirmed(run)` tries the action, asks for the proof when the API wants it, then runs it again with it.
 */
import { type FormEvent, type ReactNode, useRef, useState } from "react";
import { ApiError } from "@/lib/api";
import { useMe } from "@app/lib/data";
import { errorText } from "@app/lib/format";
import { Button, ErrorNote, Field, Input, Modal, ModalActions } from "@app/ui";

export type Proof = { code?: string; password?: string };
type Pending = { run: (proof: Proof) => Promise<unknown>; resolve: (v: unknown) => void; reject: (e: unknown) => void };

export function useConfirmed(): { confirmed: <T>(run: (proof: Proof) => Promise<T>, why?: string) => Promise<T>; prompt: ReactNode } {
  const me = useMe();
  const [open, setOpen] = useState(false);
  const pending = useRef<Pending | null>(null);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [why, setWhy] = useState("");

  const reset = () => {
    setOpen(false);
    setValue("");
    setError(null);
    pending.current = null;
  };

  function confirmed<T>(run: (proof: Proof) => Promise<T>, why = "This changes who can sign in."): Promise<T> {
    return run({}).catch((err) => {
      if (!(err instanceof ApiError && err.status === 428)) throw err;
      return new Promise<T>((resolve, reject) => {
        pending.current = { run, resolve: resolve as (v: unknown) => void, reject };
        setWhy(why);
        setOpen(true);
      });
    });
  }

  const cancel = () => {
    pending.current?.reject(new ApiError(499, "Not confirmed: nothing was changed."));
    reset();
  };

  const withApp = !!me.data?.two_step;
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!pending.current) return;
    setBusy(true);
    setError(null);
    try {
      const result = await pending.current.run(withApp ? { code: value.trim() } : { password: value });
      pending.current.resolve(result);
      reset();
    } catch (err) {
      if (err instanceof ApiError && [404, 409, 422].includes(err.status)) {
        // The proof was right and the action itself is refused: that is for its own form to show and fix.
        pending.current.reject(err);
        reset();
      } else setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const prompt = (
    <Modal open={open} onClose={cancel} title={withApp ? "Confirm with a code" : "Confirm with your password"} description={<span className="bidi">{why}</span>}>
      <form onSubmit={submit}>
        {withApp ? (
          <Field label="A code from your authenticator app">
            <Input autoComplete="one-time-code" autoFocus required minLength={6} maxLength={6} value={value} onChange={(e) => setValue(e.target.value)} />
          </Field>
        ) : (
          <Field label="Your password">
            <Input type="password" autoComplete="current-password" autoFocus required maxLength={200} value={value} onChange={(e) => setValue(e.target.value)} />
          </Field>
        )}
        {error && <ErrorNote>{error}</ErrorNote>}
        <ModalActions>
          <Button onClick={cancel}>Cancel</Button>
          <Button type="submit" variant="primary" busy={busy}>
            Confirm
          </Button>
        </ModalActions>
      </form>
    </Modal>
  );
  return { confirmed, prompt };
}
