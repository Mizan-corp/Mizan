/** A name somebody typed, whole, on as many lines as it takes, and at the page's own side. `short`: two lines, cut at the name's own end. */
export const Name = ({ children, short }: { children: string; short?: boolean }) => (
  <span dir="auto" title={short ? children : undefined}
    className={`w-fit min-w-0 max-w-full break-words leading-snug [text-align:-webkit-match-parent] [text-align:match-parent] ${short ? "line-clamp-2 pb-[.15em]" : "block"}`}>{children}</span>
);
