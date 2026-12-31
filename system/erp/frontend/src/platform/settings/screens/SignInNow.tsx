import type { SettingsViewProps } from "@app/framework/settings/types";
import { lookOf } from "@app/platform/core/components/signin/looks";
import { SignInPreview } from "@app/platform/core/components/signin/SignInPreview";
import { useSignInPage } from "./signIn";

/** The staff's sign-in page on a phone, with what is on the settings page, saved or not. */
export default function SignInNow({ values }: SettingsViewProps) {
  return (
    <div className="mx-auto max-w-[23.5rem] overflow-hidden rounded-lg shadow-sm ring-1 ring-border">
      <SignInPreview look={lookOf(values["settings.login_look"])} {...useSignInPage(values)} wide={390} high={680} />
    </div>
  );
}
