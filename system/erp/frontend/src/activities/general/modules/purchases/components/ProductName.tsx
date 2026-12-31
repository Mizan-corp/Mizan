/** A product's name in the language it is written in, a code in it («M-21») never broken over two lines. */
export function ProductName({ name, lang }: { name: string; lang?: string }) {
  return <bdi lang={lang}>{name.split(/([A-Za-z0-9]+(?:[-/.][A-Za-z0-9]+)+)/).map((part, i) => (i % 2 && part.length <= 24 ? <span key={i} className="whitespace-nowrap">{part}</span> : part))}</bdi>;
}
