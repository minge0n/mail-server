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

// --- Hooks ---

export function useMailboxes(params: MailboxesParams = {}) {
  return useQuery<PaginatedMailboxes>({
    queryKey: ["mailboxes", params],
    queryFn: async () => {
      const { data } = await client.get<PaginatedMailboxes>("/api/mailboxes", {
        params,
      });
      return data;
    },
  });
}

export function useMailbox(id: string | undefined) {
  return useQuery<Mailbox>({
    queryKey: ["mailboxes", id],
    queryFn: async () => {
      const { data } = await client.get<Mailbox>(`/api/mailboxes/${id}`);
      return data;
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
      const { data } = await client.patch<Mailbox>(
        `/api/mailboxes/${id}`,
        payload,
      );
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
      const { data } = await client.get<Delegate[]>(
        `/api/mailboxes/${mailboxId}/delegates`,
      );
      return data;
    },
    enabled: !!mailboxId,
  });
}

export function useGrantDelegate() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ mailboxId, ...payload }: GrantDelegatePayload) => {
      const { data } = await client.post(
        `/api/mailboxes/${mailboxId}/delegates`,
        payload,
      );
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
      await client.delete(
        `/api/mailboxes/${mailboxId}/delegates/${userId}`,
      );
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: ["mailboxes", variables.mailboxId, "delegates"],
      });
    },
  });
}
