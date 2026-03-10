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
  ptr_verified: boolean;
  mta_sts_verified: boolean;
  tls_rpt_verified: boolean;
  dns_records: DnsRecord[];
  catch_all_address: string | null;
  postmaster_mailbox_id: string | null;
  abuse_mailbox_id: string | null;
  created_at: string;
  updated_at: string;
}

export type DnsRecordStatus = "ok" | "missing" | "mismatch" | "misconfigured";

export interface DnsRecordEntry {
  type: string;
  host: string;
  expected: string;
  current: string | null;
  status: DnsRecordStatus;
  informational: boolean;
  optional: boolean;
  raw_override: boolean;
}

export interface DnsGuideResponse {
  records: DnsRecordEntry[];
}

export interface CreateDomainPayload {
  name: string;
}

export interface VerifyDomainResult {
  mx_verified: boolean;
  spf_verified: boolean;
  dkim_verified: boolean;
  dmarc_verified: boolean;
  ptr_verified: boolean;
  mta_sts_verified: boolean;
  tls_rpt_verified: boolean;
  dns_records: DnsRecord[];
}

export interface SetCatchAllPayload {
  domainId: string;
  address: string;
}

// --- Helpers ---

function normalizeDomain(d: Record<string, unknown>): Domain {
  return {
    id: (d.id ?? "") as string,
    name: (d.name ?? "") as string,
    is_active: (d.is_active ?? true) as boolean,
    mx_verified: (d.mx_verified ?? false) as boolean,
    spf_verified: (d.spf_verified ?? false) as boolean,
    dkim_verified: (d.dkim_verified ?? false) as boolean,
    dmarc_verified: (d.dmarc_verified ?? false) as boolean,
    ptr_verified: (d.ptr_verified ?? false) as boolean,
    mta_sts_verified: (d.mta_sts_verified ?? false) as boolean,
    tls_rpt_verified: (d.tls_rpt_verified ?? false) as boolean,
    dns_records: (d.dns_records ?? []) as DnsRecord[],
    catch_all_address: (d.catch_all_address ?? null) as string | null,
    postmaster_mailbox_id: (d.postmaster_mailbox_id ?? null) as string | null,
    abuse_mailbox_id: (d.abuse_mailbox_id ?? null) as string | null,
    created_at: (d.created_at ?? "") as string,
    updated_at: (d.updated_at ?? "") as string,
  };
}

// --- Hooks ---

export function useDomains() {
  return useQuery<Domain[]>({
    queryKey: ["domains"],
    queryFn: async () => {
      const { data } = await client.get("/api/domains");
      const items = data as Record<string, unknown>[];
      return items.map(normalizeDomain);
    },
  });
}

