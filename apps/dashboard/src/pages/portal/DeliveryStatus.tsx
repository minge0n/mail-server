import { Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useMailboxDeliveryLog, useMyMailboxes } from "@/api/hooks/usePortal";
import DataTable from "@/components/DataTable";
import { Badge } from "@/components/ui/badge";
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

const STATUS_COLORS: Record<string, string> = {
  sent: "border-emerald-600/30 bg-emerald-500/10 text-emerald-600",
  deferred: "border-amber-600/30 bg-amber-500/10 text-amber-600",
  failed: "border-red-600/30 bg-red-500/10 text-red-600",
  bounced: "border-red-600/30 bg-red-500/10 text-red-600",
};

export default function DeliveryStatus(): JSX.Element {
  const { t } = useTranslation();
  const { data: mailboxes, isLoading: mbLoading } = useMyMailboxes();
  const [selectedId, setSelectedId] = useState("");

  const deliverable = (mailboxes ?? []).filter((mb) => mb.capabilities.can_view_delivery_log);

  const effectiveId =
    selectedId.length > 0 ? selectedId : deliverable.length > 0 ? deliverable[0].id : "";
  const { data: log, isLoading: logLoading } = useMailboxDeliveryLog(effectiveId);

  if (mbLoading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-6 w-6 animate-spin" />
      </div>
    );
  }

  if (deliverable.length === 0) {
    return (
      <div>
        <h1 className="mb-4 text-xl font-bold">{t("portalNav.deliveryStatus")}</h1>
        <p className="text-muted-foreground">{t("portalDelivery.noAccess")}</p>
      </div>
    );
  }

  const items = log !== undefined ? log.items : [];

  return (
    <div>
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-xl font-bold">{t("portalNav.deliveryStatus")}</h1>
        <Select value={effectiveId} onValueChange={(val) => { if (val) setSelectedId(val); }} items={Object.fromEntries(deliverable.map((mb) => [mb.id, mb.address]))}>
          <SelectTrigger className="w-[260px]">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {deliverable.map((mb) => (
              <SelectItem key={mb.id} value={mb.id}>
                {mb.address}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {logLoading ? (
        <div className="flex items-center justify-center py-6">
          <Loader2 className="h-6 w-6 animate-spin" />
        </div>
      ) : items.length === 0 ? (
        <p className="text-muted-foreground">{t("portalDelivery.empty")}</p>
      ) : (
        <DataTable>
          <TableHeader>
            <TableRow>
              <TableHead className="text-xs">{t("portalDelivery.recipient")}</TableHead>
              <TableHead className="text-xs">{t("portalHistory.status")}</TableHead>
              <TableHead className="text-xs">{t("portalDelivery.error")}</TableHead>
              <TableHead className="text-xs">{t("portalDelivery.retries")}</TableHead>
              <TableHead className="text-xs">{t("portalHistory.date")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((entry) => (
              <TableRow key={entry.id}>
                <TableCell className="text-sm">{entry.recipient}</TableCell>
                <TableCell>
                  <Badge variant="outline" className={STATUS_COLORS[entry.status] ?? "text-muted-foreground"}>
                    {t(`queue.${entry.status}`)}
                  </Badge>
                </TableCell>
                <TableCell className="max-w-[200px] truncate text-xs">
                  {entry.error_message ?? "—"}
                </TableCell>
                <TableCell className="text-sm">{entry.retry_count}</TableCell>
                <TableCell className="text-sm">{entry.created_at}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </DataTable>
      )}
    </div>
  );
}
