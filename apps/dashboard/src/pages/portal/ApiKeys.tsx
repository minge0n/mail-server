import { Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useApiKeys, useCreateApiKey, useRevokeApiKey } from "@/api/hooks/useApiKeys";
import DataTable from "@/components/DataTable";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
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

export default function PortalApiKeys(): JSX.Element {
  const { t } = useTranslation();
  const { data: apiKeys, isLoading } = useApiKeys();
  const createKey = useCreateApiKey();
  const revokeKey = useRevokeApiKey();

  const [keyName, setKeyName] = useState("");
  const [smtpChecked, setSmtpChecked] = useState(true);
  const [imapChecked, setImapChecked] = useState(true);
  const [rawKey, setRawKey] = useState<string | null>(null);
  const { hasCopied, onCopy } = useClipboard(rawKey ?? "");

  function handleCreate(): void {
    const protocols: Array<string> = [];
    if (smtpChecked) protocols.push("smtp");
    if (imapChecked) protocols.push("imap");

    createKey.mutate(
      { name: keyName, allowed_protocols: protocols, expires_at: null },
      {
        onSuccess: (data) => {
          setRawKey(data.key);
          setKeyName("");
        },
      },
    );
  }

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-6 w-6 animate-spin" />
      </div>
    );
  }

  return (
    <div>
      <h1 className="mb-4 text-xl font-bold">{t("portalNav.apiKeys")}</h1>

      {rawKey !== null && (
        <Alert className="mb-4 border-orange-300 bg-orange-50 text-orange-800 dark:border-orange-700 dark:bg-orange-950 dark:text-orange-200">
          <div className="flex-1">
            <AlertDescription>{t("profile.rawKeyWarning")}</AlertDescription>
            <div className="mt-2 flex items-center gap-2">
              <code className="break-all rounded bg-muted px-2 py-1 text-sm font-mono">
                {rawKey}
              </code>
              <Button size="sm" variant="outline" onClick={onCopy}>
                {hasCopied ? t("profile.copied") : t("profile.copyKey")}
              </Button>
            </div>
          </div>
        </Alert>
      )}

      <div className="mb-4 border border-border p-4">
        <div className="flex flex-col gap-3">
          <div className="space-y-1.5">
            <Label className="text-sm">{t("profile.keyName")}</Label>
            <Input
              className="h-8"
              value={keyName}
              onChange={(e) => setKeyName(e.target.value)}
            />
          </div>
          <div className="flex items-center gap-4">
            <div className="flex items-center gap-2">
              <Checkbox
                checked={smtpChecked}
                onCheckedChange={(checked) => setSmtpChecked(checked === true)}
              />
              <Label className="text-sm font-normal">{t("profile.smtp")}</Label>
            </div>
            <div className="flex items-center gap-2">
              <Checkbox
                checked={imapChecked}
                onCheckedChange={(checked) => setImapChecked(checked === true)}
              />
              <Label className="text-sm font-normal">{t("profile.imap")}</Label>
            </div>
          </div>
          <Button
            size="sm"
            onClick={handleCreate}
            disabled={keyName.length === 0}
          >
            {t("profile.createKey")}
          </Button>
        </div>
      </div>

      <DataTable>
        <TableHeader>
          <TableRow>
            <TableHead className="text-xs">{t("profile.keyName")}</TableHead>
            <TableHead className="text-xs">{t("profile.keyPrefix")}</TableHead>
            <TableHead className="text-xs">{t("profile.protocols")}</TableHead>
            <TableHead className="text-xs">{t("profile.lastUsed")}</TableHead>
            <TableHead className="text-xs">{t("dashboard.status")}</TableHead>
            <TableHead />
          </TableRow>
        </TableHeader>
        <TableBody>
          {(apiKeys ?? []).map((key) => (
            <TableRow key={key.id}>
              <TableCell className="text-sm">{key.name}</TableCell>
              <TableCell>
                <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">
                  {key.key_prefix}
                </code>
              </TableCell>
              <TableCell className="text-sm">
                {key.allowed_protocols.join(", ").toUpperCase()}
              </TableCell>
              <TableCell className="text-sm">
                {key.last_used_at !== null && key.last_used_at !== undefined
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
                    size="sm"
                    variant="outline"
                    className="text-destructive"
                    onClick={() => revokeKey.mutate(key.id)}
                  >
                    {t("profile.revoke")}
                  </Button>
                )}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </DataTable>
    </div>
  );
}
