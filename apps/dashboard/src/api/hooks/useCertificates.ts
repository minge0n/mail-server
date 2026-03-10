import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import client from "../client";

// --- Types ---

export interface Certificate {
  id: string;
  domain: string;
  issuer: "letsencrypt" | "manual";
  not_before: string;
  not_after: string;
  is_active: boolean;
  auto_renew: boolean;
  renewed_at: string | null;
  created_at: string;
}

export interface CertificateDetail extends Certificate {
  fullchain_pem: string;
}

export interface ChallengeInfo {
  id: string;
  token: string;
  status: "pending" | "valid" | "invalid";
  domains: string[];
}

export interface UploadCertificatePayload {
  fullchain_pem: string;
  privkey_pem: string;
}

export interface IssueCertificatePayload {
  domains: string[];
  auto_renew: boolean;
}

// --- Hooks ---

export function useCertificates() {
  return useQuery<Certificate[]>({
    queryKey: ["certificates"],
    queryFn: async () => {
      const { data } = await client.get<Certificate[]>("/api/certificates");
      return data;
    },
  });
}

export function useCertificate(id: string | undefined) {
  return useQuery<CertificateDetail>({
    queryKey: ["certificates", id],
    queryFn: async () => {
      const { data } = await client.get<CertificateDetail>(`/api/certificates/${id}`);
      return data;
    },
    enabled: !!id,
  });
}

export function useUploadCertificate() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: UploadCertificatePayload): Promise<Certificate> => {
      const { data } = await client.post<Certificate>("/api/certificates/upload", payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["certificates"] });
    },
  });
}

export function useIssueCertificate() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: IssueCertificatePayload): Promise<ChallengeInfo> => {
      const { data } = await client.post<ChallengeInfo>("/api/certificates/issue", payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["certificates"] });
    },
  });
}

export function useVerifyChallenge() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (id: string): Promise<Certificate> => {
      const { data } = await client.post<Certificate>(`/api/certificates/${id}/verify-challenge`);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["certificates"] });
    },
  });
}

export function useRenewCertificate() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (id: string): Promise<Certificate> => {
      const { data } = await client.post<Certificate>(`/api/certificates/${id}/renew`);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["certificates"] });
    },
  });
}

export function useDeleteCertificate() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (id: string): Promise<void> => {
      await client.delete(`/api/certificates/${id}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["certificates"] });
    },
  });
}
