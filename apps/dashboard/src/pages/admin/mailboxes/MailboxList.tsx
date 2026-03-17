import { AlertCircle, Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";
import { useDomains } from "@/api/hooks/useDomains";
import { useCreateMailbox, useMailboxes } from "@/api/hooks/useMailboxes";
import DataTable from "@/components/DataTable";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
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
import { toast } from "sonner";

function formatBytes(bytes: number): string {
  if (bytes === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  return `${(bytes / 1024 ** i).toFixed(1)} ${units[i]}`;
}

function quotaPercent(used: number, total: number): number {
  if (total === 0) return 0;
  return Math.min(100, Math.round((used / total) * 100));
}

const typeColorMap: Record<string, string> = {
  personal: "border-blue-600/30 bg-blue-500/10 text-blue-600",
  shared: "border-violet-600/30 bg-violet-500/10 text-violet-600",
  system: "border-amber-600/30 bg-amber-500/10 text-amber-600",
};

export default function MailboxList() {
  const { t } = useTranslation();
  const navigate = useNavigate();

  const [page, setPage] = useState(1);
  const [filterType, setFilterType] = useState("");
  const [filterDomain, setFilterDomain] = useState("");
  const [search, setSearch] = useState("");

  const { data, isLoading, isError } = useMailboxes({
    page,
    page_size: 25,
    type: (filterType as "personal" | "shared" | "system") || undefined,
    domain_id: filterDomain || undefined,
    search: search || undefined,
  });
  const { data: domains } = useDomains();
  const createMailbox = useCreateMailbox();

  const [isOpen, setIsOpen] = useState(false);
  const [newAddress, setNewAddress] = useState("");
  const [newDomainId, setNewDomainId] = useState("");
  const [newQuota, setNewQuota] = useState("0");

  const handleCreate = () => {
    createMailbox.mutate(
      {
        address: newAddress,
        domain_id: newDomainId,
        type: "shared",
        quota_bytes: Number(newQuota),
      },
      {
        onSuccess: () => {
          toast.success(t("mailboxes.created"));
          setNewAddress("");
          setNewDomainId("");
          setNewQuota("0");
          setIsOpen(false);
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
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
      <div className="flex items-center justify-between mb-3">
        <h1 className="text-xl font-bold">{t("mailboxes.title")}</h1>
        <Button size="sm" onClick={() => setIsOpen(true)}>
          {t("mailboxes.createShared")}
        </Button>
      </div>

      {/* Filters */}
      <div className="flex items-center gap-3 mb-3">
        <Input
          placeholder={t("admin.mailboxes.searchPlaceholder")}
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          className="max-w-[250px]"
        />
        <Select value={filterType || "__all__"} onValueChange={(val) => { setFilterType(val === "__all__" || val === null ? "" : val); setPage(1); }} items={{ __all__: t("mailboxes.allTypes"), personal: t("mailboxes.personal"), shared: t("mailboxes.shared"), system: t("mailboxes.system") }}>
          <SelectTrigger className="max-w-[150px]">
            <SelectValue placeholder={t("mailboxes.allTypes")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__all__">{t("mailboxes.allTypes")}</SelectItem>
            <SelectItem value="personal">{t("mailboxes.personal")}</SelectItem>
            <SelectItem value="shared">{t("mailboxes.shared")}</SelectItem>
            <SelectItem value="system">{t("mailboxes.system")}</SelectItem>
          </SelectContent>
        </Select>
        <Select value={filterDomain || "__all__"} onValueChange={(val) => { setFilterDomain(val === "__all__" || val === null ? "" : val); setPage(1); }} items={{ __all__: t("mailboxes.allDomains"), ...Object.fromEntries(domains?.map((d) => [d.id, d.name]) ?? []) }}>
          <SelectTrigger className="max-w-[200px]">
            <SelectValue placeholder={t("mailboxes.allDomains")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__all__">{t("mailboxes.allDomains")}</SelectItem>
            {domains?.map((d) => (
              <SelectItem key={d.id} value={d.id}>
                {d.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      <DataTable>
          <TableHeader>
            <TableRow>
              <TableHead>{t("mailboxes.address")}</TableHead>
              <TableHead>{t("mailboxes.type")}</TableHead>
              <TableHead>{t("mailboxes.domain")}</TableHead>
              <TableHead>{t("mailboxes.quota")}</TableHead>
              <TableHead>{t("admin.mailboxes.messages")}</TableHead>
              <TableHead>{t("mailboxes.status")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data?.items.map((mb) => {
              const pct = quotaPercent(mb.used_bytes, mb.quota_bytes);
              return (
                <TableRow
                  key={mb.id}
                  className="cursor-pointer hover:bg-muted/50"
                  onClick={() => navigate(`/admin/mailboxes/${mb.id}`)}
                >
                  <TableCell className="font-medium text-sm">
                    {mb.address}
                  </TableCell>
                  <TableCell>
                    <Badge variant="outline" className={`${typeColorMap[mb.type] ?? "text-muted-foreground"} text-[10px]`}>
                      {t(`mailboxes.${mb.type}`)}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-xs text-muted-foreground">
                    {mb.domain_name}
                  </TableCell>
                  <TableCell className="min-w-[130px]">
                    {mb.quota_bytes === 0 ? (
                        <span className="text-xs text-muted-foreground">
                          {t("mailboxes.unlimited")}
                        </span>
                    ) : (
                      <div className="flex flex-col gap-0.5">
                        <Progress
                          value={pct}
                          className={`h-1.5 ${pct > 90 ? "[&_[data-slot=progress-indicator]]:bg-red-500" : pct > 70 ? "[&_[data-slot=progress-indicator]]:bg-yellow-500" : "[&_[data-slot=progress-indicator]]:bg-green-500"}`}
                        />
                        <span className="text-[10px] text-muted-foreground">
                          {formatBytes(mb.used_bytes)} / {formatBytes(mb.quota_bytes)}
                        </span>
                      </div>
                    )}
                  </TableCell>
                  <TableCell>
                    <span className="text-xs text-muted-foreground">
                      {formatBytes(mb.used_bytes)}
                    </span>
                  </TableCell>
                  <TableCell>
                    <Badge variant="outline" className={`${mb.is_active ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"} text-[10px]`}>
                      {mb.is_active ? t("mailboxes.active") : t("mailboxes.inactive")}
                    </Badge>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
      </DataTable>

      {/* Pagination */}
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

      {/* Create Dialog */}
      <Dialog open={isOpen} onOpenChange={setIsOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("mailboxes.createShared")}</DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-3">
            <div className="space-y-1.5">
              <Label>
                {t("mailboxes.address")} <span className="text-destructive">*</span>
              </Label>
              <Input
                value={newAddress}
                onChange={(e) => setNewAddress(e.target.value)}
                placeholder={t("mailboxes.addressExample")}
              />
            </div>
            <div className="space-y-1.5">
              <Label>
                {t("mailboxes.domain")} <span className="text-destructive">*</span>
              </Label>
              <Select value={newDomainId || "__none__"} onValueChange={(val) => setNewDomainId(val === "__none__" || val === null ? "" : val)} items={{ __none__: t("mailboxes.selectDomain"), ...Object.fromEntries(domains?.map((d) => [d.id, d.name]) ?? []) }}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={t("mailboxes.selectDomain")} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__none__">{t("mailboxes.selectDomain")}</SelectItem>
                  {domains?.map((d) => (
                    <SelectItem key={d.id} value={d.id}>
                      {d.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label>
                {t("mailboxes.quotaBytes")} (0 = {t("mailboxes.unlimited")})
              </Label>
              <Input
                type="number"
                value={newQuota}
                onChange={(e) => setNewQuota(e.target.value)}
                min={0}
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => setIsOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              size="sm"
              onClick={handleCreate}
              disabled={createMailbox.isPending || !newAddress || !newDomainId}
            >
              {createMailbox.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("common.create")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
