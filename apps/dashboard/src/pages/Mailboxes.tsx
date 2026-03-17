import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Loader2, AlertCircle } from "lucide-react";
import { toast } from "sonner";
import { useDomains } from "@/api/hooks/useDomains";
import {
  type Mailbox,
  useCreateMailbox,
  useDelegates,
  useDeleteMailbox,
  useGrantDelegate,
  useMailboxes,
  useRevokeDelegate,
  useUpdateMailbox,
} from "@/api/hooks/useMailboxes";
import DataTable from "@/components/DataTable";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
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
import { Separator } from "@/components/ui/separator";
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Alert, AlertDescription } from "@/components/ui/alert";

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

export default function Mailboxes() {
  const { t } = useTranslation();

  const [page, setPage] = useState(1);
  const [filterType, setFilterType] = useState("");
  const [filterDomain, setFilterDomain] = useState("");
  const { data, isLoading, isError } = useMailboxes({
    page,
    page_size: 20,
    type: (filterType as "personal" | "shared" | "system" | undefined) || undefined,
    domain_id: filterDomain || undefined,
  });
  const { data: domains } = useDomains();

  const createMailbox = useCreateMailbox();
  const updateMailbox = useUpdateMailbox();
  const deleteMailbox = useDeleteMailbox();

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [isDetailOpen, setIsDetailOpen] = useState(false);

  const [selectedMailbox, setSelectedMailbox] = useState<Mailbox | null>(null);

  // Create form
  const [newAddress, setNewAddress] = useState("");
  const [newDomainId, setNewDomainId] = useState("");
  const [newQuota, setNewQuota] = useState("0");

  // Edit form
  const [editQuota, setEditQuota] = useState("0");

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
          setIsCreateOpen(false);
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const openDetail = (mailbox: Mailbox) => {
    setSelectedMailbox(mailbox);
    setEditQuota(String(mailbox.quota_bytes));
    setIsDetailOpen(true);
  };

  const handleUpdateQuota = () => {
    if (!selectedMailbox) return;
    updateMailbox.mutate(
      { id: selectedMailbox.id, quota_bytes: Number(editQuota) },
      {
        onSuccess: () => {
          toast.success(t("mailboxes.updated"));
        },
      },
    );
  };

  const handleToggleActive = () => {
    if (!selectedMailbox) return;
    updateMailbox.mutate(
      { id: selectedMailbox.id, is_active: !selectedMailbox.is_active },
      {
        onSuccess: () => {
          setSelectedMailbox((prev) => (prev ? { ...prev, is_active: !prev.is_active } : null));
          toast.success(t("mailboxes.updated"));
        },
      },
    );
  };

  const handleDelete = () => {
    if (!selectedMailbox) return;
    deleteMailbox.mutate(selectedMailbox.id, {
      onSuccess: () => {
        toast.success(t("mailboxes.deleted"));
        setIsDetailOpen(false);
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

  const typeColorMap: Record<string, string> = {
    personal: "border-blue-600/30 bg-blue-500/10 text-blue-600",
    shared: "border-violet-600/30 bg-violet-500/10 text-violet-600",
    system: "border-amber-600/30 bg-amber-500/10 text-amber-600",
  };

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-xl font-bold">{t("mailboxes.title")}</h1>
        <Button onClick={() => setIsCreateOpen(true)}>
          {t("mailboxes.createShared")}
        </Button>
      </div>

      {/* Filters */}
      <div className="flex items-center gap-4 mb-4">
        <Select value={filterType || "__all__"} onValueChange={(val) => { setFilterType(val === "__all__" || val === null ? "" : val); setPage(1); }} items={{ __all__: t("mailboxes.allTypes"), personal: t("mailboxes.personal"), shared: t("mailboxes.shared"), system: t("mailboxes.system") }}>
          <SelectTrigger className="max-w-[200px]">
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
            <TableHead>{t("mailboxes.owner")}</TableHead>
            <TableHead>{t("mailboxes.domain")}</TableHead>
            <TableHead>{t("mailboxes.quota")}</TableHead>
            <TableHead>{t("mailboxes.status")}</TableHead>
            <TableHead>{t("mailboxes.actions")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {data?.items.map((mb) => {
            const pct = quotaPercent(mb.used_bytes, mb.quota_bytes);
            return (
              <TableRow key={mb.id}>
                <TableCell className="font-medium">{mb.address}</TableCell>
                <TableCell>
                  <Badge variant="outline" className={typeColorMap[mb.type] ?? "text-muted-foreground"}>
                    {t(`mailboxes.${mb.type}`)}
                  </Badge>
                </TableCell>
                <TableCell>{mb.owner_email ?? t("common.notAvailable")}</TableCell>
                <TableCell>{mb.domain_name}</TableCell>
                <TableCell className="min-w-[150px]">
                  {mb.quota_bytes === 0 ? (
                    <span className="text-sm text-muted-foreground">
                      {t("mailboxes.unlimited")}
                    </span>
                  ) : (
                    <div className="flex flex-col gap-1">
                      <Progress
                        value={pct}
                        className={
                          pct > 90
                            ? "[&>div]:bg-red-500"
                            : pct > 70
                              ? "[&>div]:bg-yellow-500"
                              : "[&>div]:bg-green-500"
                        }
                      />
                      <span className="text-xs text-muted-foreground">
                        {formatBytes(mb.used_bytes)} / {formatBytes(mb.quota_bytes)}
                      </span>
                    </div>
                  )}
                </TableCell>
                <TableCell>
                  <Badge variant="outline" className={mb.is_active ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"}>
                    {mb.is_active ? t("mailboxes.active") : t("mailboxes.inactive")}
                  </Badge>
                </TableCell>
                <TableCell>
                  <Button variant="outline" size="sm" onClick={() => openDetail(mb)}>
                    {t("mailboxes.detail")}
                  </Button>
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </DataTable>

      {/* Pagination */}
      {data && data.total_pages > 1 && (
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

      {/* Create Shared Mailbox Dialog */}
      <Dialog open={isCreateOpen} onOpenChange={setIsCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("mailboxes.createShared")}</DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-4">
            <div className="space-y-1.5">
              <Label>{t("mailboxes.address")} *</Label>
              <Input
                value={newAddress}
                onChange={(e) => setNewAddress(e.target.value)}
                placeholder={t("mailboxes.addressExample")}
              />
            </div>
            <div className="space-y-1.5">
              <Label>{t("mailboxes.domain")} *</Label>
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
            <Button variant="outline" onClick={() => setIsCreateOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              onClick={handleCreate}
              disabled={createMailbox.isPending || !newAddress || !newDomainId}
            >
              {createMailbox.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("common.create")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Mailbox Detail Dialog */}
      {selectedMailbox && (
        <Dialog open={isDetailOpen} onOpenChange={setIsDetailOpen}>
          <DialogContent className="sm:max-w-xl">
            <DialogHeader>
              <DialogTitle>{selectedMailbox.address}</DialogTitle>
            </DialogHeader>
            <Tabs defaultValue="settings">
              <TabsList>
                <TabsTrigger value="settings">{t("mailboxes.settings")}</TabsTrigger>
                <TabsTrigger value="delegation">{t("mailboxes.delegation")}</TabsTrigger>
              </TabsList>

              {/* Settings Tab */}
              <TabsContent value="settings">
                <div className="flex flex-col gap-4">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold">{t("mailboxes.type")}:</span>
                    <Badge variant="outline" className={typeColorMap[selectedMailbox.type] ?? "text-muted-foreground"}>
                      {t(`mailboxes.${selectedMailbox.type}`)}
                    </Badge>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-semibold">{t("mailboxes.owner")}:</span>
                    <span>{selectedMailbox.owner_email ?? t("common.notAvailable")}</span>
                  </div>
                  <div className="space-y-1.5">
                    <Label>
                      {t("mailboxes.quotaBytes")} (0 = {t("mailboxes.unlimited")})
                    </Label>
                    <Input
                      type="number"
                      value={editQuota}
                      onChange={(e) => setEditQuota(e.target.value)}
                      min={0}
                    />
                  </div>
                  <div className="flex items-center gap-3">
                    <Button
                      onClick={handleUpdateQuota}
                      disabled={updateMailbox.isPending}
                    >
                      {updateMailbox.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                      {t("common.save")}
                    </Button>
                    <Button
                      variant="outline"
                      className=""
                      onClick={handleToggleActive}
                    >
                      {selectedMailbox.is_active
                        ? t("mailboxes.deactivate")
                        : t("mailboxes.activate")}
                    </Button>
                    {selectedMailbox.type === "shared" && (
                      <Button
                        variant="destructive"
                        onClick={handleDelete}
                        disabled={deleteMailbox.isPending}
                      >
                        {deleteMailbox.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                        {t("common.delete")}
                      </Button>
                    )}
                  </div>
                </div>
              </TabsContent>

              {/* Delegation Tab */}
              <TabsContent value="delegation">
                <DelegationPanel mailboxId={selectedMailbox.id} />
              </TabsContent>
            </Tabs>
            <DialogFooter>
              <Button variant="outline" onClick={() => setIsDetailOpen(false)}>
                {t("common.close")}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}

const MAIL_PERMISSIONS = ["mail:read", "mail:send", "mail:manage", "mail:delegate"];

function DelegationPanel({ mailboxId }: { mailboxId: string }) {
  const { t } = useTranslation();
  const { data: delegates, isLoading } = useDelegates(mailboxId);
  const grantDelegate = useGrantDelegate();
  const revokeDelegate = useRevokeDelegate();

  const [userId, setUserId] = useState("");
  const [permissions, setPermissions] = useState<string[]>(["mail:read"]);

  const handleGrant = () => {
    grantDelegate.mutate(
      { mailboxId, user_id: userId, permissions },
      {
        onSuccess: () => {
          setUserId("");
          setPermissions(["mail:read"]);
          toast.success(t("mailboxes.delegateGranted"));
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const handleRevoke = (delegateUserId: string) => {
    revokeDelegate.mutate(
      { mailboxId, userId: delegateUserId },
      {
        onSuccess: () => {
          toast.success(t("mailboxes.delegateRevoked"));
        },
      },
    );
  };

  if (isLoading) {
    return <Loader2 className="h-4 w-4 animate-spin" />;
  }

  return (
    <div className="flex flex-col gap-4">
      {/* Current delegates */}
      {delegates?.length === 0 && (
        <p className="text-muted-foreground">{t("mailboxes.noDelegates")}</p>
      )}
      {delegates?.map((delegate) => (
        <div
          key={delegate.user_id}
          className="flex items-center justify-between rounded-md border p-3"
        >
          <div className="flex flex-col gap-1">
            <span className="font-medium">{delegate.user_email}</span>
            <div className="flex items-center gap-1">
              {delegate.permissions.map((perm) => (
                <Badge key={perm} variant="secondary" className="text-xs">
                  {perm}
                </Badge>
              ))}
            </div>
          </div>
          <Button
            variant="outline"
            size="sm"
            className=""
            onClick={() => handleRevoke(delegate.user_id)}
            disabled={revokeDelegate.isPending}
          >
            {revokeDelegate.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {t("mailboxes.revokeDelegate")}
          </Button>
        </div>
      ))}

      <Separator />

      {/* Grant new delegate */}
      <h3 className="text-sm font-semibold">{t("mailboxes.grantDelegate")}</h3>
      <div className="space-y-1.5">
        <Label>{t("mailboxes.userId")}</Label>
        <Input
          value={userId}
          onChange={(e) => setUserId(e.target.value)}
          placeholder={t("mailboxes.userIdPlaceholder")}
        />
      </div>
      <div className="space-y-1.5">
        <Label>{t("mailboxes.permissions")}</Label>
        <div className="flex flex-col gap-1">
          {MAIL_PERMISSIONS.map((perm) => (
            <div key={perm} className="flex items-center gap-2">
              <Checkbox
                id={`perm-${perm}`}
                checked={permissions.includes(perm)}
                onCheckedChange={(checked) => {
                  if (checked) {
                    setPermissions((prev) => [...prev, perm]);
                  } else {
                    setPermissions((prev) => prev.filter((p) => p !== perm));
                  }
                }}
              />
              <Label htmlFor={`perm-${perm}`} className="text-sm font-normal">
                {perm}
              </Label>
            </div>
          ))}
        </div>
      </div>
      <Button
        onClick={handleGrant}
        disabled={grantDelegate.isPending || !userId || permissions.length === 0}
        className="self-start"
      >
        {grantDelegate.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
        {t("mailboxes.grantDelegate")}
      </Button>
    </div>
  );
}
