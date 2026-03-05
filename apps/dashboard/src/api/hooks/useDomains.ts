import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import client from "../client";

// --- Types ---

export interface DnsRecord {
  type: string;
  name: string;
  value: string;
  verified: boolean;
}

export interface Domain {
  id: string;
  name: string;
  is_active: boolean;
  mx_verified: boolean;
  spf_verified: boolean;
  dkim_verified: boolean;
  dmarc_verified: boolean;
  dns_records: DnsRecord[];
  catch_all_address: string | null;
  created_at: string;
  updated_at: string;
}

export interface CreateDomainPayload {
  name: string;
}

export interface VerifyDomainResult {
  mx_verified: boolean;
  spf_verified: boolean;
  dkim_verified: boolean;
  dmarc_verified: boolean;
  dns_records: DnsRecord[];
}

export interface SetCatchAllPayload {
  domainId: string;
  address: string;
}

// --- Hooks ---

export function useDomains() {
  return useQuery<Domain[]>({
    queryKey: ["domains"],
    queryFn: async () => {
      const { data } = await client.get<Domain[]>("/api/domains");
      return data;
    },
  });
}

export function useDomain(id: string | undefined) {
  return useQuery<Domain>({
    queryKey: ["domains", id],
    queryFn: async () => {
      const { data } = await client.get<Domain>(`/api/domains/${id}`);
      return data;
    },
    enabled: !!id,
  });
}

export function useCreateDomain() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: CreateDomainPayload): Promise<Domain> => {
      const { data } = await client.post<Domain>("/api/domains", payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["domains"] });
    },
  });
}

export function useVerifyDomain() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (id: string): Promise<VerifyDomainResult> => {
      const { data } = await client.post<VerifyDomainResult>(
        `/api/domains/${id}/verify`,
      );
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["domains"] });
    },
  });
}

export function useSetCatchAll() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ domainId, address }: SetCatchAllPayload) => {
      const { data } = await client.put(`/api/domains/${domainId}/catch-all`, {
        address,
      });
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["domains"] });
    },
  });
}

export function useDeleteCatchAll() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (domainId: string) => {
      await client.delete(`/api/domains/${domainId}/catch-all`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["domains"] });
    },
  });
}
