import { Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";
import { type PortalMailbox, useMyMailboxes } from "@/api/hooks/usePortal";
import DataTable from "@/components/DataTable";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import {
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

function CapBadge({ allowed, label }: { allowed: boolean; label: string }): JSX.Element {
  return (
    <Badge
      className={
        allowed
          ? "mr-1 border-emerald-600/30 bg-emerald-500/10 text-emerald-600"
          : "mr-1 border-border bg-transparent text-muted-foreground"
      }
      variant="outline"
    >
      {label}
    </Badge>
  );
}

function QuotaBar({ used, total }: { used: number; total: number }): JSX.Element {
  if (total === 0) {
    return <span className="text-xs text-muted-foreground">-</span>;
  }
  const pct = Math.min(100, Math.round((used / total) * 100));

  return (
    <div className="flex items-center gap-2">
      <Progress
        value={pct}
        className={`w-[60px] ${pct > 90 ? "[&_[data-slot=progress-indicator]]:bg-red-500" : ""}`}
      />
      <span className="text-xs">{pct}%</span>
    </div>
  );
}

export default function MyMailboxes(): JSX.Element {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { data: mailboxes, isLoading } = useMyMailboxes();

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-6 w-6 animate-spin" />
      </div>
    );
  }

  if (mailboxes === undefined || mailboxes.length === 0) {
    return (
      <div>
        <h1 className="mb-4 text-xl font-bold">{t("portalNav.myMailboxes")}</h1>
        <p className="text-muted-foreground">{t("myMailboxes.empty")}</p>
      </div>
    );
  }

  return (
    <div>
      <h1 className="mb-4 text-xl font-bold">{t("portalNav.myMailboxes")}</h1>
      <DataTable>
        <TableHeader>
          <TableRow>
            <TableHead className="text-xs">{t("portalMailbox.address")}</TableHead>
            <TableHead className="text-xs">{t("portalMailbox.type")}</TableHead>
            <TableHead className="text-xs">{t("portalMailbox.access")}</TableHead>
            <TableHead className="text-xs">{t("portalMailbox.capabilities")}</TableHead>
            <TableHead className="text-xs">{t("portalMailbox.quota")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {mailboxes.map((mb: PortalMailbox) => (
            <TableRow
              key={mb.id}
              className="cursor-pointer"
              onClick={() => navigate(`/portal/mailboxes/${mb.id}/inbox`)}
            >
              <TableCell className="text-sm font-medium">{mb.address}</TableCell>
              <TableCell>
                <Badge
                  variant="outline"
                  className={
                    mb.type === "personal"
                      ? "border-blue-600/30 bg-blue-500/10 text-blue-600"
                      : mb.type === "shared"
                        ? "border-violet-600/30 bg-violet-500/10 text-violet-600"
                        : "text-muted-foreground"
                  }
                >
                  {t(`mailboxes.${mb.type}`)}
                </Badge>
              </TableCell>
              <TableCell>
                <Badge
                  variant="outline"
                  className={
                    mb.access_type === "owner"
                      ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600"
                      : "border-amber-600/30 bg-amber-500/10 text-amber-600"
                  }
                >
                  {mb.access_type === "owner"
                    ? t("portalMailbox.owner")
                    : t("portalMailbox.delegated")}
                </Badge>
              </TableCell>
              <TableCell>
                <CapBadge allowed={mb.capabilities.can_send} label={t("portalAccess.send")} />
                <CapBadge allowed={mb.capabilities.can_read} label={t("portalAccess.read")} />
                <CapBadge
                  allowed={mb.capabilities.can_view_history}
                  label={t("portalAccess.history")}
                />
                <CapBadge
                  allowed={mb.capabilities.can_view_delivery_log}
                  label={t("portalAccess.delivery")}
                />
              </TableCell>
              <TableCell>
                <QuotaBar used={mb.used_bytes} total={mb.quota_bytes} />
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </DataTable>
    </div>
  );
}
