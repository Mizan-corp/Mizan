// The ERP's one React Query client: what the screens loaded, kept while the page is open.
import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/stores/auth";

/** A feature was turned off while its page was open: fetch again what is on, so the page's parts of it go. */
const onError = (error: unknown) => {
  if (error instanceof ApiError && (error.body as { code?: string } | undefined)?.code === "feature_off")
    void queryClient.invalidateQueries({ queryKey: ["role-screens"] });
};

export const queryClient: QueryClient = new QueryClient({
  queryCache: new QueryCache({ onError }),
  mutationCache: new MutationCache({ onError }),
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
