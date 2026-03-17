import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useLoaderData } from "react-router";
import { Loader2 } from "lucide-react";
import { useApiKeys, useCreateApiKey, useRevokeApiKey } from "@/api/hooks/useApiKeys";
import type { CurrentUser } from "@/api/hooks/useAuth";
import { useClipboard } from "@/hooks/useClipboard";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Separator } from "@/components/ui/separator";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "@/components/ui/dialog";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

export default function Profile() {
  const { t } = useTranslation();
  const { user } = useLoaderData() as { user: CurrentUser };
  const { data: apiKeys, isLoading: keysLoading } = useApiKeys();
  const createKey = useCreateApiKey();
  const revokeKey = useRevokeApiKey();

  const [keyName, setKeyName] = useState("");
  const [smtpChecked, setSmtpChecked] = useState(true);
  const [imapChecked, setImapChecked] = useState(true);
  const [expiresAt, setExpiresAt] = useState("");
  const [rawKey, setRawKey] = useState<string | null>(null);
  const { hasCopied, onCopy } = useClipboard(rawKey ?? "");

  const [isOpen, setIsOpen] = useState(false);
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
    setIsOpen(true);
  };

  const handleRevoke = () => {
    if (revokeTargetId) {
      revokeKey.mutate(revokeTargetId, {
        onSettled: () => {
          setIsOpen(false);
          setRevokeTargetId(null);
        },
      });
    }
  };

  if (keysLoading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-8 w-8 animate-spin" />
      </div>
    );
  }

  return (
    <div>
      <h1 className="mb-6 text-2xl font-semibold">{t("profile.title")}</h1>

      <div className="flex flex-col gap-8">
        {/* User Info */}
        <div className="border border-border p-5">
          <div className="flex flex-col items-start gap-3">
            <div className="flex items-center gap-2">
              <span className="font-semibold">{t("profile.email")}:</span>
              <span>{user?.email}</span>
            </div>
            <div className="flex items-center gap-2">
              <span className="font-semibold">{t("profile.roles")}:</span>
              <div className="flex items-center gap-2">
                {user?.roles.map((role) => (
                  <Badge key={role} variant="secondary">
                    {role}
                  </Badge>
                ))}
              </div>
            </div>
          </div>
        </div>

        <Separator />

        {/* API Keys */}
        <div className="border border-border p-5">
          <h2 className="mb-4 text-lg font-semibold">{t("profile.apiKeys")}</h2>

          {/* Raw key display */}
          {rawKey && (
            <Alert className="mb-4 border-amber-500/20 bg-amber-500/5">
              <AlertDescription>
                <p>{t("profile.rawKeyWarning")}</p>
                <div className="mt-2 flex items-center gap-2">
                  <code className="break-all rounded bg-muted px-2 py-1 text-sm font-mono">
                    {rawKey}
                  </code>
                  <Button variant="outline" size="sm" onClick={onCopy}>
                    {hasCopied ? t("profile.copied") : t("profile.copyKey")}
                  </Button>
                </div>
              </AlertDescription>
            </Alert>
          )}

          {/* Key list */}
          <div className="mb-6 overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("profile.keyName")}</TableHead>
                  <TableHead>Prefix</TableHead>
                  <TableHead>{t("profile.protocols")}</TableHead>
                  <TableHead>{t("profile.lastUsed")}</TableHead>
                  <TableHead>{t("dashboard.status")}</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {apiKeys?.map((key) => (
                  <TableRow key={key.id}>
                    <TableCell>{key.name}</TableCell>
                    <TableCell>
                      <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">
                        {key.key_prefix}
                      </code>
                    </TableCell>
                    <TableCell>{key.allowed_protocols.join(", ").toUpperCase()}</TableCell>
                    <TableCell>
                      {key.last_used_at
                        ? new Date(key.last_used_at).toLocaleDateString()
                        : t("profile.never")}
                    </TableCell>
                    <TableCell>
                      <Badge
                        variant="outline"
                        className={
                          key.is_active
                            ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600"
                            : "text-muted-foreground"
                        }
                      >
                        {key.is_active ? t("profile.active") : t("profile.inactive")}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      {key.is_active && (
                        <Button
                          variant="outline"
                          size="sm"
                          className="text-destructive"
                          onClick={() => confirmRevoke(key.id)}
                        >
                          {t("profile.revoke")}
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>

          {/* Create new key */}
          <h3 className="mb-3 text-sm font-semibold">{t("profile.createKey")}</h3>
          <div className="flex max-w-[400px] flex-col gap-3">
            <div className="space-y-1.5">
              <Label>{t("profile.keyName")}</Label>
              <Input
                value={keyName}
                onChange={(e) => setKeyName(e.target.value)}
                placeholder={t("profile.keyNameExample")}
              />
            </div>
            <div className="space-y-1.5">
              <Label>{t("profile.protocols")}</Label>
              <div className="flex items-center gap-4">
                <div className="flex items-center gap-2">
                  <Checkbox
                    checked={smtpChecked}
                    onCheckedChange={(checked) => setSmtpChecked(!!checked)}
                  />
                  <span>{t("profile.smtp")}</span>
                </div>
                <div className="flex items-center gap-2">
                  <Checkbox
                    checked={imapChecked}
                    onCheckedChange={(checked) => setImapChecked(!!checked)}
                  />
                  <span>{t("profile.imap")}</span>
                </div>
              </div>
            </div>
            <div className="space-y-1.5">
              <Label>
                {t("profile.expiresAt")} ({t("profile.noExpiry")})
              </Label>
              <Input
                type="date"
                value={expiresAt}
                onChange={(e) => setExpiresAt(e.target.value)}
              />
            </div>
            <Button
              onClick={handleCreate}
              disabled={!keyName || (!smtpChecked && !imapChecked) || createKey.isPending}
              className="self-start"
              size="sm"
            >
              {createKey.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("profile.create")}
            </Button>
          </div>
        </div>
      </div>

      {/* Revoke confirmation modal */}
      <Dialog open={isOpen} onOpenChange={setIsOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("profile.revoke")}</DialogTitle>
          </DialogHeader>
          <p>{t("profile.revokeConfirm")}</p>
          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => setIsOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              size="sm"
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
