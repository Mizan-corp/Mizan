// What a module brings to the shop's site, in the site's menu with one press (/site/module-menu). The module's own screen
// draws it once it has something on the site: <MenuOffer address="guides" name={t("الأدلة")} />. It shows only while there
// is something to ask, to someone who can change the site, and a yes or a no is asked for once.
import { useEffect, useId, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { Button } from "@/components/kit/button";
import { ApiError, api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";

addErpStrings({
  "صفحة «{name}» مش في قائمة موقعك": "“{name}” isn't in your site's menu",
  "ضيفها عشان زوارك يلاقوها. بتظهر على طول.": "Add it so your visitors can find it. It shows at once.",
  "ضيفها للقائمة": "Add it to the menu",
  "لأ، شكراً": "No, thanks",
  "بنضيفها…": "Adding…",
  "«{name}» بقت في قائمة موقعك.": "“{name}” is in your site's menu now.",
  "القائمة مليانة، فـ«{name}» بقت في آخر الصفحة.": "The menu is full, so “{name}” is at the bottom of the page.",
  "تمام. لو غيّرت رأيك، ضيفها من «القائمة وآخر الصفحة» في موقعك.": "Fine. If you change your mind, add it from “Menu and page bottom” in your website.",
  "ما اتضافتش. جرّب تاني.": "It wasn't added. Try again.",
  "الصفحة دي في قائمة موقعك خلاص، أو مش ظاهرة على الموقع دلوقتي.": "This page is in your site's menu already, or isn't on the site now.",
});

type Answer = { where: "header" | "footer" | null };

export default function MenuOffer({ address, name }: { address: string; name: string }) {
  const { t, tf } = useErpText();
  const title = useId();
  const client = useQueryClient();
  const allowed = useAuth((s) => s.can)("site.design");
  const key = ["site", "module-menu", address];
  const path = `/site/module-menu/${address}`;
  const { data } = useQuery({ queryKey: key, enabled: allowed, retry: false, queryFn: () => api.get<{ offered: boolean }>(path) });
  const answer = useMutation({
    mutationFn: (add: boolean) => api.post<Answer>(path, { add }),
    onSuccess: () => client.setQueryData(key, { offered: false }),
  });
  const over = answer.error instanceof ApiError && answer.error.status === 409;
  // It comes after the press that published, at the end of a page that can be long, over a bar that stays at the bottom.
  const card = useRef<HTMLElement>(null);
  const asked = allowed && data?.offered === true;
  useEffect(() => { if (asked) card.current?.scrollIntoView({ block: "nearest" }); }, [asked]);

  const box = "flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card px-4 py-3";
  if (answer.isSuccess || over) {
    const where = answer.data?.where;
    return (
      <p role="status" className={`m-0 text-sm ${box}`}>
        {where && <Check className="size-4.5 shrink-0 text-success-ink" aria-hidden />}
        <span className="min-w-0 flex-1">
          {over ? answer.error?.message
            : where === "header" ? tf("«{name}» بقت في قائمة موقعك.", { name })
            : where === "footer" ? tf("القائمة مليانة، فـ«{name}» بقت في آخر الصفحة.", { name })
            : t("تمام. لو غيّرت رأيك، ضيفها من «القائمة وآخر الصفحة» في موقعك.")}
        </span>
      </p>
    );
  }
  if (!asked) return null;
  return (
    <section ref={card} aria-labelledby={title} className={`scroll-mb-28 ${box}`}>
      <div className="min-w-0 flex-1 basis-72">
        <h2 id={title} className="text-base font-semibold">{tf("صفحة «{name}» مش في قائمة موقعك", { name })}</h2>
        <p className="m-0 text-sm text-muted-foreground">{t("ضيفها عشان زوارك يلاقوها. بتظهر على طول.")}</p>
        {answer.isError && <p role="alert" className="m-0 mt-1 text-sm text-destructive-ink">{t("ما اتضافتش. جرّب تاني.")}</p>}
      </div>
      <div className="flex gap-2 max-sm:w-full">
        <Button type="button" className="h-11 max-sm:flex-1 md:h-10" disabled={answer.isPending} onClick={() => answer.mutate(true)}>
          {answer.isPending && answer.variables ? t("بنضيفها…") : t("ضيفها للقائمة")}
        </Button>
        <Button type="button" variant="ghost" className="h-11 max-sm:flex-1 md:h-10" disabled={answer.isPending} onClick={() => answer.mutate(false)}>{t("لأ، شكراً")}</Button>
      </div>
    </section>
  );
}
