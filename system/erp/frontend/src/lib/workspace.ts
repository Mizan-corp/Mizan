import { useQuery } from "@tanstack/react-query";
import { REMEMBERED, remembered } from "@app/lib/connection";

/** A field's type (framework/fields.py TYPES; ERP-GAPS G4). */
export type FieldType = "text" | "long_text" | "number" | "money" | "date" | "bool" | "choice" | "multi_choice"
  | "reference" | "structured";
/** A choice: a plain value, or a value with its Arabic and English names. */
export type FieldOption = string | { value: string; label: string; label_en?: string };

/** A field the activity's variants or the workspace add to a record (ADR-006 phase 4). */
export interface FieldDef {
  key: string;
  label?: string;
  label_en?: string;
  type: FieldType;
  required?: boolean;
  options?: FieldOption[] | null;
  readonly?: boolean;
  searchable?: boolean;
  /** Shown as MASK to a role without the `privacy` permission; sending MASK back keeps it. */
  sensitive?: boolean;
  /** The permissions that open a sensitive value beside `privacy`, where its record gives it on its own. */
  opens_with?: string[];
  /** "closed": its record wipes it when it closes. */
  kept_until?: string;
  /** May be shown on the site. */
  public?: boolean;
  hidden?: boolean;
  source?: string;
}

/** What the server shows instead of a sensitive value. */
export const MASK = "••••";

export const optionValue = (o: FieldOption): string => (typeof o === "string" ? o : o.value);
export const optionLabel = (o: FieldOption, locale: "ar" | "en" = "ar"): string =>
  typeof o === "string" ? o : (locale === "en" && o.label_en) || o.label;

/** What the app adapts to: the workspace's activity, its variants, words and fields. */
export interface WorkspaceProfile {
  activity: string | null;
  activity_name: string | null;
  variants: Record<string, string>;
  terms: Record<string, string>;
  /** Per module, the defaults the activity's variant sets for its settings. */
  settings?: Record<string, Record<string, unknown>>;
  fields: Record<string, FieldDef[]>;
}

export function useWorkspaceProfile() {
  return useQuery({
    queryKey: ["workspace-profile"],
    queryFn: () => remembered<WorkspaceProfile>("/settings/workspace-profile"),
    staleTime: 5 * 60_000,
    ...REMEMBERED,
  });
}

/** Whether goods come into stock only with a batch number and an expiry date (a pharmacy): the server refuses them without. */
export const needsBatches = (profile: WorkspaceProfile | undefined): boolean => profile?.settings?.inventory?.batches_required === true;

/** The variant of a module this workspace runs ("standard" when the activity has none). */
export function variantOf(profile: WorkspaceProfile | undefined, module: string): string {
  return profile?.variants?.[module] ?? "standard";
}
