import { Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useDomains } from "@/api/hooks/useDomains";
import { useSendingEvents } from "@/api/hooks/useSending";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

const EVENT_TYPES = ["queued", "delivered", "bounced", "failed", "opened", "clicked", "complained"] as const;

function eventColor(type: string): string {
  switch (type) {
    case "delivered": return "text-emerald-600 border-emerald-200 bg-emerald-50";
    case "bounced": return "text-amber-600 border-amber-200 bg-amber-50";
    case "failed": return "text-red-600 border-red-200 bg-red-50";
    case "opened": return "text-blue-600 border-blue-200 bg-blue-50";
    case "clicked": return "text-purple-600 border-purple-200 bg-purple-50";
    case "complained": return "text-red-600 border-red-200 bg-red-50";
    default: return "";
  }
}

export default function Logs() {
  const { t } = useTranslation();
  const { data: domains } = useDomains();

  const [domainFilter, setDomainFilter] = useState<string>();
  const [eventType, setEventType] = useState<string>();
  const [page, setPage] = useState(1);

  const { data, isLoading } = useSendingEvents({
    domain_id: domainFilter,
    event_type: eventType,
    page,
  });

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const pageSize = 50;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <div>
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-xl font-bold">{t("logs.title")}</h1>
        <div className="flex items-center gap-2">
          <Select value={domainFilter ?? "__all"} onValueChange={(v) => { setDomainFilter(!v || v === "__all" ? undefined : v); setPage(1); }}>
            <SelectTrigger className="w-[180px]">
              <SelectValue placeholder={t("mailboxes.allDomains")} />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="__all">{t("mailboxes.allDomains")}</SelectItem>
              {domains?.map((d) => (
                <SelectItem key={d.id} value={d.id}>{d.name}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select value={eventType ?? "__all"} onValueChange={(v) => { setEventType(!v || v === "__all" ? undefined : v); setPage(1); }}>
            <SelectTrigger className="w-[150px]">
              <SelectValue placeholder={t("logs.allEvents")} />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="__all">{t("logs.allEvents")}</SelectItem>
              {EVENT_TYPES.map((et) => (
                <SelectItem key={et} value={et}>{t(`logs.event_${et}`)}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center py-10">
          <Loader2 className="h-8 w-8 animate-spin" />
        </div>
      ) : !items.length ? (
        <p className="text-sm text-muted-foreground py-8 text-center">{t("logs.empty")}</p>
      ) : (
        <>
          <div className="border border-border rounded-lg overflow-hidden">
            <table className="w-full text-sm">
              <thead className="bg-muted/50">
                <tr>
                  <th className="text-left px-4 py-2 font-medium">{t("logs.event")}</th>
                  <th className="text-left px-4 py-2 font-medium">{t("logs.recipient")}</th>
                  <th className="text-left px-4 py-2 font-medium">{t("logs.messageId")}</th>
                  <th className="text-left px-4 py-2 font-medium">{t("logs.tags")}</th>
                  <th className="text-left px-4 py-2 font-medium">{t("logs.timestamp")}</th>
                </tr>
              </thead>
              <tbody>
                {items.map((ev) => (
                  <tr key={ev.id} className="border-t border-border">
                    <td className="px-4 py-2">
                      <Badge variant="outline" className={eventColor(ev.event_type)}>
                        {ev.event_type}
                      </Badge>
                    </td>
                    <td className="px-4 py-2 font-mono text-xs">{ev.recipient}</td>
                    <td className="px-4 py-2 font-mono text-xs text-muted-foreground truncate max-w-[200px]">
                      {ev.message_id}
                    </td>
                    <td className="px-4 py-2">
                      {ev.tags.length > 0 ? (
                        <div className="flex flex-wrap gap-1">
                          {ev.tags.map((tag) => (
                            <Badge key={tag} variant="secondary" className="text-[10px]">{tag}</Badge>
                          ))}
                        </div>
                      ) : "—"}
                    </td>
                    <td className="px-4 py-2 text-muted-foreground">
                      {new Date(ev.created_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {totalPages > 1 && (
            <div className="flex items-center justify-center gap-2 mt-4">
              <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                {t("common.prev")}
              </Button>
              <span className="text-sm text-muted-foreground">{page} / {totalPages}</span>
              <Button variant="outline" size="sm" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>
                {t("common.next")}
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
