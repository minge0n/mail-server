import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import client from "../client";

// --- Types ---

export interface Mailbox {
  id: string;
  address: string;
  domain_id: string;
  domain_name: string;
  owner_id: string | null;
  owner_email: string | null;
  type: "personal" | "shared" | "system";
  quota_bytes: number;
  used_bytes: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface MailboxesParams {
  page?: number;
  page_size?: number;
  domain_id?: string;
  type?: "personal" | "shared" | "system";
  search?: string;
}

export interface PaginatedMailboxes {
  items: Mailbox[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface CreateMailboxPayload {
  address: string;
  domain_id: string;
  type: "shared";
  quota_bytes?: number;
}

export interface UpdateMailboxPayload {
  id: string;
  quota_bytes?: number;
  is_active?: boolean;
}

export interface Delegate {
  user_id: string;
  user_email: string;
  permissions: string[];
  granted_at: string;
}

export interface GrantDelegatePayload {
  mailboxId: string;
  user_id: string;
  permissions: string[];
}

export interface RevokeDelegatePayload {
  mailboxId: string;
  userId: string;
}

// --- Helpers ---

function normalizeMailbox(m: Record<string, unknown>): Mailbox {
  return {
    id: (m.id ?? "") as string,
    address: (m.address ?? "") as string,
    domain_id: (m.domain_id ?? "") as string,
    domain_name: (m.domain_name ?? "") as string,
    owner_id: (m.owner_id ?? null) as string | null,
    owner_email: (m.owner_email ?? null) as string | null,
    type: (m.type ?? "personal") as "personal" | "shared" | "system",
    quota_bytes: (m.quota_bytes ?? 0) as number,
    used_bytes: (m.used_bytes ?? 0) as number,
    is_active: (m.is_active ?? true) as boolean,
    created_at: (m.created_at ?? "") as string,
    updated_at: (m.updated_at ?? "") as string,
  };
}

// --- Hooks ---

export function useMailboxes(params: MailboxesParams = {}) {
  return useQuery<PaginatedMailboxes>({
    queryKey: ["mailboxes", params],
    queryFn: async () => {
      const { data } = await client.get("/api/mailboxes", {
        params: {
          page: params.page,
          per_page: params.page_size,
          domain_id: params.domain_id,
          type: params.type,
        },
      });

      if (Array.isArray(data)) {
        const items = data.map((m: Record<string, unknown>) => normalizeMailbox(m));
        return {
          items,
          total: items.length,
          page: params.page ?? 1,
          page_size: params.page_size ?? 20,
          total_pages: 1,
        };
      }

      const raw = data as Record<string, unknown>;
      const rawItems = (raw.items ?? []) as Record<string, unknown>[];
      return {
        items: rawItems.map(normalizeMailbox),
        total: (raw.total ?? rawItems.length) as number,
        page: (raw.page ?? 1) as number,
        page_size: (raw.page_size ?? 20) as number,
        total_pages: (raw.total_pages ?? 1) as number,
      };
    },
  });
}

export function useMailbox(id: string | undefined) {
  return useQuery<Mailbox>({
    queryKey: ["mailboxes", id],
    queryFn: async () => {
      const { data } = await client.get(`/api/mailboxes/${id}`);
      return normalizeMailbox(data as Record<string, unknown>);
    },
    enabled: !!id,
  });
}

export function useCreateMailbox() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: CreateMailboxPayload): Promise<Mailbox> => {
      const { data } = await client.post<Mailbox>("/api/mailboxes", payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["mailboxes"] });
    },
  });
}

export function useUpdateMailbox() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ id, ...payload }: UpdateMailboxPayload): Promise<Mailbox> => {
      const { data } = await client.patch<Mailbox>(`/api/mailboxes/${id}`, payload);
      return data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ["mailboxes"] });
      queryClient.invalidateQueries({ queryKey: ["mailboxes", variables.id] });
    },
  });
}

export function useDeleteMailbox() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (id: string) => {
      await client.delete(`/api/mailboxes/${id}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["mailboxes"] });
    },
  });
}

export function useDelegates(mailboxId: string | undefined) {
  return useQuery<Delegate[]>({
    queryKey: ["mailboxes", mailboxId, "delegates"],
    queryFn: async () => {
      const { data } = await client.get<Delegate[]>(`/api/mailboxes/${mailboxId}/delegates`);
      return data;
    },
    enabled: !!mailboxId,
  });
}

export function useGrantDelegate() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ mailboxId, ...payload }: GrantDelegatePayload) => {
      const { data } = await client.post(`/api/mailboxes/${mailboxId}/delegates`, payload);
      return data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: ["mailboxes", variables.mailboxId, "delegates"],
      });
    },
  });
}

export function useRevokeDelegate() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ mailboxId, userId }: RevokeDelegatePayload) => {
      await client.delete(`/api/mailboxes/${mailboxId}/delegates/${userId}`);
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: ["mailboxes", variables.mailboxId, "delegates"],
      });
    },
  });
}

// --- User-scoped hooks ---

export interface MyMailbox {
  id: string;
  address: string;
  type: string;
  domain_name: string;
  quota_bytes: number;
  used_bytes: number;
  is_active: boolean;
}

export function useMyMailboxes() {
  return useQuery<MyMailbox[]>({
    queryKey: ["me", "mailboxes"],
    queryFn: async () => {
      const { data } = await client.get<MyMailbox[]>("/me/mailboxes");
      return data;
    },
  });
}
