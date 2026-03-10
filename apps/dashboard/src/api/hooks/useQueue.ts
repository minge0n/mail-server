import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import client from "../client";

// --- Types ---

export interface QueueStats {
  pending: number;
  sending: number;
  deferred: number;
  failed: number;
  sent: number;
}

export interface QueueMessage {
  id: string;
  sender: string;
  recipient: string;
  subject: string;
  status: "pending" | "sending" | "deferred" | "failed" | "sent";
  retry_count: number;
  next_retry_at: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface QueueMessagesParams {
  page?: number;
  page_size?: number;
  status?: string;
}

export interface PaginatedQueueMessages {
  items: QueueMessage[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

// --- Hooks ---

export function useQueueStats() {
  return useQuery<QueueStats>({
    queryKey: ["queue", "stats"],
    queryFn: async () => {
      const { data } = await client.get<QueueStats>("/api/queue/stats");
      return data;
    },
    refetchInterval: 10_000,
  });
}

export function useQueueMessages(params: QueueMessagesParams = {}) {
  return useQuery<PaginatedQueueMessages>({
    queryKey: ["queue", "messages", params],
    queryFn: async () => {
      const { data } = await client.get("/api/queue/messages", { params });

      if (Array.isArray(data)) {
        const items = data as QueueMessage[];
        return {
          items,
          total: items.length,
          page: params.page ?? 1,
          page_size: params.page_size ?? 20,
          total_pages: 1,
        };
      }

      const raw = data as Record<string, unknown>;
      return {
        items: (raw.items ?? []) as QueueMessage[],
        total: (raw.total ?? 0) as number,
        page: (raw.page ?? 1) as number,
        page_size: (raw.page_size ?? 20) as number,
        total_pages: (raw.total_pages ?? 1) as number,
      };
    },
    refetchInterval: 15_000,
  });
}

export function useRetryMessage() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (id: string) => {
      const { data } = await client.post(`/api/queue/messages/${id}/retry`);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["queue"] });
    },
  });
}

export function useDeleteMessage() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (id: string) => {
      await client.delete(`/api/queue/messages/${id}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["queue"] });
    },
  });
}

export function useFlushQueue() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const { data } = await client.post("/api/queue/flush");
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["queue"] });
    },
  });
}
