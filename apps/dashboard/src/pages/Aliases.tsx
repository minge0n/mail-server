import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import {
  useAliases,
  useCreateAlias,
  useDeleteAlias,
  useResolveAlias,
} from "@/api/hooks/useAliases";
import { useMailboxes } from "@/api/hooks/useMailboxes";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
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

export default function Aliases() {
  const { t } = useTranslation();

  const { data: mailboxData } = useMailboxes({ page_size: 100 });
  const [selectedMailboxId, setSelectedMailboxId] = useState("");
  const { data: aliases, isLoading } = useAliases(selectedMailboxId || undefined);

  const createAlias = useCreateAlias();
  const deleteAlias = useDeleteAlias();

  const [isOpen, setIsOpen] = useState(false);
  const [newAliasAddress, setNewAliasAddress] = useState("");

  // Resolve
  const [resolveInput, setResolveInput] = useState("");
  const [resolveQuery, setResolveQuery] = useState("");
  const { data: resolveResult, isFetching: resolving } = useResolveAlias(resolveQuery);

  const handleCreate = () => {
    if (!selectedMailboxId) return;
    createAlias.mutate(
      { mailboxId: selectedMailboxId, address: newAliasAddress },
      {
        onSuccess: () => {
          toast.success(t("aliases.created"));
          setNewAliasAddress("");
          setIsOpen(false);
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const handleDelete = (aliasId: string) => {
    if (!selectedMailboxId) return;
    deleteAlias.mutate(
      { mailboxId: selectedMailboxId, aliasId },
      {
        onSuccess: () => {
          toast.success(t("aliases.deleted"));
        },
      },
    );
  };

  const handleResolve = () => {
    setResolveQuery(resolveInput);
  };

  return (
    <div>
      <h1 className="mb-6 text-2xl font-semibold">{t("aliases.title")}</h1>

      {/* Address Resolution */}
      <div className="mb-6 border border-border p-5">
        <h3 className="mb-3 text-sm font-semibold">{t("aliases.resolve")}</h3>
        <div className="flex items-center gap-2">
          <Input
            placeholder={t("aliases.resolvePlaceholder")}
            value={resolveInput}
            onChange={(e) => setResolveInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleResolve()}
            className="max-w-[400px]"
          />
          <Button
            variant="outline"
            size="sm"
            onClick={handleResolve}
            disabled={resolving}
          >
            {resolving && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {t("aliases.resolveBtn")}
          </Button>
        </div>
        {resolveResult && (
          <div className="mt-3 border border-emerald-500/20 bg-emerald-500/5 p-3">
            <p className="text-sm">
              <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">
                {resolveResult.alias_address}
              </code>{" "}
              →{" "}
              <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">
                {resolveResult.resolved_mailbox}
              </code>
            </p>
          </div>
        )}
        {resolveQuery && !resolving && !resolveResult && (
          <div className="mt-3 border border-red-500/20 bg-red-500/5 p-3">
            <p className="text-sm text-red-600">{t("aliases.notFound")}</p>
          </div>
        )}
      </div>

      <Separator className="mb-6" />

      {/* Mailbox selector */}
      <div className="mb-4 flex items-center justify-between">
        <Select value={selectedMailboxId || "__none__"} onValueChange={(val) => setSelectedMailboxId(val === "__none__" || val === null ? "" : val)} items={{ __none__: t("aliases.selectMailbox"), ...Object.fromEntries(mailboxData?.items.map((mb) => [mb.id, mb.address]) ?? []) }}>
          <SelectTrigger className="max-w-[400px]">
            <SelectValue placeholder={t("aliases.selectMailbox")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__none__">{t("aliases.selectMailbox")}</SelectItem>
            {mailboxData?.items.map((mb) => (
              <SelectItem key={mb.id} value={mb.id}>
                {mb.address}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {selectedMailboxId && (
          <Button size="sm" onClick={() => setIsOpen(true)}>
            {t("aliases.create")}
          </Button>
        )}
      </div>

      {/* Alias list */}
      {!selectedMailboxId ? (
        <div className="border border-border p-8 text-center">
          <p className="text-muted-foreground">{t("aliases.selectMailboxHint")}</p>
        </div>
      ) : isLoading ? (
        <div className="flex items-center justify-center py-10">
          <Loader2 className="h-8 w-8 animate-spin" />
        </div>
      ) : (
        <div className="overflow-x-auto border border-border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t("aliases.address")}</TableHead>
                <TableHead>{t("aliases.targetMailbox")}</TableHead>
                <TableHead>{t("aliases.status")}</TableHead>
                <TableHead>{t("aliases.createdAt")}</TableHead>
                <TableHead>{t("aliases.actions")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {aliases?.length === 0 && (
                <TableRow>
                  <TableCell colSpan={5} className="text-center text-muted-foreground">
                    {t("aliases.noAliases")}
                  </TableCell>
                </TableRow>
              )}
              {aliases?.map((alias) => (
                <TableRow key={alias.id}>
                  <TableCell className="font-medium">{alias.address}</TableCell>
                  <TableCell>{alias.mailbox_address}</TableCell>
                  <TableCell>
                    <Badge
                      variant="outline"
                      className={
                        alias.is_active
                          ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600"
                          : "text-muted-foreground"
                      }
                    >
                      {alias.is_active ? t("aliases.active") : t("aliases.inactive")}
                    </Badge>
                  </TableCell>
                  <TableCell>{new Date(alias.created_at).toLocaleDateString()}</TableCell>
                  <TableCell>
                    <Button
                      variant="outline"
                      size="sm"
                      className="text-destructive"
                      onClick={() => handleDelete(alias.id)}
                      disabled={deleteAlias.isPending}
                    >
                      {deleteAlias.isPending && (
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                      )}
                      {t("common.delete")}
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}

      {/* Create Alias Modal */}
      <Dialog open={isOpen} onOpenChange={setIsOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("aliases.create")}</DialogTitle>
          </DialogHeader>
          <div className="space-y-1.5">
            <Label>{t("aliases.address")}</Label>
            <Input
              value={newAliasAddress}
              onChange={(e) => setNewAliasAddress(e.target.value)}
              placeholder={t("aliases.aliasExample")}
            />
          </div>
          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => setIsOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              size="sm"
              onClick={handleCreate}
              disabled={!newAliasAddress || createAlias.isPending}
            >
              {createAlias.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("common.create")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
