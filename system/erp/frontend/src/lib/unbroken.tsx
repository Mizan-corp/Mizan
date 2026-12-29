/** Text with the document numbers in it (INV-0012, MNT-0007) kept whole: a line breaks before one, never after its dash. */
export const unbroken = (text: string) => text.split(/([A-Z]+-\d+)/).map((part, i) => (i % 2 ? <span key={i} className="whitespace-nowrap">{part}</span> : part));
