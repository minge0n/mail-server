import { useQuery } from "@tanstack/react-query";
import client from "../client";

export interface PortalMailboxCapabilities {
  can_read: boolean;
  can_send: boolean;
  can_manage: boolean;
  can_view_history: boolean;
  can_view_delivery_log: boolean;
  can_view_audit: boolean;
}

export interface PortalMailbox {
  id: string;
  address: string;
  type: string;
  domain_name: string;
  quota_bytes: number;
  used_bytes: number;
  is_active: boolean;
  access_type: "owner" | "delegated";
  capabilities: PortalMailboxCapabilities;
}

export interface HistoryEntry {
  id: string;
  from: string;
  to: string;
  subject: string;
  date: string;
  size: number;
  flags: Array<string>;
  delivery_status: string | null;
}

export interface PaginatedHistory {
  items: Array<HistoryEntry>;
  total: number;
  page: number;
  page_size: number;
}

export interface DeliveryLogEntry {
  id: string;
  recipient: string;
  status: string;
  error_message: string | null;
  retry_count: number;
  last_attempt: string | null;
  created_at: string;
}

export interface PaginatedDeliveryLog {
  items: Array<DeliveryLogEntry>;
  total: number;
  page: number;
  page_size: number;
}

export function useMyMailboxes() {
  return useQuery<Array<PortalMailbox>>({
    queryKey: ["portal", "mailboxes"],
    queryFn: async () => {
      const { data } = await client.get<Array<PortalMailbox>>("/api/me/mailboxes");

      return data;
    },
  });
}

export function useMailboxInbox(mailboxId: string, page: number = 1) {
  return useQuery<PaginatedHistory>({
    queryKey: ["portal", "mailboxes", mailboxId, "inbox", page],
    queryFn: async () => {
      const { data } = await client.get(`/api/me/mailboxes/${mailboxId}/history/inbox`, {
        params: { page, page_size: 20 },
      });

      return data as PaginatedHistory;
    },
    enabled: mailboxId.length > 0,
  });
}

export function useMailboxSent(mailboxId: string, page: number = 1) {
  return useQuery<PaginatedHistory>({
    queryKey: ["portal", "mailboxes", mailboxId, "sent", page],
    queryFn: async () => {
      const { data } = await client.get(`/api/me/mailboxes/${mailboxId}/history/sent`, {
        params: { page, page_size: 20 },
      });

      return data as PaginatedHistory;
    },
    enabled: mailboxId.length > 0,
  });
}

export function useMailboxDeliveryLog(mailboxId: string, page: number = 1) {
  return useQuery<PaginatedDeliveryLog>({
    queryKey: ["portal", "mailboxes", mailboxId, "delivery-log", page],
    queryFn: async () => {
      const { data } = await client.get(`/api/me/mailboxes/${mailboxId}/delivery-log`, {
        params: { page, page_size: 20 },
      });

      return data as PaginatedDeliveryLog;
    },
    enabled: mailboxId.length > 0,
  });
}
