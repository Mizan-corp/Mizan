/** A small picture of the app in a theme's colours: menu, page, a card and the main colour. */
export function ThemePicture({ swatches, radius }: { swatches: string[]; radius?: string }) {
  const [primary, background, sidebar, accent, card] = swatches;
  const r = radius ?? "0.75rem";
  return (
    <div aria-hidden className="flex h-20 overflow-hidden rounded-lg border border-border" style={{ background }}>
      <div className="w-1/4" style={{ background: sidebar }}>
        <div className="mx-2 mt-3 h-1.5 rounded-full opacity-70" style={{ background: primary }} />
        <div className="mx-2 mt-1.5 h-1.5 rounded-full opacity-30" style={{ background: card }} />
      </div>
      <div className="flex-1 space-y-1.5 p-2.5">
        <div className="h-7 border border-black/5 p-1.5" style={{ background: card, borderRadius: `calc(${r} * 0.6)` }}>
          <div className="h-1.5 w-2/3 rounded-full" style={{ background: accent }} />
        </div>
        <div className="h-4 w-16" style={{ background: primary, borderRadius: `calc(${r} * 0.5)` }} />
      </div>
    </div>
  );
}
