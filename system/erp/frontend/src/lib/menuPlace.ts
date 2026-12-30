import { SHELL_VARIANTS } from "@app/framework/shellVariants";
import { useRoleScreens } from "@app/lib/nav";
import { type LayoutMode, useUiStore } from "@/stores/ui";

/** Where the menu is on this device: where the person put it, else where their activity's work starts with it. */
export function useMenuPlace(): LayoutMode {
  const chosen = useUiStore((s) => s.layoutMode);
  const usual = useRoleScreens().data?.shell;
  const own = typeof localStorage !== "undefined" && !!localStorage.getItem("mizan.layout");
  return !own && usual && SHELL_VARIANTS[usual] ? usual : chosen;
}
