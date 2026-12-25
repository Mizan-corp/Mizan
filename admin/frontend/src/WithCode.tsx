/**
 * Actions a session alone must not take (E1-12) answer 428 until they carry your own code: from your
 * authenticator app or, while you have none, one emailed to your staff address. `withCode(run)` tries
 * the action, asks for the code when the API wants one, then runs it again with the code.
 */
import { type FormEvent, type ReactNode, useRef, useState } from "react";
import { ApiError } from "@/lib/api";
import { actions, useMe } from "@app/lib/data";
import { errorText } from "@app/lib/format";
import { Button, ErrorNote, Field, Input, Modal, ModalActions } from "@app/ui";

type Pending = { run: (code: string) => Promise<unknown>; resolve: (v: unknown) => void; reject: (e: unknown) => void };

export function useWithCode(): { withCode: <T>(run: (code?: string) => Promise<T>) => Promise<T>; prompt: ReactNode } {
  const me = useMe();
  const [open, setOpen] = useState(false);
  const pending = useRef<Pending | null>(null);
  const [code, setCode] = useState("");
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reset = () => {
    setOpen(false);
    setCode("");
    setSentTo(null);
    setError(null);
    pending.current = null;
  };

  function withCode<T>(run: (code?: string) => Promise<T>): Promise<T> {
    return run(undefined).catch((err) => {
      if (!(err instanceof ApiError && err.status === 428)) throw err;
      return new Promise<T>((resolve, reject) => {
        pending.current = { run, resolve: resolve as (v: unknown) => void, reject };
        setOpen(true);
      });
    });
  }

  const cancel = () => {
    pending.current?.reject(new ApiError(499, "Not confirmed: nothing was changed."));
    reset();
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!pending.current) return;
    setBusy(true);
    setError(null);
    try {
      const result = await pending.current.run(code.trim());
      pending.current.resolve(result);
      reset();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const app = !!me.data?.two_step;
  const prompt = (
    <Modal
      open={open}
      onClose={cancel}
      title="Confirm with your code"
      description={
        app
          ? "This changes another admin's access or sign-in, so it takes a current code from your authenticator app."
          : "This changes another admin's access or sign-in. You have no authenticator app yet, so we email a code to your staff address."
      }
    >
      <form onSubmit={submit}>
        {!app && (
          <div className="mb-3 flex items-center gap-3">
            <Button
              size="sm"
              onClick={() =>
                actions.emailCode("confirm").then(
                  (r) => setSentTo(r.to),
                  (err) => setError(errorText(err)),
                )
              }
            >
              {sentTo ? "Send a new code" : "Email me a code"}
            </Button>
            {sentTo && <span className="text-[13px] text-mute">Sent to {sentTo}</span>}
          </div>
        )}
        <Field label={app ? "A code from your authenticator app" : "The code we emailed you"}>
          <Input autoComplete="one-time-code" autoFocus required minLength={6} maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} />
        </Field>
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
  return { withCode, prompt };
}
