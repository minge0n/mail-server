import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import client from "../client";

// --- Types ---

export interface EmailAlias {
  id: string;
  address: string;
  mailbox_id: string;
  mailbox_address: string;
  is_active: boolean;
  created_at: string;
}

export interface CreateAliasPayload {
  mailboxId: string;
  address: string;
}

export interface DeleteAliasPayload {
  mailboxId: string;
  aliasId: string;
}

export interface AliasResolution {
  alias_address: string;
  resolved_mailbox: string;
  mailbox_id: string;
}

// --- Hooks ---

export function useAliases(mailboxId: string | undefined) {
  return useQuery<EmailAlias[]>({
    queryKey: ["aliases", mailboxId],
    queryFn: async () => {
      const { data } = await client.get<EmailAlias[]>(
        `/api/mailboxes/${mailboxId}/aliases`,
      );
      return data;
    },
    enabled: !!mailboxId,
  });
}

export function useCreateAlias() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      mailboxId,
      address,
    }: CreateAliasPayload): Promise<EmailAlias> => {
      const { data } = await client.post<EmailAlias>(
        `/api/mailboxes/${mailboxId}/aliases`,
        { address },
      );
      return data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: ["aliases", variables.mailboxId],
      });
    },
  });
}

export function useDeleteAlias() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ mailboxId, aliasId }: DeleteAliasPayload) => {
      await client.delete(`/api/mailboxes/${mailboxId}/aliases/${aliasId}`);
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: ["aliases", variables.mailboxId],
      });
    },
  });
}

export function useResolveAlias(address: string) {
  return useQuery<AliasResolution>({
    queryKey: ["aliases", "resolve", address],
    queryFn: async () => {
      const { data } = await client.get<AliasResolution>(
        "/api/aliases/resolve",
        { params: { address } },
      );
      return data;
    },
    enabled: address.length > 0 && address.includes("@"),
  });
}
