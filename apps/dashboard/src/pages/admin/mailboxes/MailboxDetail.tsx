import { AlertCircle, Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router";
import {
  useDelegates,
  useDeleteMailbox,
  useGrantDelegate,
  useMailbox,
  useRevokeDelegate,
  useUpdateMailbox,
} from "@/api/hooks/useMailboxes";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Separator } from "@/components/ui/separator";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { toast } from "sonner";

function formatBytes(bytes: number): string {
  if (bytes === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  return `${(bytes / 1024 ** i).toFixed(1)} ${units[i]}`;
}

const typeColorMap: Record<string, string> = {
  personal: "border-blue-600/30 bg-blue-500/10 text-blue-600",
  shared: "border-violet-600/30 bg-violet-500/10 text-violet-600",
  system: "border-amber-600/30 bg-amber-500/10 text-amber-600",
};

const MAIL_PERMISSIONS = ["mail:read", "mail:send", "mail:manage", "mail:delegate"];

export default function MailboxDetail() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { id } = useParams<{ id: string }>();

  const { data: mailbox, isLoading, isError } = useMailbox(id);
  const updateMailbox = useUpdateMailbox();
  const deleteMailbox = useDeleteMailbox();
  const { data: delegates, isLoading: delegatesLoading } = useDelegates(id);
  const grantDelegate = useGrantDelegate();
  const revokeDelegate = useRevokeDelegate();

  const [editQuota, setEditQuota] = useState("");
  const [userId, setUserId] = useState("");
  const [permissions, setPermissions] = useState<string[]>(["mail:read"]);

  const handleUpdateQuota = () => {
    if (!id) return;
    updateMailbox.mutate(
      { id, quota_bytes: Number(editQuota || mailbox?.quota_bytes || 0) },
      {
        onSuccess: () => {
          toast.success(t("mailboxes.updated"));
        },
      },
    );
  };

  const handleToggleActive = () => {
    if (!id || !mailbox) return;
    updateMailbox.mutate(
      { id, is_active: !mailbox.is_active },
      {
        onSuccess: () => {
          toast.success(t("mailboxes.updated"));
        },
      },
    );
  };

  const handleDelete = () => {
    if (!id) return;
    deleteMailbox.mutate(id, {
      onSuccess: () => {
        toast.success(t("mailboxes.deleted"));
        navigate("/admin/mailboxes");
      },
    });
  };

  const handleGrantDelegate = () => {
    if (!id) return;
    grantDelegate.mutate(
      { mailboxId: id, user_id: userId, permissions },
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

  const handleRevokeDelegate = (delegateUserId: string) => {
    if (!id) return;
    revokeDelegate.mutate(
      { mailboxId: id, userId: delegateUserId },
      {
        onSuccess: () => {
          toast.success(t("mailboxes.delegateRevoked"));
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

  if (isError || !mailbox) {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertDescription>{t("common.error")}</AlertDescription>
      </Alert>
    );
  }

  const pct =
    mailbox.quota_bytes > 0
      ? Math.min(100, Math.round((mailbox.used_bytes / mailbox.quota_bytes) * 100))
      : 0;

  return (
    <div>
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-3">
          <Button variant="outline" size="sm" onClick={() => navigate("/admin/mailboxes")}>
            {t("common.back")}
          </Button>
          <h1 className="text-xl font-bold">{mailbox.address}</h1>
          <Badge variant="outline" className={`${typeColorMap[mailbox.type] ?? "text-muted-foreground"} text-xs`}>
            {t(`mailboxes.${mailbox.type}`)}
          </Badge>
          <Badge variant="outline" className={`${mailbox.is_active ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"} text-xs`}>
            {mailbox.is_active ? t("mailboxes.active") : t("mailboxes.inactive")}
          </Badge>
        </div>
      </div>

      <Tabs defaultValue="overview">
        <TabsList>
          <TabsTrigger value="overview">{t("admin.mailboxes.tabOverview")}</TabsTrigger>
          <TabsTrigger value="delegation">{t("mailboxes.delegation")}</TabsTrigger>
        </TabsList>

        {/* Overview Tab */}
        <TabsContent value="overview">
          <div className="border border-border p-4">
            <div className="flex flex-col gap-4">
              {/* Counters */}
              <div className="flex items-center gap-8">
                <div className="flex flex-col">
                  <span className="text-xs text-muted-foreground">
                    {t("mailboxes.type")}
                  </span>
                  <Badge variant="outline" className={typeColorMap[mailbox.type] ?? "text-muted-foreground"}>
                    {t(`mailboxes.${mailbox.type}`)}
                  </Badge>
                </div>
                <div className="flex flex-col">
                  <span className="text-xs text-muted-foreground">
                    {t("mailboxes.owner")}
                  </span>
                  <span className="text-sm">{mailbox.owner_email ?? "---"}</span>
                </div>
                <div className="flex flex-col">
                  <span className="text-xs text-muted-foreground">
                    {t("mailboxes.domain")}
                  </span>
                  <span className="text-sm">{mailbox.domain_name}</span>
                </div>
                <div className="flex flex-col">
                  <span className="text-xs text-muted-foreground">
                    {t("admin.mailboxes.usedSpace")}
                  </span>
                  <span className="text-sm font-semibold">
                    {formatBytes(mailbox.used_bytes)}
                  </span>
                </div>
              </div>

              {/* Quota bar */}
              {mailbox.quota_bytes > 0 && (
                <div>
                  <span className="text-xs text-muted-foreground mb-1 block">
                    {t("mailboxes.quota")}
                  </span>
                  <Progress
                    value={pct}
                    className={`h-2 ${pct > 90 ? "[&_[data-slot=progress-indicator]]:bg-red-500" : pct > 70 ? "[&_[data-slot=progress-indicator]]:bg-yellow-500" : "[&_[data-slot=progress-indicator]]:bg-green-500"}`}
                  />
                  <span className="text-[10px] text-muted-foreground mt-0.5 block">
                    {formatBytes(mailbox.used_bytes)} / {formatBytes(mailbox.quota_bytes)} ({pct}
                    %)
                  </span>
                </div>
              )}

              <Separator />

              {/* Edit quota */}
              <div className="space-y-1.5 max-w-[300px]">
                <Label>
                  {t("mailboxes.quotaBytes")} (0 = {t("mailboxes.unlimited")})
                </Label>
                <Input
                  type="number"
                  value={editQuota || String(mailbox.quota_bytes)}
                  onChange={(e) => setEditQuota(e.target.value)}
                  min={0}
                />
              </div>

              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  onClick={handleUpdateQuota}
                  disabled={updateMailbox.isPending}
                >
                  {updateMailbox.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                  {t("common.save")}
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  className=""
                  onClick={handleToggleActive}
                >
                  {mailbox.is_active ? t("mailboxes.deactivate") : t("mailboxes.activate")}
                </Button>
                {mailbox.type === "shared" && (
                  <Button
                    size="sm"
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
          </div>
        </TabsContent>

        {/* Delegation Tab */}
        <TabsContent value="delegation">
          <div className="border border-border p-4">
            <div className="flex flex-col gap-4">
              {delegatesLoading && <Loader2 className="h-4 w-4 animate-spin" />}
              {delegates?.length === 0 && (
                <p className="text-muted-foreground text-sm">
                  {t("mailboxes.noDelegates")}
                </p>
              )}
              {delegates?.map((delegate) => (
                <div
                  key={delegate.user_id}
                  className="flex items-center justify-between p-2 border border-border rounded-md"
                >
                  <div className="flex flex-col">
                    <span className="text-sm font-medium">
                      {delegate.user_email}
                    </span>
                    <div className="flex items-center gap-0.5">
                      {delegate.permissions.map((perm) => (
                        <Badge key={perm} variant="secondary" className="text-xs text-[10px]">
                          {perm}
                        </Badge>
                      ))}
                    </div>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    className=""
                    onClick={() => handleRevokeDelegate(delegate.user_id)}
                    disabled={revokeDelegate.isPending}
                  >
                    {revokeDelegate.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                    {t("mailboxes.revokeDelegate")}
                  </Button>
                </div>
              ))}

              <Separator />

              <h3 className="text-sm font-semibold">{t("mailboxes.grantDelegate")}</h3>
              <div className="space-y-1.5 max-w-[300px]">
                <Label>{t("mailboxes.userId")}</Label>
                <Input
                  value={userId}
                  onChange={(e) => setUserId(e.target.value)}
                  placeholder={t("mailboxes.userIdPlaceholder")}
                />
              </div>
              <div className="space-y-1.5">
                <Label>{t("mailboxes.permissions")}</Label>
                <div className="flex items-center gap-3">
                  {MAIL_PERMISSIONS.map((perm) => (
                    <label key={perm} className="flex items-center gap-1.5 text-sm">
                      <Checkbox
                        checked={permissions.includes(perm)}
                        onCheckedChange={(checked) => {
                          if (checked) {
                            setPermissions((prev) => [...prev, perm]);
                          } else {
                            setPermissions((prev) => prev.filter((p) => p !== perm));
                          }
                        }}
                      />
                      {perm}
                    </label>
                  ))}
                </div>
              </div>
              <Button
                size="sm"
                onClick={handleGrantDelegate}
                disabled={grantDelegate.isPending || !userId || permissions.length === 0}
                className="self-start"
              >
                {grantDelegate.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                {t("mailboxes.grantDelegate")}
              </Button>
            </div>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
