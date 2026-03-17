import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import client from "../client";

// --- Types ---

export interface OidcProvider {
  id: string;
  name: string;
  slug: string;
  issuer_url: string;
  discovery_url: string | null;
  client_id: string;
  scopes: string;
  is_active: boolean;
  display_order: number;
  created_at: string;
  updated_at: string;
}

export interface CreateOidcProviderPayload {
  name: string;
  slug: string;
  issuer_url: string;
  discovery_url?: string | null;
  client_id: string;
  client_secret: string;
  scopes?: string;
  is_active?: boolean;
  display_order?: number;
}

export interface UpdateOidcProviderPayload {
  id: string;
  name?: string;
  slug?: string;
  issuer_url?: string;
  discovery_url?: string | null;
  client_id?: string;
  client_secret?: string;
  scopes?: string;
  is_active?: boolean;
  display_order?: number;
}

// --- Hooks ---

export function useOidcProviders() {
  return useQuery<OidcProvider[]>({
    queryKey: ["oidc-providers"],
    queryFn: async () => {
      const { data } = await client.get<OidcProvider[]>("/api/oidc-providers");
      return data;
    },
  });
}

export function useCreateOidcProvider() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: CreateOidcProviderPayload): Promise<OidcProvider> => {
      const { data } = await client.post<OidcProvider>("/api/oidc-providers", payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["oidc-providers"] });
    },
  });
}

export function useUpdateOidcProvider() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ id, ...payload }: UpdateOidcProviderPayload): Promise<OidcProvider> => {
      const { data } = await client.patch<OidcProvider>(`/api/oidc-providers/${id}`, payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["oidc-providers"] });
    },
  });
}

export function useDeleteOidcProvider() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (id: string) => {
      await client.delete(`/api/oidc-providers/${id}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["oidc-providers"] });
    },
  });
}