export function useDomain(id: string | undefined) {
  return useQuery<Domain>({
    queryKey: ["domains", id],
    queryFn: async () => {
      const { data } = await client.get(`/api/domains/${id}`);
      return normalizeDomain(data as Record<string, unknown>);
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
      const { data } = await client.post<VerifyDomainResult>(`/api/domains/${id}/verify`);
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

export function useDeleteDomain() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (domainId: string) => {
      await client.delete(`/api/domains/${domainId}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["domains"] });
    },
  });
}

export function useDnsGuide(domainId: string) {
  return useQuery<DnsGuideResponse>({
    queryKey: ["domains", domainId, "dns-guide"],
    queryFn: async () => {
      const { data } = await client.get<DnsGuideResponse>(`/api/domains/${domainId}/dns-guide`);
      return data;
    },
    enabled: !!domainId,
  });
}

// --- Per-domain DNS Override Types ---

export interface DomainDnsOverride {
  id: string;
  domain_id: string;
  dkim_record_type: string | null;
  dkim_cname_target: string | null;
  spf_extra_includes: string | null;
  dmarc_policy: string | null;
  dmarc_sp: string | null;
  dmarc_pct: number | null;
  dmarc_rua: string | null;
  dmarc_ruf: string | null;
  dmarc_adkim: string | null;
  dmarc_aspf: string | null;
  dmarc_fo: string | null;
  dmarc_rf: string | null;
  dmarc_ri: number | null;
  mta_sts_mode: string | null;
  tls_rpt_rua: string | null;
  raw_spf: string | null;
  raw_dkim: string | null;
  raw_dmarc: string | null;
  raw_mta_sts: string | null;
  raw_tls_rpt: string | null;
  use_global_defaults: boolean;
  created_at: string;
  updated_at: string;
}

export interface DomainDnsOverridePayload {
  dkim_record_type?: string | null;
  dkim_cname_target?: string | null;
  spf_extra_includes?: string | null;
  dmarc_policy?: string | null;
  dmarc_sp?: string | null;
  dmarc_pct?: number | null;
  dmarc_rua?: string | null;
  dmarc_ruf?: string | null;
  dmarc_adkim?: string | null;
  dmarc_aspf?: string | null;
  dmarc_fo?: string | null;
  dmarc_rf?: string | null;
  dmarc_ri?: number | null;
  mta_sts_mode?: string | null;
  tls_rpt_rua?: string | null;
  raw_spf?: string | null;
  raw_dkim?: string | null;
  raw_dmarc?: string | null;
  raw_mta_sts?: string | null;
  raw_tls_rpt?: string | null;
  use_global_defaults?: boolean;
}

// --- Per-domain DNS Override Hooks ---

export function useDnsOverrides(domainId: string) {
  return useQuery<DomainDnsOverride | null>({
    queryKey: ["domains", domainId, "dns-overrides"],
    queryFn: async () => {
      try {
        const { data } = await client.get<DomainDnsOverride>(
          `/api/domains/${domainId}/dns-overrides`,
        );
        return data;
      } catch (err: unknown) {
        const axiosErr = err as { response?: { status?: number } };
        if (axiosErr.response?.status === 404) return null;
        throw err;
      }
    },
    enabled: !!domainId,
  });
}

export function useUpsertDnsOverrides() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      domainId,
      payload,
    }: {
      domainId: string;
      payload: DomainDnsOverridePayload;
    }): Promise<DomainDnsOverride> => {
      const { data } = await client.put<DomainDnsOverride>(
        `/api/domains/${domainId}/dns-overrides`,
        payload,
      );
      return data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: ["domains", variables.domainId, "dns-overrides"],
      });
      queryClient.invalidateQueries({
        queryKey: ["domains", variables.domainId, "dns-guide"],
      });
    },
  });
}

export function useDeleteDnsOverrides() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (domainId: string) => {
      await client.delete(`/api/domains/${domainId}/dns-overrides`);
    },
    onSuccess: (_data, domainId) => {
      queryClient.invalidateQueries({
        queryKey: ["domains", domainId, "dns-overrides"],
      });
      queryClient.invalidateQueries({
        queryKey: ["domains", domainId, "dns-guide"],
      });
    },
  });
}

// --- Domain Routing Types ---

export interface DomainRoutingResponse {
  postmaster_mailbox_id: string | null;
  postmaster_address: string | null;
  abuse_mailbox_id: string | null;
  abuse_address: string | null;
  catch_all_mailbox_id: string | null;
  catch_all_address: string | null;
}

export interface DomainRoutingPayload {
  postmaster_mailbox_id: string | null;
  abuse_mailbox_id: string | null;
  catch_all_mailbox_id: string | null;
}

// --- Domain Routing Hooks ---

export function useDomainRouting(domainId: string) {
  return useQuery<DomainRoutingResponse>({
    queryKey: ["domains", domainId, "routing"],
    queryFn: async () => {
      const { data } = await client.get<DomainRoutingResponse>(`/api/domains/${domainId}/routing`);
      return data;
    },
    enabled: !!domainId,
  });
}

export function useUpdateDomainRouting() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      domainId,
      payload,
    }: {
      domainId: string;
      payload: DomainRoutingPayload;
    }): Promise<DomainRoutingResponse> => {
      const { data } = await client.put<DomainRoutingResponse>(
        `/api/domains/${domainId}/routing`,
        payload,
      );
      return data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: ["domains", variables.domainId, "routing"],
      });
      queryClient.invalidateQueries({ queryKey: ["domains"] });
    },
  });
}
