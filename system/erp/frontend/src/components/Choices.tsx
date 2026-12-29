import { ToggleGroup, ToggleGroupItem } from "@/components/kit/toggle-group";

/** A few choices side by side, one picked. The picked one is quiet, so the screen's action is the only button in
 * the main colour. `onPick(null)`: the picked one was pressed again; ignore it when one must stay picked. */
export default function Choices<T extends string>({ label, labelledBy, picked, options, onPick }: {
  label?: string;
  labelledBy?: string;
  picked: T | null;
  options: { id: T; name: string; lang?: string; disabled?: boolean }[];
  onPick: (id: T | null) => void;
}) {
  return (
    <ToggleGroup variant="outline" spacing={2} className="flex-wrap" aria-label={label} aria-labelledby={labelledBy}
      value={picked === null ? [] : [picked]} onValueChange={(next) => onPick((next[0] as T | undefined) ?? null)}>
      {options.map((o) => (
        <ToggleGroupItem key={o.id} value={o.id} lang={o.lang} disabled={o.disabled} className="font-normal aria-pressed:border-primary aria-pressed:font-semibold pointer-coarse:h-11 pointer-coarse:px-4">
          {o.name}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  );
}
