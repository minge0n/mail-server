import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import client from "../client";

interface ConfigEntry {
  namespace: string;
  key: string;
  value: unknown;
  updated_at: string;
}

interface UpdateConfigPayload {
  namespace: string;
  key: string;
  value: unknown;
}

export function useConfigNamespace(namespace: string) {
  return useQuery<ConfigEntry[]>({
    queryKey: ["config", namespace],
    queryFn: async () => {
      const { data } = await client.get<ConfigEntry[]>(
        `/api/config/${namespace}`,
      );
      return data;
    },
    enabled: !!namespace,
  });
}

export function useUpdateConfig() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ namespace, key, value }: UpdateConfigPayload) => {
      const { data } = await client.put(`/api/config/${namespace}/${key}`, {
        value,
      });
      return data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: ["config", variables.namespace],
      });
    },
  });
}
