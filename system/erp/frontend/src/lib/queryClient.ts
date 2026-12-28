// The ERP's one React Query client: what the screens loaded, kept while the page is open.
import { QueryClient } from "@tanstack/react-query";
import { useAuth } from "@/stores/auth";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, staleTime: 30_000, refetchOnWindowFocus: false },
  },
});

/** Drops everything loaded when the person signs out or another one signs in: the next one on this page
 * must not see it. Returns the way to stop. */
export function forgetOnUserChange(): () => void {
  return useAuth.subscribe((now, before) => {
    if (before.user && now.user?.id !== before.user.id) queryClient.clear();
  });
}
