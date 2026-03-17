import { AlertCircle, Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useQueueMessages } from "@/api/hooks/useQueue";
import DataTable from "@/components/DataTable";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

function statusColor(status: string): string {
  switch (status) {
    case "sent":
      return "border-emerald-600/30 bg-emerald-500/10 text-emerald-600";
    case "sending":
      return "border-blue-600/30 bg-blue-500/10 text-blue-600";
    case "pending":
      return "border-amber-600/30 bg-amber-500/10 text-amber-600";
    case "deferred":
      return "border-amber-600/30 bg-amber-500/10 text-amber-600";
    case "failed":
      return "border-red-600/30 bg-red-500/10 text-red-600";
    default:
      return "text-muted-foreground";
  }
}

function formatDate(dateStr: string): string {
  const d = new Date(dateStr);
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export default function SentHistory() {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState("sent");
  const [search, setSearch] = useState("");

  const { data, isLoading, isError } = useQueueMessages({
    page,
    page_size: 25,
    status: statusFilter || undefined,
  });

  const filtered = data?.items.filter(
    (msg) =>
      !search ||
      msg.sender.toLowerCase().includes(search.toLowerCase()) ||
      msg.recipient.toLowerCase().includes(search.toLowerCase()) ||
      msg.subject.toLowerCase().includes(search.toLowerCase()),
  );

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-8 w-8 animate-spin" />
      </div>
    );
  }

  if (isError) {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertDescription>{t("common.error")}</AlertDescription>
      </Alert>
    );
  }

  return (
    <div>
      <h1 className="text-xl font-bold mb-3">
        {t("admin.delivery.sentHistory")}
      </h1>

      <div className="flex items-center gap-3 mb-3">
        <Input
          placeholder={t("admin.delivery.searchPlaceholder")}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="max-w-[250px]"
        />
        <Select value={statusFilter || "__all__"} onValueChange={(val) => { setStatusFilter(val === "__all__" || val === null ? "" : val); setPage(1); }} items={{ __all__: t("queue.allStatuses"), sent: t("queue.sent"), sending: t("queue.sending") }}>
          <SelectTrigger className="max-w-[150px]">
            <SelectValue placeholder={t("queue.allStatuses")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="sent">{t("queue.sent")}</SelectItem>
            <SelectItem value="sending">{t("queue.sending")}</SelectItem>
            <SelectItem value="__all__">{t("queue.allStatuses")}</SelectItem>
          </SelectContent>
        </Select>
      </div>

      <DataTable>
          <TableHeader>
            <TableRow>
              <TableHead>{t("queue.sender")}</TableHead>
              <TableHead>{t("queue.recipient")}</TableHead>
              <TableHead>{t("queue.subject")}</TableHead>
              <TableHead>{t("queue.status")}</TableHead>
              <TableHead>{t("queue.createdAt")}</TableHead>
              <TableHead>{t("admin.delivery.deliveredAt")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {filtered?.length === 0 && (
              <TableRow>
                <TableCell colSpan={6}>
                  <p className="text-sm text-muted-foreground text-center py-4">
                    {t("queue.noMessages")}
                  </p>
                </TableCell>
              </TableRow>
            )}
            {filtered?.map((msg) => (
              <TableRow key={msg.id}>
                <TableCell className="text-xs max-w-[180px] truncate" title={msg.sender}>
                  {msg.sender}
                </TableCell>
                <TableCell className="text-xs max-w-[180px] truncate" title={msg.recipient}>
                  {msg.recipient}
                </TableCell>
                <TableCell className="text-xs max-w-[200px] truncate" title={msg.subject}>
                  {msg.subject}
                </TableCell>
                <TableCell>
                  <Badge variant="outline" className={`${statusColor(msg.status)} text-[10px]`}>
                    {t(`queue.${msg.status}`)}
                  </Badge>
                </TableCell>
                <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                  {formatDate(msg.created_at)}
                </TableCell>
                <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                  {formatDate(msg.updated_at)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
      </DataTable>

      {data && data.total_pages > 1 && (
        <div className="flex items-center justify-center mt-3 gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            disabled={page <= 1}
          >
            {t("common.prev")}
          </Button>
          <span className="text-xs">
            {page} / {data.total_pages}
          </span>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
            disabled={page >= data.total_pages}
          >
            {t("common.next")}
          </Button>
        </div>
      )}
    </div>
  );
}
