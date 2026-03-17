import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import client from "../client";

export interface UnsubscriptionItem {
  id: string;
  list_id: string;
  address: string;
  method: string | null;
  created_at: string;
}

export function useUnsubscribes(listId: string | undefined, page = 1) {
  return useQuery<UnsubscriptionItem[]>({
    queryKey: ["unsubscribes", listId, page],
    queryFn: async () => {
      if (!listId) return [];
      const { data } = await client.get<UnsubscriptionItem[]>(
        `/api/lists/${listId}/unsubscribes`,
        { params: { page } },
      );
      return data;
    },
    enabled: !!listId,
  });
}

export function useDeleteUnsubscription() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ listId, unsubId }: { listId: string; unsubId: string }) => {
      await client.delete(`/api/lists/${listId}/unsubscribes/${unsubId}`);
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["unsubscribes"] }),
  });
}
