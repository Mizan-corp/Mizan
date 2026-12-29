// Guides: the calls to /guides.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api";

export type RecordRef = { source: string; id: string };
export type GuideRecord = RecordRef & {
  kind: string; name: string; name_en: string; price: string | null; price_en: string | null; photo: string | null; on_site: boolean;
};
export type GuideCard = {
  id: string; title: string; title_en: string; photo_url: string | null; published: boolean; changed_at: string; record: GuideRecord | null;
};
export type Guide = GuideCard & { version: number; body: string; body_en: string; published_at: string | null; address: string | null };
export type Show = "all" | "published" | "drafts";
export type Guides = { items: GuideCard[]; counts: Record<Show, number>; address: string | null };
export type Source = { id: string; kind: string; name: string; name_en: string };
/** `services_have_button`: false when the live website has no request form, WhatsApp or phone to ask for a service on. */
export type Site = { languages: ("ar" | "en")[]; sources: Source[]; services_have_button: boolean };
/** Someone saved the guide after this form was opened. */
export type Changed = { version: number; changed_by: string | null; changed_at: string };
export type GuideIn = {
  title: string; title_en: string; body: string; body_en: string; photo_url: string | null; record: RecordRef | null;
  published: boolean; version?: number;
};
/** The form as it stands, in the language to see it in. */
export type PreviewIn = Omit<GuideIn, "published" | "version"> & { id: string | null; language: "ar" | "en"; published_at: string | null };

const KEY = "guides";

export const useGuides = (show: Show, q: string) =>
  useQuery({ queryKey: [KEY, "list", show, q], queryFn: () => api.get<Guides>("/guides", { show, q: q || undefined }), placeholderData: (old) => old });

export const useGuide = (id: string | null) =>
  // The form holds what is typed: it is read once, not again each time the window is looked at.
  useQuery({ queryKey: [KEY, "one", id], queryFn: () => api.get<Guide>(`/guides/${id}`), enabled: !!id, staleTime: Infinity, gcTime: 0, refetchOnWindowFocus: false });

// Asked again each time the form opens: the shop may have just added its number in the settings.
export const useSite = () => useQuery({ queryKey: [KEY, "site"], queryFn: () => api.get<Site>("/guides/site"), staleTime: 0 });

export const useRecords = (source: string, q: string) =>
  useQuery({ queryKey: [KEY, "records", source, q], queryFn: () => api.get<{ items: GuideRecord[] }>("/guides/records", { source, q: q || undefined }), enabled: !!source });

/** `data`: a PreviewIn as JSON, so the same form asks once. */
export const usePreview = (data: string) =>
  useQuery({ queryKey: [KEY, "preview", data], queryFn: () => api.post<{ html: string }>("/guides/preview", JSON.parse(data) as PreviewIn), staleTime: Infinity, gcTime: 0 });

function useRefresh() {
  const client = useQueryClient();
  return () => client.invalidateQueries({ queryKey: [KEY, "list"] });
}

export function useSaveGuide() {
  return useMutation({
    mutationFn: ({ id, data }: { id: string | null; data: GuideIn }) => (id ? api.put<Guide>(`/guides/${id}`, data) : api.post<Guide>("/guides", data)),
    onSuccess: useRefresh(),
  });
}

export function useDeleteGuide() {
  return useMutation({ mutationFn: ({ id, version }: { id: string; version: number }) => api.del(`/guides/${id}?version=${version}`), onSuccess: useRefresh() });
}

export function useSendPhoto() {
  return useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return api.postForm<{ url: string }>("/guides/photos", form);
    },
  });
}

/** What the server says when someone else saved first; null for any other refusal. */
export function changedSince(err: unknown): Changed | null {
  const detail = err instanceof ApiError && err.status === 409 ? (err.body as { detail?: Partial<Changed> } | undefined)?.detail : undefined;
  return detail && typeof detail === "object" && typeof detail.version === "number" ? (detail as Changed) : null;
}
