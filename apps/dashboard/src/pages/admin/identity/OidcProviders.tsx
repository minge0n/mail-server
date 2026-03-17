import { Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  type OidcProvider,
  useCreateOidcProvider,
  useDeleteOidcProvider,
  useOidcProviders,
  useUpdateOidcProvider,
} from "@/api/hooks/useOidcProviders";
import DataTable from "@/components/DataTable";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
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
import { toast } from "sonner";

export default function OidcProviders() {
  const { t } = useTranslation();
  const { data: providers, isLoading } = useOidcProviders();

  const createProvider = useCreateOidcProvider();
  const updateProvider = useUpdateOidcProvider();
  const deleteProvider = useDeleteOidcProvider();

  // Create modal state
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [createName, setCreateName] = useState("");
  const [createSlug, setCreateSlug] = useState("");
  const [createIssuerUrl, setCreateIssuerUrl] = useState("");
  const [createClientId, setCreateClientId] = useState("");
  const [createClientSecret, setCreateClientSecret] = useState("");
  const [createScopes, setCreateScopes] = useState("openid email profile");

  // Delete confirmation
  const [isDeleteOpen, setIsDeleteOpen] = useState(false);
  const [deleteTargetId, setDeleteTargetId] = useState<string | null>(null);
  const [deleteTargetName, setDeleteTargetName] = useState("");

  // Detail modal
  const [isDetailOpen, setIsDetailOpen] = useState(false);
  const [selectedProvider, setSelectedProvider] = useState<OidcProvider | null>(null);

  const resetCreateForm = () => {
    setCreateName("");
    setCreateSlug("");
    setCreateIssuerUrl("");
    setCreateClientId("");
    setCreateClientSecret("");
    setCreateScopes("openid email profile");
  };

  const handleCreate = () => {
    createProvider.mutate(
      {
        name: createName,
        slug: createSlug,
        issuer_url: createIssuerUrl,
        client_id: createClientId,
        client_secret: createClientSecret,
        scopes: createScopes,
      },
      {
        onSuccess: () => {
          toast.success(t("admin.oidc.created"));
          setIsCreateOpen(false);
          resetCreateForm();
        },
        onError: (err: any) => {
          toast.error(err.response?.data?.detail || t("common.error"));
        },
      },
    );
  };

  const confirmDelete = (provider: OidcProvider) => {
    setDeleteTargetId(provider.id);
    setDeleteTargetName(provider.name);
    setIsDeleteOpen(true);
  };

  const handleDelete = () => {
    if (deleteTargetId) {
      deleteProvider.mutate(deleteTargetId, {
        onSuccess: () => {
          toast.success(t("admin.oidc.deleted"));
        },
        onSettled: () => {
          setIsDeleteOpen(false);
          setDeleteTargetId(null);
        },
      });
    }
  };

  const handleToggleActive = (provider: OidcProvider) => {
    updateProvider.mutate(
      { id: provider.id, is_active: !provider.is_active },
      {
        onSuccess: () => {
          toast.success(t("admin.oidc.updated"));
        },
      },
    );
  };

  const openDetail = (provider: OidcProvider) => {
    setSelectedProvider(provider);
    setIsDetailOpen(true);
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
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-xl font-bold">{t("admin.oidc.title")}</h1>
        <Button size="sm" onClick={() => setIsCreateOpen(true)}>
          {t("admin.oidc.create")}
        </Button>
      </div>

      {/* Provider list */}
      <DataTable>
        <TableHeader>
          <TableRow>
            <TableHead>{t("admin.oidc.name")}</TableHead>
            <TableHead>{t("admin.oidc.slug")}</TableHead>
            <TableHead>{t("admin.oidc.issuerUrl")}</TableHead>
            <TableHead>{t("admin.oidc.status")}</TableHead>
            <TableHead>{t("admin.oidc.actions")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {providers?.length === 0 && (
            <TableRow>
              <TableCell colSpan={5} className="text-center text-muted-foreground py-8">
                {t("admin.oidc.noProviders")}
              </TableCell>
            </TableRow>
          )}
          {providers?.map((provider) => (
            <TableRow key={provider.id}>
              <TableCell className="font-medium text-sm">{provider.name}</TableCell>
              <TableCell>
                <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">
                  {provider.slug}
                </code>
              </TableCell>
              <TableCell className="text-xs max-w-[250px] truncate">
                {provider.issuer_url}
              </TableCell>
              <TableCell>
                <Badge
                  variant="outline"
                  className={`${provider.is_active ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"} text-[10px]`}
                >
                  {provider.is_active ? t("admin.oidc.active") : t("admin.oidc.inactive")}
                </Badge>
              </TableCell>
              <TableCell>
                <div className="flex items-center gap-2">
                  <Button size="sm" variant="outline" onClick={() => openDetail(provider)}>
                    {t("admin.oidc.detail")}
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => handleToggleActive(provider)}>
                    {provider.is_active ? t("admin.oidc.deactivate") : t("admin.oidc.activate")}
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => confirmDelete(provider)}>
                    {t("common.delete")}
                  </Button>
                </div>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </DataTable>

      {/* Create modal */}
      <Dialog open={isCreateOpen} onOpenChange={setIsCreateOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>{t("admin.oidc.create")}</DialogTitle>
            <DialogDescription>{t("admin.oidc.createDesc")}</DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-3">
            <div className="space-y-1.5">
              <Label>
                {t("admin.oidc.name")} <span className="text-destructive">*</span>
              </Label>
              <Input
                value={createName}
                onChange={(e) => setCreateName(e.target.value)}
                placeholder="Google"
              />
            </div>
            <div className="space-y-1.5">
              <Label>
                {t("admin.oidc.slug")} <span className="text-destructive">*</span>
              </Label>
              <Input
                value={createSlug}
                onChange={(e) => setCreateSlug(e.target.value)}
                placeholder="google"
              />
            </div>
            <div className="space-y-1.5">
              <Label>
                {t("admin.oidc.issuerUrl")} <span className="text-destructive">*</span>
              </Label>
              <Input
                value={createIssuerUrl}
                onChange={(e) => setCreateIssuerUrl(e.target.value)}
                placeholder="https://accounts.google.com"
              />
            </div>
            <div className="space-y-1.5">
              <Label>
                {t("admin.oidc.clientId")} <span className="text-destructive">*</span>
              </Label>
              <Input
                value={createClientId}
                onChange={(e) => setCreateClientId(e.target.value)}
                placeholder="your-client-id"
              />
            </div>
            <div className="space-y-1.5">
              <Label>
                {t("admin.oidc.clientSecret")} <span className="text-destructive">*</span>
              </Label>
              <Input
                type="password"
                value={createClientSecret}
                onChange={(e) => setCreateClientSecret(e.target.value)}
                placeholder="your-client-secret"
              />
            </div>
            <div className="space-y-1.5">
              <Label>{t("admin.oidc.scopes")}</Label>
              <Input
                value={createScopes}
                onChange={(e) => setCreateScopes(e.target.value)}
                placeholder="openid email profile"
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => setIsCreateOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              size="sm"
              onClick={handleCreate}
              disabled={
                createProvider.isPending ||
                !createName ||
                !createSlug ||
                !createIssuerUrl ||
                !createClientId ||
                !createClientSecret
              }
            >
              {createProvider.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("common.create")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Delete confirmation */}
      <Dialog open={isDeleteOpen} onOpenChange={setIsDeleteOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("common.delete")}</DialogTitle>
          </DialogHeader>
          <p className="text-sm">{t("admin.oidc.deleteConfirm", { name: deleteTargetName })}</p>
          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => setIsDeleteOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              size="sm"
              variant="destructive"
              onClick={handleDelete}
              disabled={deleteProvider.isPending}
            >
              {deleteProvider.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("common.delete")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Detail modal */}
      <Dialog open={isDetailOpen} onOpenChange={setIsDetailOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>{selectedProvider?.name ?? t("admin.oidc.detail")}</DialogTitle>
          </DialogHeader>
          {selectedProvider && (
            <div className="flex flex-col gap-2 text-sm">
              <div className="flex items-center">
                <span className="font-bold min-w-[120px]">{t("admin.oidc.slug")}:</span>
                <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">
                  {selectedProvider.slug}
                </code>
              </div>
              <div className="flex items-center">
                <span className="font-bold min-w-[120px]">{t("admin.oidc.issuerUrl")}:</span>
                <span className="break-all">{selectedProvider.issuer_url}</span>
              </div>
              <div className="flex items-center">
                <span className="font-bold min-w-[120px]">{t("admin.oidc.discoveryUrl")}:</span>
                <span className="break-all">
                  {selectedProvider.discovery_url || `${selectedProvider.issuer_url}/.well-known/openid-configuration`}
                </span>
              </div>
              <div className="flex items-center">
                <span className="font-bold min-w-[120px]">{t("admin.oidc.clientId")}:</span>
                <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">
                  {selectedProvider.client_id}
                </code>
              </div>
              <div className="flex items-center">
                <span className="font-bold min-w-[120px]">{t("admin.oidc.scopes")}:</span>
                <span>{selectedProvider.scopes}</span>
              </div>
              <div className="flex items-center">
                <span className="font-bold min-w-[120px]">{t("admin.oidc.status")}:</span>
                <Badge
                  variant="outline"
                  className={
                    selectedProvider.is_active
                      ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600"
                      : "text-muted-foreground"
                  }
                >
                  {selectedProvider.is_active ? t("admin.oidc.active") : t("admin.oidc.inactive")}
                </Badge>
              </div>
            </div>
          )}
          <DialogFooter>
            <Button size="sm" variant="outline" onClick={() => setIsDetailOpen(false)}>
              {t("common.close")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
