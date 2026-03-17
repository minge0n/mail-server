import { Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router";
import { useMailboxSent } from "@/api/hooks/usePortal";
import DataTable from "@/components/DataTable";
import { Badge } from "@/components/ui/badge";
import {
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

export default function MailboxSent(): JSX.Element {
  const { t } = useTranslation();
  const { id } = useParams<{ id: string }>();
  const { data, isLoading } = useMailboxSent(id ?? "");

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-6 w-6 animate-spin" />
      </div>
    );
  }

  const items = data !== undefined ? data.items : [];

  return (
    <div>
      <h1 className="mb-4 text-xl font-bold">{t("portalHistory.sent")}</h1>
      {items.length === 0 ? (
        <p className="text-muted-foreground">{t("portalHistory.empty")}</p>
      ) : (
        <DataTable>
          <TableHeader>
            <TableRow>
              <TableHead className="text-xs">{t("portalHistory.to")}</TableHead>
              <TableHead className="text-xs">{t("portalHistory.subject")}</TableHead>
              <TableHead className="text-xs">{t("portalHistory.date")}</TableHead>
              <TableHead className="text-xs">{t("portalHistory.status")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((entry) => (
              <TableRow key={entry.id}>
                <TableCell className="text-sm">{entry.to}</TableCell>
                <TableCell className="text-sm">{entry.subject}</TableCell>
                <TableCell className="text-sm">{entry.date}</TableCell>
                <TableCell>
                  <Badge
                    variant="outline"
                    className={
                      entry.delivery_status === "sent"
                        ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600"
                        : "border-amber-600/30 bg-amber-500/10 text-amber-600"
                    }
                  >
                    {entry.delivery_status
                      ? t(`queue.${entry.delivery_status}`)
                      : t("common.notAvailable")}
                  </Badge>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </DataTable>
      )}
    </div>
  );
}
