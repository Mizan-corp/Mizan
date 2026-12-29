// The supplier of an order that has none: one of the shop's, or a new one by name.
import { useId, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Input, Select } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import { useSuppliers } from "./OrderForm";
import "../purchasesStrings";
import "../receiveStrings";

const NEW = "new";
const plain = (name: string) => name.trim().replace(/\s+/g, " ").toLocaleLowerCase();

/** What was chosen, and `save`: its supplier's id, added now when the name is a new one. */
export function useSupplierChoice() {
  const qc = useQueryClient();
  const suppliers = useSuppliers();
  const [id, setId] = useState("");
  const [name, setName] = useState("");
  const save = async (): Promise<string> => {
    if (id !== NEW) return id;
    const known = suppliers.data?.find((s) => plain(s.name) === plain(name));
    const supplier = known ?? (await api.post<{ id: string }>("/suppliers", { name: name.trim() }));
    if (!known) await qc.invalidateQueries({ queryKey: ["suppliers-list"] });
    setId(supplier.id); // trying again after a failure never adds them twice
    return supplier.id;
  };
  return { id, setId, name, setName, save, adding: id === NEW, ready: id === NEW ? !!name.trim() : !!id, clear: () => { setId(""); setName(""); }, suppliers };
}

export function SupplierField({ choice }: { choice: ReturnType<typeof useSupplierChoice> }) {
  const { t, lang } = useErpText();
  const field = useId();
  const { id, setId, name, setName, suppliers } = choice;
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div>
        <label htmlFor={field} className="mb-1 block text-xs font-semibold text-muted">{t("المورد")}</label>
        <Select id={field} className="h-11 sm:h-9" value={id} onChange={(e) => setId(e.target.value)} disabled={suppliers.isLoading}>
          <option value="">{t("اختار المورد")}</option>
          {suppliers.data?.map((s) => <option key={s.id} value={s.id} lang={lang(s.name)}>{s.name}</option>)}
          <option value={NEW}>{t("مورد جديد")}</option>
        </Select>
      </div>
      {id === NEW && (
        <div>
          <label htmlFor={`${field}-name`} className="mb-1 block text-xs font-semibold text-muted">{t("اسم المورد الجديد")}</label>
          <Input id={`${field}-name`} className="h-11 sm:h-9" autoFocus maxLength={128} value={name} onChange={(e) => setName(e.target.value)} />
        </div>
      )}
    </div>
  );
}
