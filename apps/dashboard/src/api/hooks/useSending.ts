import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import client from "../client";

export interface StatsOverview {
  total_sent: number;
  total_delivered: number;
  total_bounced: number;
  total_failed: number;
  total_opened: number;
  total_clicked: number;
  delivery_rate: number;
  open_rate: number;
  click_rate: number;
}

export interface DailyStats {
  date: string;
  queued: number;
  delivered: number;
  bounced: number;
  failed: number;
  opened: number;
  clicked: number;
}

export interface StatsSummary {
  overview: StatsOverview;
  daily: DailyStats[];
}

export interface SendingEvent {
  id: string;
  message_id: string;
  event_type: string;
  recipient: string;
  tags: string[];
  metadata: Record<string, unknown>;
  created_at: string;
}

export function useStatsSummary(params: { domain_id?: string; days?: number; tag?: string } = {}) {
  return useQuery<StatsSummary>({
    queryKey: ["stats", "summary", params],
    queryFn: async () => {
      const { data } = await client.get<StatsSummary>("/api/stats/summary", { params });
      return data;
    },
  });
}

export function useSendingEvents(params: { domain_id?: string; event_type?: string; tag?: string; page?: number } = {}) {
  return useQuery<{ items: SendingEvent[]; total: number }>({
    queryKey: ["stats", "events", params],
    queryFn: async () => {
      const { data } = await client.get("/api/stats/events", { params });
      return data as { items: SendingEvent[]; total: number };
    },
  });
}

// --- Templates ---

export interface EmailTemplate {
  id: string;
  domain_id: string;
  name: string;
  description: string | null;
  subject: string | null;
  html_body: string | null;
  text_body: string | null;
  variables: string[];
  version: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export function useTemplates(domain_id?: string) {
  return useQuery<EmailTemplate[]>({
    queryKey: ["templates", domain_id],
    queryFn: async () => {
      const { data } = await client.get<EmailTemplate[]>("/api/templates", {
        params: domain_id ? { domain_id } : {},
      });
      return data;
    },
  });
}

export function useCreateTemplate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (payload: Partial<EmailTemplate> & { domain_id: string; name: string }) => {
      const { data } = await client.post<EmailTemplate>("/api/templates", payload);
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["templates"] }),
  });
}

export function useUpdateTemplate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: { id: string } & Partial<EmailTemplate>) => {
      const { data } = await client.patch<EmailTemplate>(`/api/templates/${id}`, payload);
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["templates"] }),
  });
}

export function useDeleteTemplate() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => { await client.delete(`/api/templates/${id}`); },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["templates"] }),
  });
}

// --- Suppressions ---

export interface Suppression {
  id: string;
  domain_id: string;
  address: string;
  type: string;
  reason: string | null;
  error_code: string | null;
  created_at: string;
}

export function useSuppressions(params: { domain_id?: string; type?: string; page?: number } = {}) {
  return useQuery<{ items: Suppression[]; total: number }>({
    queryKey: ["suppressions", params],
    queryFn: async () => {
      const { data } = await client.get("/api/suppressions", { params });
      return data as { items: Suppression[]; total: number };
    },
  });
}

export function useCreateSuppression() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (payload: { domain_id: string; address: string; type?: string; reason?: string }) => {
      const { data } = await client.post<Suppression>("/api/suppressions", payload);
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["suppressions"] }),
  });
}

export function useDeleteSuppression() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => { await client.delete(`/api/suppressions/${id}`); },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["suppressions"] }),
  });
}

// --- Webhooks ---

export interface WebhookConfig {
  id: string;
  domain_id: string;
  url: string;
  description: string | null;
  event_types: string[];
  is_active: boolean;
  created_at: string;
}

export function useWebhooks(domain_id?: string) {
  return useQuery<WebhookConfig[]>({
    queryKey: ["webhooks", domain_id],
    queryFn: async () => {
      const { data } = await client.get<WebhookConfig[]>("/api/webhooks", {
        params: domain_id ? { domain_id } : {},
      });
      return data;
    },
  });
}

export function useCreateWebhook() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (payload: { domain_id: string; url: string; event_types?: string[] }) => {
      const { data } = await client.post<WebhookConfig>("/api/webhooks", payload);
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["webhooks"] }),
  });
}

export function useDeleteWebhook() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => { await client.delete(`/api/webhooks/${id}`); },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["webhooks"] }),
  });
}

// --- Mailing Lists ---

export interface MailingListItem {
  id: string;
  domain_id: string;
  address: string;
  name: string;
  description: string | null;
  reply_preference: string;
  is_active: boolean;
  subscriber_count: number;
  created_at: string;
}

export function useMailingLists(domain_id?: string) {
  return useQuery<MailingListItem[]>({
    queryKey: ["mailing-lists", domain_id],
    queryFn: async () => {
      const { data } = await client.get<MailingListItem[]>("/api/lists", {
        params: domain_id ? { domain_id } : {},
      });
      return data;
    },
  });
}

export function useCreateMailingList() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (payload: { domain_id: string; address: string; name: string; description?: string }) => {
      const { data } = await client.post<MailingListItem>("/api/lists", payload);
      return data;
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["mailing-lists"] }),
  });
}

export function useDeleteMailingList() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => { await client.delete(`/api/lists/${id}`); },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["mailing-lists"] }),
  });
}
