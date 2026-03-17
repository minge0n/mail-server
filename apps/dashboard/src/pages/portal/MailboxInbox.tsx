import { Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router";
import { useMailboxInbox } from "@/api/hooks/usePortal";
import DataTable from "@/components/DataTable";
import {
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

export default function MailboxInbox(): JSX.Element {
  const { t } = useTranslation();
  const { id } = useParams<{ id: string }>();
  const { data, isLoading } = useMailboxInbox(id ?? "");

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
      <h1 className="mb-4 text-xl font-bold">{t("portalHistory.inbox")}</h1>
      {items.length === 0 ? (
        <p className="text-muted-foreground">{t("portalHistory.empty")}</p>
      ) : (
        <DataTable>
          <TableHeader>
            <TableRow>
              <TableHead className="text-xs">{t("portalHistory.from")}</TableHead>
              <TableHead className="text-xs">{t("portalHistory.subject")}</TableHead>
              <TableHead className="text-xs">{t("portalHistory.date")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((entry) => (
              <TableRow key={entry.id}>
                <TableCell className="text-sm">{entry.from}</TableCell>
                <TableCell className="text-sm">{entry.subject}</TableCell>
                <TableCell className="text-sm">{entry.date}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </DataTable>
      )}
    </div>
  );
}
