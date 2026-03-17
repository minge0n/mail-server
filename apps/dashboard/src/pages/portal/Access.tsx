import { Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { type PortalMailbox, useMyMailboxes } from "@/api/hooks/usePortal";
import DataTable from "@/components/DataTable";
import { Badge } from "@/components/ui/badge";
import {
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

function PermissionBadge({
  allowed,
  label,
}: {
  allowed: boolean;
  label: string;
}): JSX.Element | null {
  if (!allowed) {
    return null;
  }

  return (
    <Badge variant="outline" className="mr-1 border-emerald-600/30 bg-emerald-500/10 text-emerald-600">{label}</Badge>
  );
}

function AccessTypeBadge({ mailbox }: { mailbox: PortalMailbox }): JSX.Element {
  const { t } = useTranslation();

  if (mailbox.access_type === "owner") {
    return (
      <Badge variant="outline" className="border-emerald-600/30 bg-emerald-500/10 text-emerald-600">{t("portalAccess.owner")}</Badge>
    );
  }

  return (
    <Badge variant="outline" className="border-amber-600/30 bg-amber-500/10 text-amber-600">{t("portalAccess.delegated")}</Badge>
  );
}

export default function PortalAccess(): JSX.Element {
  const { t } = useTranslation();
  const { data: mailboxes, isLoading } = useMyMailboxes();

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-6 w-6 animate-spin" />
      </div>
    );
  }

  const items = mailboxes ?? [];

  return (
    <div>
      <h1 className="mb-2 text-xl font-bold">{t("portalAccess.title")}</h1>
      <p className="mb-4 text-sm text-muted-foreground">{t("portalAccess.description")}</p>

      {items.length === 0 ? (
        <p className="text-muted-foreground">{t("myMailboxes.empty")}</p>
      ) : (
        <DataTable>
          <TableHeader>
            <TableRow>
              <TableHead className="text-xs">{t("portalMailbox.address")}</TableHead>
              <TableHead className="text-xs">{t("portalAccess.accessType")}</TableHead>
              <TableHead className="text-xs">{t("portalAccess.reason")}</TableHead>
              <TableHead className="text-xs">{t("portalAccess.permissions")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((mb) => (
              <TableRow key={mb.id}>
                <TableCell className="text-sm font-medium">{mb.address}</TableCell>
                <TableCell>
                  <AccessTypeBadge mailbox={mb} />
                </TableCell>
                <TableCell className="text-xs text-muted-foreground">
                  {mb.access_type === "owner"
                    ? t("portalAccess.ownerReason")
                    : t("portalAccess.delegatedReason")}
                </TableCell>
                <TableCell>
                  <div className="flex flex-wrap items-center gap-0">
                    <PermissionBadge
                      allowed={mb.capabilities.can_send}
                      label={t("portalAccess.send")}
                    />
                    <PermissionBadge
                      allowed={mb.capabilities.can_read}
                      label={t("portalAccess.read")}
                    />
                    <PermissionBadge
                      allowed={mb.capabilities.can_manage}
                      label={t("portalAccess.manage")}
                    />
                    <PermissionBadge
                      allowed={mb.capabilities.can_view_history}
                      label={t("portalAccess.history")}
                    />
                    <PermissionBadge
                      allowed={mb.capabilities.can_view_delivery_log}
                      label={t("portalAccess.delivery")}
                    />
                    <PermissionBadge
                      allowed={mb.capabilities.can_view_audit}
                      label={t("portalAccess.audit")}
                    />
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </DataTable>
      )}
    </div>
  );
}
