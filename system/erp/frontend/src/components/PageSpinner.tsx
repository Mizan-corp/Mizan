/** A screen's code is on its way, and there is nothing else to show meanwhile. */
export function PageSpinner() {
  return <div className="grid place-items-center p-16"><span className="h-6 w-6 animate-spin rounded-full border-2 border-brand border-t-transparent" /></div>;
}
