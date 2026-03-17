import { AlertCircle, Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useApiKeys, useCreateApiKey, useRevokeApiKey } from "@/api/hooks/useApiKeys";
import DataTable from "@/components/DataTable";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useClipboard } from "@/hooks/useClipboard";
import { toast } from "sonner";

export default function ApiKeys() {
  const { t } = useTranslation();
  const { data: apiKeys, isLoading } = useApiKeys();
  const createKey = useCreateApiKey();
  const revokeKey = useRevokeApiKey();

  const [keyName, setKeyName] = useState("");
  const [smtpChecked, setSmtpChecked] = useState(true);
  const [imapChecked, setImapChecked] = useState(true);
  const [expiresAt, setExpiresAt] = useState("");
  const [rawKey, setRawKey] = useState<string | null>(null);
  const { hasCopied, onCopy } = useClipboard(rawKey ?? "");

  const [isRevokeOpen, setIsRevokeOpen] = useState(false);
  const [revokeTargetId, setRevokeTargetId] = useState<string | null>(null);

  const handleCreate = () => {
    const protocols: string[] = [];
    if (smtpChecked) protocols.push("smtp");
    if (imapChecked) protocols.push("imap");

    createKey.mutate(
      {
        name: keyName,
        allowed_protocols: protocols,
        expires_at: expiresAt || null,
      },
      {
        onSuccess: (data) => {
          setRawKey(data.key);
          setKeyName("");
          setExpiresAt("");
        },
      },
    );
  };

  const confirmRevoke = (id: string) => {
    setRevokeTargetId(id);
    setIsRevokeOpen(true);
  };

  const handleRevoke = () => {
    if (revokeTargetId) {
      revokeKey.mutate(revokeTargetId, {
        onSettled: () => {
          setIsRevokeOpen(false);
          setRevokeTargetId(null);
        },
      });
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-8 w-8 animate-spin" />
      </div>
    );
  }

  return (
    <div>
      <h1 className="text-xl font-bold mb-3">
        {t("admin.security.apiKeys")}
      </h1>

      {rawKey && (
        <Alert className="mb-3 border-yellow-500 bg-yellow-50 dark:bg-yellow-950">
          <AlertCircle className="h-4 w-4 text-yellow-600" />
          <div className="flex-1">
            <AlertDescription className="text-sm">{t("profile.rawKeyWarning")}</AlertDescription>
            <div className="flex items-center gap-2 mt-1">
              <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono break-all">
                {rawKey}
              </code>
              <Button variant="outline" size="sm" onClick={onCopy}>
                {hasCopied ? t("profile.copied") : t("profile.copyKey")}
              </Button>
            </div>
          </div>
        </Alert>
      )}

      <DataTable>
          <TableHeader>
            <TableRow>
              <TableHead>{t("profile.keyName")}</TableHead>
              <TableHead>Prefix</TableHead>
              <TableHead>{t("profile.protocols")}</TableHead>
              <TableHead>{t("profile.lastUsed")}</TableHead>
              <TableHead>{t("dashboard.status")}</TableHead>
              <TableHead>{t("queue.actions")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {apiKeys?.map((key) => (
              <TableRow key={key.id}>
                <TableCell className="text-sm">{key.name}</TableCell>
                <TableCell>
                  <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">{key.key_prefix}</code>
                </TableCell>
                <TableCell className="text-xs">{key.allowed_protocols.join(", ").toUpperCase()}</TableCell>
                <TableCell className="text-xs text-muted-foreground">
                  {key.last_used_at
                    ? new Date(key.last_used_at).toLocaleDateString()
                    : t("profile.never")}
                </TableCell>
                <TableCell>
                  <Badge variant="outline" className={`${key.is_active ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"} text-[10px]`}>
                    {key.is_active ? t("profile.active") : t("profile.inactive")}
                  </Badge>
                </TableCell>
                <TableCell>
                  {key.is_active && (
                    <Button
                      variant="outline"
                      size="sm"
                      className=""
                      onClick={() => confirmRevoke(key.id)}
                    >
                      {t("profile.revoke")}
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
      </DataTable>

      {/* Create new key */}
      <div className="border border-border p-4 mt-4">
        <h3 className="text-sm font-semibold mb-3">
          {t("profile.createKey")}
        </h3>
        <div className="flex flex-col gap-3 max-w-[350px]">
          <div className="space-y-1.5">
            <Label>{t("profile.keyName")}</Label>
            <Input
              value={keyName}
              onChange={(e) => setKeyName(e.target.value)}
              placeholder="My API Key"
            />
          </div>
          <div className="space-y-1.5">
            <Label>{t("profile.protocols")}</Label>
            <div className="flex items-center gap-4">
              <label className="flex items-center gap-1.5 text-sm">
                <Checkbox
                  checked={smtpChecked}
                  onCheckedChange={(checked) => setSmtpChecked(checked === true)}
                />
                {t("profile.smtp")}
              </label>
              <label className="flex items-center gap-1.5 text-sm">
                <Checkbox
                  checked={imapChecked}
                  onCheckedChange={(checked) => setImapChecked(checked === true)}
                />
                {t("profile.imap")}
              </label>
            </div>
          </div>
          <div className="space-y-1.5">
            <Label>
              {t("profile.expiresAt")} ({t("profile.noExpiry")})
            </Label>
            <Input type="date" value={expiresAt} onChange={(e) => setExpiresAt(e.target.value)} />
          </div>
          <Button
            size="sm"
            onClick={handleCreate}
            disabled={createKey.isPending || !keyName || (!smtpChecked && !imapChecked)}
            className="self-start"
          >
            {createKey.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {t("profile.create")}
          </Button>
        </div>
      </div>

      {/* Revoke confirmation */}
      <Dialog open={isRevokeOpen} onOpenChange={setIsRevokeOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("profile.revoke")}</DialogTitle>
          </DialogHeader>
          <p className="text-sm">{t("profile.revokeConfirm")}</p>
          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => setIsRevokeOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              size="sm"
              variant="destructive"
              onClick={handleRevoke}
              disabled={revokeKey.isPending}
            >
              {revokeKey.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("profile.revoke")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
