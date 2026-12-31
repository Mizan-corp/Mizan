// The supplier of an order that has none: one of the shop's, or a new one by name.
import { useId, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { latinDigits } from "@/lib/format";
import { Input } from "@/components/ui";
import { findParties, PartyPicker } from "@app/components/PartyPicker";
import { useErpText } from "@app/lib/erpStrings";
import "../purchasesStrings";
import "../receiveStrings";

const NEW = "new";
const plain = (name: string) => name.trim().replace(/\s+/g, " ").toLocaleLowerCase();
/** Written either way, as the server's search reads it: «أحمد» and «احمد», «مكتبة» and «مكتبه». */
const eitherWay = (name: string) => latinDigits(plain(name)).replace(/[أإآ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه");

/** What was chosen, and `save`: its supplier's id, added now when the name is a new one. */
export function useSupplierChoice() {
  const qc = useQueryClient();
  const [picked, setPicked] = useState<{ id: string; name: string } | null>(null);
  const [name, setName] = useState("");
  const adding = picked?.id === NEW;
  const save = async (): Promise<string> => {
    if (picked && !adding) return picked.id;
    // One the shop has already isn't added again, however far down the list they are.
    const alike = (await findParties("supplier", name.trim(), 1000)).filter((s) => eitherWay(s.name) === eitherWay(name));
    const known = alike.find((s) => plain(s.name) === plain(name)) ?? alike[0];
    const supplier = known ?? (await api.post<{ id: string }>("/suppliers", { name: name.trim() }));
    if (!known) await qc.invalidateQueries({ queryKey: ["party-picker", "supplier"] });
    setPicked({ id: supplier.id, name: known?.name ?? name.trim() }); // trying again after a failure never adds them twice
    return supplier.id;
  };
  return { picked, setPicked, name, setName, save, adding, ready: adding ? !!name.trim() : !!picked, clear: () => { setPicked(null); setName(""); } };
}

export function SupplierField({ choice }: { choice: ReturnType<typeof useSupplierChoice> }) {
  const { t } = useErpText();
  const field = useId();
  const { picked, setPicked, name, setName, adding } = choice;
  return (
    <div className="grid items-start gap-3 sm:grid-cols-2">
      <div>
        <label htmlFor={field} className="mb-1 block text-xs font-semibold text-muted">{t("المورد")}</label>
        <PartyPicker id={field} kind="supplier" picked={picked && { ...picked, name: adding ? t("مورد جديد") : picked.name }} onPick={setPicked}
          add={{ words: t("مورد جديد"), run: (typed) => { setPicked({ id: NEW, name: "" }); if (typed) setName(typed); } }} />
      </div>
      {adding && (
        <div>
          <label htmlFor={`${field}-name`} className="mb-1 block text-xs font-semibold text-muted">{t("اسم المورد الجديد")}</label>
          <Input id={`${field}-name`} className="h-11 sm:h-9" autoFocus maxLength={128} value={name} onChange={(e) => setName(e.target.value)} />
        </div>
      )}
    </div>
  );
}
