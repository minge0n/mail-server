import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import client from "../client";

interface ApiKey {
  id: string;
  name: string;
  key_prefix: string;
  allowed_protocols: string[];
  last_used_at: string | null;
  is_active: boolean;
  created_at: string;
  expires_at: string | null;
}

interface CreateApiKeyPayload {
  name: string;
  allowed_protocols: string[];
  expires_at?: string | null;
}

interface CreateApiKeyResponse extends ApiKey {
  key: string;
}

export function useApiKeys() {
  return useQuery<ApiKey[]>({
    queryKey: ["apiKeys"],
    queryFn: async () => {
      const { data } = await client.get<ApiKey[]>("/api/me/apikeys");
      return data;
    },
  });
}

export function useCreateApiKey() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (
      payload: CreateApiKeyPayload,
    ): Promise<CreateApiKeyResponse> => {
      const { data } = await client.post<CreateApiKeyResponse>(
        "/api/me/apikeys",
        payload,
      );
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["apiKeys"] });
    },
  });
}

export function useRevokeApiKey() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (id: string) => {
      await client.delete(`/api/me/apikeys/${id}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["apiKeys"] });
    },
  });
}
