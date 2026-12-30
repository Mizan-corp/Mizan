import { useEffect } from "react";
import { create } from "zustand";

/** A page within a page (one of the things it lists, opened): on a phone the bar on top says its name and leads
 * back to the list. With an `intro` ("" for none to say) it takes the place of the page's own heading too. */
interface Place { title: string; back: string; intro?: string }

const place = create<{ place: Place | null }>(() => ({ place: null }));
export const usePlace = () => place((s) => s.place);

/** Says so while it's on the screen. `back`: the list's address, as "/settings/…". */
export function useWithin(title: string | undefined, back: string, intro?: string) {
  useEffect(() => {
    if (!title) return;
    place.setState({ place: { title, back, intro } });
    return () => place.setState({ place: null });
  }, [title, back, intro]);
}
