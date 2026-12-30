import { businessName } from "@/lib/businessName";
import { useAuth } from "@/stores/auth";
import type { SettingValue } from "@app/framework/settings/types";
import { useErpText } from "@app/lib/erpStrings";
import { coloursOf } from "@app/platform/core/components/signin/looks";
import { COLOURS, peopleHere, type Person } from "@app/platform/core/components/signin/people";
import type { SignInShop } from "@app/platform/core/components/signin/SignInFrame";
import { useColoursOnPage } from "@app/platform/themes/data";
import "./settingsStrings";

/** The sign-in page as the settings on the page make it, saved or not. */
export function useSignInPage(values: Record<string, SettingValue>): { shop: SignInShop; people: Person[] } {
  const { t, en } = useErpText();
  const { primary } = useColoursOnPage(values);
  const tenant = useAuth((s) => s.tenant), user = useAuth((s) => s.user);
  const written = (key: string) => String(values[`settings.${key}`] ?? "");
  // This device's own names, or at least whoever is looking.
  const here = peopleHere(tenant?.id);
  return {
    shop: {
      name: businessName({ company_name_ar: written("name"), company_name_en: written("name_en") }, tenant?.name, !en) || t("ميزان"),
      logo: written("logo_url"), cover: written("login_cover_url"), title: written("login_title"), subtitle: written("login_subtitle"),
      support: written("login_support_contact"), credited: values["settings.login_show_powered_by"] !== false, colours: coloursOf(primary),
    },
    people: here.length || !user ? here
      : [{ username: user.username, name: user.full_name || user.username, role: user.acting_role?.name ?? "", role_en: user.acting_role?.name_en ?? undefined, colour: COLOURS[0] }],
  };
}
