import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import {
  useDeleteMessage,
  useFlushQueue,
  useQueueMessages,
  useQueueStats,
  useRetryMessage,
} from "@/api/hooks/useQueue";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

const statusColorMap: Record<string, string> = {
  pending: "border-amber-600/30 bg-amber-500/10 text-amber-600",
  sending: "border-blue-600/30 bg-blue-500/10 text-blue-600",
  deferred: "border-amber-600/30 bg-amber-500/10 text-amber-600",
  failed: "border-red-600/30 bg-red-500/10 text-red-600",
  sent: "border-emerald-600/30 bg-emerald-500/10 text-emerald-600",
};

export default function Queue() {
  const { t } = useTranslation();

  const { data: stats, isLoading: statsLoading } = useQueueStats();
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState("");
  const { data: messages, isLoading: messagesLoading } = useQueueMessages({
    page,
    page_size: 20,
    status: statusFilter || undefined,
  });

  const retryMessage = useRetryMessage();
  const deleteMessage = useDeleteMessage();
  const flushQueue = useFlushQueue();

  const [isFlushOpen, setIsFlushOpen] = useState(false);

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

  const handleFlush = () => {
    flushQueue.mutate(undefined, {
      onSuccess: () => {
        toast.success(t("queue.flushSuccess"));
        setIsFlushOpen(false);
      },
      onError: () => {
        toast.error(t("common.error"));
      },
    });
  };

  return (
    <div>
      <div className="flex items-center justify-between mb-6 flex-wrap gap-3">
        <h1 className="text-xl font-bold">{t("queue.title")}</h1>
        <Button
          variant="outline"
          size="sm"
          className=""
          onClick={() => setIsFlushOpen(true)}
        >
          {t("queue.flushDeferred")}
        </Button>
      </div>

      {/* Stats Cards */}
      {statsLoading ? (
        <div className="flex items-center justify-center py-6">
          <Loader2 className="h-6 w-6 animate-spin" />
        </div>
      ) : stats ? (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-4 mb-6">
          {(Object.entries(stats) as Array<[string, number]>).map(([key, value]) => (
            <div
              key={key}
              className="border border-border p-4"
            >
              <div>
                <p className="text-sm text-muted-foreground capitalize">{t(`queue.${key}`)}</p>
                <div className="mt-1">
                  <Badge variant="outline" className={`${statusColorMap[key] ?? "text-muted-foreground"} text-xl px-3 py-1`}>
                    {value}
                  </Badge>
                </div>
              </div>
            </div>
          ))}
        </div>
      ) : null}

      {/* Filters */}
      <div className="flex items-center mb-4">
        <Select value={statusFilter || "__all__"} onValueChange={(val) => { setStatusFilter(val === "__all__" || val === null ? "" : val); setPage(1); }} items={{ __all__: t("queue.allStatuses"), pending: t("queue.pending"), sending: t("queue.sending"), deferred: t("queue.deferred"), failed: t("queue.failed"), sent: t("queue.sent") }}>
          <SelectTrigger className="max-w-[200px]">
            <SelectValue placeholder={t("queue.allStatuses")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__all__">{t("queue.allStatuses")}</SelectItem>
            <SelectItem value="pending">{t("queue.pending")}</SelectItem>
            <SelectItem value="sending">{t("queue.sending")}</SelectItem>
            <SelectItem value="deferred">{t("queue.deferred")}</SelectItem>
            <SelectItem value="failed">{t("queue.failed")}</SelectItem>
            <SelectItem value="sent">{t("queue.sent")}</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {/* Messages Table */}
      {messagesLoading ? (
        <div className="flex items-center justify-center py-10">
          <Loader2 className="h-8 w-8 animate-spin" />
        </div>
      ) : (
        <div className="border border-border overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("queue.sender")}</TableHead>
                <TableHead>{t("queue.recipient")}</TableHead>
                <TableHead>{t("queue.subject")}</TableHead>
                <TableHead>{t("queue.status")}</TableHead>
                <TableHead>{t("queue.retries")}</TableHead>
                <TableHead>{t("queue.createdAt")}</TableHead>
                <TableHead>{t("queue.actions")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {messages?.items.length === 0 && (
                <TableRow>
                  <TableCell colSpan={7} className="text-center text-muted-foreground">
                    {t("queue.noMessages")}
                  </TableCell>
                </TableRow>
              )}
              {messages?.items.map((msg) => (
                <TableRow key={msg.id}>
                  <TableCell className="text-sm">{msg.sender}</TableCell>
                  <TableCell className="text-sm">{msg.recipient}</TableCell>
                  <TableCell className="text-sm max-w-[200px] truncate">
                    {msg.subject}
                  </TableCell>
                  <TableCell>
                    <Badge variant="outline" className={statusColorMap[msg.status] ?? "text-muted-foreground"}>
                      {t(`queue.${msg.status}`)}
                    </Badge>
                  </TableCell>
                  <TableCell>{msg.retry_count}</TableCell>
                  <TableCell className="text-sm">{new Date(msg.created_at).toLocaleString()}</TableCell>
                  <TableCell>
                    <div className="flex items-center gap-1">
                      {(msg.status === "deferred" || msg.status === "failed") && (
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
                      )}
                      {msg.status !== "sent" && (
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
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}

      {/* Pagination */}
      {messages && messages.total_pages > 1 && (
        <div className="flex items-center justify-center gap-2 mt-4">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            disabled={page <= 1}
          >
            {t("common.prev")}
          </Button>
          <span className="text-sm">
            {page} / {messages.total_pages}
          </span>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setPage((p) => Math.min(messages.total_pages, p + 1))}
            disabled={page >= messages.total_pages}
          >
            {t("common.next")}
          </Button>
        </div>
      )}

      {/* Flush Confirmation Dialog */}
      <Dialog open={isFlushOpen} onOpenChange={setIsFlushOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("queue.flushDeferred")}</DialogTitle>
          </DialogHeader>
          <p>{t("queue.flushConfirm")}</p>
          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => setIsFlushOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              size="sm"
              className=""
              onClick={handleFlush}
              disabled={flushQueue.isPending}
            >
              {flushQueue.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("queue.flushDeferred")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
