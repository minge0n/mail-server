import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import client from "../client";

// --- Types ---

export interface SamlProvider {
  id: string;
  name: string;
  slug: string;
  idp_entity_id: string;
  idp_sso_url: string;
  idp_slo_url: string | null;
  idp_x509_cert: string;
  sp_entity_id: string | null;
  sp_acs_url: string | null;
  sp_x509_cert: string | null;
  has_sp_private_key: boolean;
  attr_email: string;
  attr_name: string;
  attr_uid: string;
  is_active: boolean;
  display_order: number;
  want_assertions_signed: boolean;
  authn_requests_signed: boolean;
  created_at: string;
  updated_at: string;
}

export interface CreateSamlProviderPayload {
  name: string;
  slug: string;
  idp_entity_id: string;
  idp_sso_url: string;
  idp_slo_url?: string | null;
  idp_x509_cert: string;
  sp_entity_id?: string | null;
  sp_acs_url?: string | null;
  sp_x509_cert?: string | null;
  sp_private_key?: string | null;
  attr_email?: string;
  attr_name?: string;
  attr_uid?: string;
  is_active?: boolean;
  display_order?: number;
  want_assertions_signed?: boolean;
  authn_requests_signed?: boolean;
}

export interface UpdateSamlProviderPayload {
  name?: string;
  slug?: string;
  idp_entity_id?: string;
  idp_sso_url?: string;
  idp_slo_url?: string | null;
  idp_x509_cert?: string;
  sp_entity_id?: string | null;
  sp_acs_url?: string | null;
  sp_x509_cert?: string | null;
  sp_private_key?: string | null;
  attr_email?: string;
  attr_name?: string;
  attr_uid?: string;
  is_active?: boolean;
  display_order?: number;
  want_assertions_signed?: boolean;
  authn_requests_signed?: boolean;
}

export interface ImportMetadataPayload {
  name: string;
  slug: string;
  metadata_xml: string;
  is_active?: boolean;
  display_order?: number;
}

export interface SpMetadata {
  entity_id: string;
  acs_url: string;
  slo_url: string | null;
  x509_cert: string | null;
  metadata_xml: string;
}

export interface TestConfigResult {
  valid: boolean;
  errors: string[];
  warnings: string[];
  idp_entity_id: string | null;
  sp_entity_id: string | null;
  sso_url: string | null;
}

// --- Hooks ---

export function useSamlProviders() {
  return useQuery<SamlProvider[]>({
    queryKey: ["saml-providers"],
    queryFn: async () => {
      const { data } = await client.get<SamlProvider[]>("/api/saml-providers");
      return data;
    },
  });
}

export function useSamlProvider(id: string | undefined) {
  return useQuery<SamlProvider>({
    queryKey: ["saml-providers", id],
    queryFn: async () => {
      const { data } = await client.get<SamlProvider>(`/api/saml-providers/${id}`);
      return data;
    },
    enabled: !!id,
  });
}

export function useCreateSamlProvider() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: CreateSamlProviderPayload): Promise<SamlProvider> => {
      const { data } = await client.post<SamlProvider>("/api/saml-providers", payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["saml-providers"] });
    },
  });
}

export function useUpdateSamlProvider() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      id,
      ...payload
    }: UpdateSamlProviderPayload & { id: string }): Promise<SamlProvider> => {
      const { data } = await client.patch<SamlProvider>(`/api/saml-providers/${id}`, payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["saml-providers"] });
    },
  });
}

export function useDeleteSamlProvider() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (id: string) => {
      await client.delete(`/api/saml-providers/${id}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["saml-providers"] });
    },
  });
}

export function useImportSamlMetadata() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: ImportMetadataPayload): Promise<SamlProvider> => {
      const { data } = await client.post<SamlProvider>("/api/saml-providers/import-metadata", payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["saml-providers"] });
    },
  });
}

export function useSpMetadata(id: string | undefined) {
  return useQuery<SpMetadata>({
    queryKey: ["saml-providers", id, "sp-metadata"],
    queryFn: async () => {
      const { data } = await client.get<SpMetadata>(`/api/saml-providers/${id}/sp-metadata`);
      return data;
    },
    enabled: !!id,
  });
}

export function useTestSamlConfig() {
  return useMutation({
    mutationFn: async (id: string): Promise<TestConfigResult> => {
      const { data } = await client.post<TestConfigResult>(`/api/saml-providers/${id}/test-config`);
      return data;
    },
  });
}

export function useRegenerateSpCert() {
  const queryClient = useQueryClient();
  return useMutation<SamlProvider, Error, string>({
    mutationFn: async (id) => {
      const { data } = await client.post<SamlProvider>(
        `/api/saml-providers/${id}/sp-certificate/regenerate`,
      );
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["saml-providers"] });
    },
  });
}

export async function downloadSpCertificate(id: string, slug: string): Promise<void> {
  const response = await client.get(`/api/saml-providers/${id}/sp-certificate`, {
    responseType: "blob",
  });
  const url = window.URL.createObjectURL(new Blob([response.data]));
  const link = document.createElement("a");
  link.href = url;
  link.download = `sp-${slug}.crt`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}
