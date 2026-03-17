import { AlertCircle, Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useDeleteMessage, useQueueMessages, useRetryMessage } from "@/api/hooks/useQueue";
import DataTable from "@/components/DataTable";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { toast } from "sonner";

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

export default function FailureLog() {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");

  const { data, isLoading, isError } = useQueueMessages({
    page,
    page_size: 25,
    status: "failed",
  });

  const retryMessage = useRetryMessage();
  const deleteMessage = useDeleteMessage();

  const filtered = data?.items.filter(
    (msg) =>
      !search ||
      msg.sender.toLowerCase().includes(search.toLowerCase()) ||
      msg.recipient.toLowerCase().includes(search.toLowerCase()) ||
      msg.subject.toLowerCase().includes(search.toLowerCase()) ||
      (msg.error_message ?? "").toLowerCase().includes(search.toLowerCase()),
  );

  const handleRetry = (id: string) => {
    retryMessage.mutate(id, {
      onSuccess: () => {
        toast.success(t("queue.retrySuccess"));
      },
      onError: () => {
        toast.error(t("common.error"));
      },
    });
  };

  const handleDelete = (id: string) => {
    deleteMessage.mutate(id, {
      onSuccess: () => {
        toast.success(t("queue.deleteSuccess"));
      },
    });
  };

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
        {t("admin.delivery.failureLog")}
      </h1>

      <div className="mb-3">
        <Input
          placeholder={t("admin.delivery.searchPlaceholder")}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="max-w-[300px]"
        />
      </div>

      <DataTable>
          <TableHeader>
            <TableRow>
              <TableHead>{t("queue.sender")}</TableHead>
              <TableHead>{t("queue.recipient")}</TableHead>
              <TableHead>{t("queue.subject")}</TableHead>
              <TableHead>{t("queue.retries")}</TableHead>
              <TableHead>{t("admin.delivery.errorMessage")}</TableHead>
              <TableHead>{t("queue.createdAt")}</TableHead>
              <TableHead>{t("queue.actions")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {filtered?.length === 0 && (
              <TableRow>
                <TableCell colSpan={7}>
                  <p className="text-sm text-muted-foreground text-center py-4">
                    {t("admin.delivery.noFailures")}
                  </p>
                </TableCell>
              </TableRow>
            )}
            {filtered?.map((msg) => (
              <TableRow key={msg.id}>
                <TableCell className="text-xs max-w-[160px] truncate" title={msg.sender}>
                  {msg.sender}
                </TableCell>
                <TableCell className="text-xs max-w-[160px] truncate" title={msg.recipient}>
                  {msg.recipient}
                </TableCell>
                <TableCell className="text-xs max-w-[180px] truncate" title={msg.subject}>
                  {msg.subject}
                </TableCell>
                <TableCell>
                  <Badge variant="outline" className="border-red-600/30 bg-red-500/10 text-red-600 text-[10px]">
                    {msg.retry_count}
                  </Badge>
                </TableCell>
                <TableCell className="max-w-[220px]">
                  <Tooltip>
                    <TooltipTrigger>
                      <code className="block rounded bg-muted px-1 py-0.5 text-[10px] font-mono text-red-600 truncate max-w-[220px]">
                        {msg.error_message ?? "---"}
                      </code>
                    </TooltipTrigger>
                    <TooltipContent>
                      {msg.error_message ?? ""}
                    </TooltipContent>
                  </Tooltip>
                </TableCell>
                <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                  {formatDate(msg.created_at)}
                </TableCell>
                <TableCell>
                  <div className="flex items-center gap-1">
                    <Button
                      variant="outline"
                      size="sm"
                      className=""
                      onClick={() => handleRetry(msg.id)}
                      disabled={retryMessage.isPending}
                    >
                      {retryMessage.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                      {t("queue.retry")}
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      className=""
                      onClick={() => handleDelete(msg.id)}
                      disabled={deleteMessage.isPending}
                    >
                      {deleteMessage.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                      {t("common.delete")}
                    </Button>
                  </div>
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
