// Renders a component that loads with React Query: a client of its own (or the one given, to come back
// to a screen), with no retries so an error shows at once.
import type { ReactElement } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";

export const testQueryClient = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

export function renderWithQuery(ui: ReactElement, client = testQueryClient()) {
  return render(ui, { wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> });
}
