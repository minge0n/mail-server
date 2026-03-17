import { AlertCircle, Download, Loader2, RefreshCw, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  type SamlProvider,
  type TestConfigResult,
  downloadSpCertificate,
  useDeleteSamlProvider,
  useImportSamlMetadata,
  useRegenerateSpCert,
  useSamlProviders,
  useSpMetadata,
  useTestSamlConfig,
  useUpdateSamlProvider,
} from "@/api/hooks/useSamlProviders";
import DataTable from "@/components/DataTable";
import { Alert, AlertDescription } from "@/components/ui/alert";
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { useClipboard } from "@/hooks/useClipboard";
import { toast } from "sonner";

export default function SamlProviders() {
  const { t } = useTranslation();
  const { data: providers, isLoading } = useSamlProviders();

  const updateProvider = useUpdateSamlProvider();
  const deleteProvider = useDeleteSamlProvider();
  const importMetadata = useImportSamlMetadata();
  const testConfig = useTestSamlConfig();

  // Create modal state
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [createName, setCreateName] = useState("");
  const [createSlug, setCreateSlug] = useState("");
  const [createMetadataXml, setCreateMetadataXml] = useState("");

  // Delete confirmation
  const [isDeleteOpen, setIsDeleteOpen] = useState(false);
  const [deleteTargetId, setDeleteTargetId] = useState<string | null>(null);
  const [deleteTargetName, setDeleteTargetName] = useState("");

  // Detail / SP metadata modal
  const [isDetailOpen, setIsDetailOpen] = useState(false);
  const [selectedProviderId, setSelectedProviderId] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<TestConfigResult | null>(null);

  const selectedProvider = providers?.find((p) => p.id === selectedProviderId);

  const handleCreate = () => {
    importMetadata.mutate(
      {
        name: createName,
        slug: createSlug,
        metadata_xml: createMetadataXml,
      },
      {
        onSuccess: () => {
          toast.success(t("admin.saml.created"));
          setIsCreateOpen(false);
          setCreateName("");
          setCreateSlug("");
          setCreateMetadataXml("");
        },
        onError: (err: any) => {
          toast.error(err.response?.data?.detail || t("common.error"));
        },
      },
    );
  };

  const confirmDelete = (provider: SamlProvider) => {
    setDeleteTargetId(provider.id);
    setDeleteTargetName(provider.name);
    setIsDeleteOpen(true);
  };

  const handleDelete = () => {
    if (deleteTargetId) {
      deleteProvider.mutate(deleteTargetId, {
        onSuccess: () => {
          toast.success(t("admin.saml.deleted"));
        },
        onSettled: () => {
          setIsDeleteOpen(false);
          setDeleteTargetId(null);
        },
      });
    }
  };

  const handleToggleActive = (provider: SamlProvider) => {
    updateProvider.mutate(
      { id: provider.id, is_active: !provider.is_active },
      {
        onSuccess: () => {
          toast.success(t("admin.saml.updated"));
        },
      },
    );
  };

  const openDetail = (provider: SamlProvider) => {
    setSelectedProviderId(provider.id);
    setTestResult(null);
    setIsDetailOpen(true);
  };

  const handleTestConfig = () => {
    if (selectedProviderId) {
      testConfig.mutate(selectedProviderId, {
        onSuccess: (result) => {
          setTestResult(result);
        },
        onError: (err: any) => {
          toast.error(err.response?.data?.detail || t("common.error"));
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
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-xl font-bold">{t("admin.saml.title")}</h1>
        <div className="flex items-center gap-2">
          <Button size="sm" onClick={() => setIsCreateOpen(true)}>
            {t("admin.saml.create")}
          </Button>
        </div>
      </div>

      {/* Provider list */}
      <DataTable>
          <TableHeader>
            <TableRow>
              <TableHead>{t("admin.saml.name")}</TableHead>
              <TableHead>{t("admin.saml.slug")}</TableHead>
              <TableHead>{t("admin.saml.idpEntityId")}</TableHead>
              <TableHead>{t("admin.saml.status")}</TableHead>
              <TableHead>{t("admin.saml.actions")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {providers?.length === 0 && (
              <TableRow>
                <TableCell colSpan={5} className="text-center text-muted-foreground py-8">
                  {t("admin.saml.noProviders")}
                </TableCell>
              </TableRow>
            )}
            {providers?.map((provider) => (
              <TableRow key={provider.id}>
                <TableCell className="font-medium text-sm">
                  {provider.name}
                </TableCell>
                <TableCell>
                  <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">{provider.slug}</code>
                </TableCell>
                <TableCell className="text-xs max-w-[250px] truncate">
                  {provider.idp_entity_id}
                </TableCell>
                <TableCell>
                  <Badge variant="outline" className={`${provider.is_active ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"} text-[10px]`}>
                    {provider.is_active ? t("admin.saml.active") : t("admin.saml.inactive")}
                  </Badge>
                </TableCell>
                <TableCell>
                  <div className="flex items-center gap-2">
                    <Button size="sm" variant="outline" onClick={() => openDetail(provider)}>
                      {t("admin.saml.detail")}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => handleToggleActive(provider)}
                    >
                      {provider.is_active ? t("admin.saml.deactivate") : t("admin.saml.activate")}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      className=""
                      onClick={() => confirmDelete(provider)}
                    >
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
            <DialogTitle>{t("admin.saml.create")}</DialogTitle>
            <DialogDescription>{t("admin.saml.createDesc")}</DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-3">
            <div className="space-y-1.5">
              <Label>
                {t("admin.saml.name")} <span className="text-destructive">*</span>
              </Label>
              <Input
                value={createName}
                onChange={(e) => setCreateName(e.target.value)}
                placeholder="Okta Production"
              />
            </div>
            <div className="space-y-1.5">
              <Label>
                {t("admin.saml.slug")} <span className="text-destructive">*</span>
              </Label>
              <Input
                value={createSlug}
                onChange={(e) => setCreateSlug(e.target.value)}
                placeholder="okta-prod"
              />
            </div>
            <div className="space-y-1.5">
              <Label>
                {t("admin.saml.metadataXml")} <span className="text-destructive">*</span>
              </Label>
              <p className="text-xs text-muted-foreground">{t("admin.saml.metadataXmlHelp")}</p>
              <Textarea
                value={createMetadataXml}
                onChange={(e) => setCreateMetadataXml(e.target.value)}
                placeholder="<md:EntityDescriptor ...>"
                rows={6}
                className="font-mono text-xs"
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
                importMetadata.isPending ||
                !createName ||
                !createSlug ||
                !createMetadataXml
              }
            >
              {importMetadata.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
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
          <p className="text-sm">{t("admin.saml.deleteConfirm", { name: deleteTargetName })}</p>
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

      {/* Detail / Test Config modal */}
      <Dialog open={isDetailOpen} onOpenChange={setIsDetailOpen}>
        <DialogContent className="max-w-xl">
          <DialogHeader>
            <DialogTitle>{selectedProvider?.name ?? t("admin.saml.detail")}</DialogTitle>
          </DialogHeader>
          {selectedProvider && (
            <Tabs defaultValue="general">
              <TabsList>
                <TabsTrigger value="general">{t("admin.saml.tabGeneral")}</TabsTrigger>
                <TabsTrigger value="spMetadata">{t("admin.saml.tabSpMetadata")}</TabsTrigger>
                <TabsTrigger value="test">{t("admin.saml.tabTest")}</TabsTrigger>
              </TabsList>

              {/* General tab */}
              <TabsContent value="general" className="pt-2">
                <div className="flex flex-col gap-2 text-sm">
                  <div className="flex items-center">
                    <span className="font-bold min-w-[140px]">
                      {t("admin.saml.slug")}:
                    </span>
                    <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">{selectedProvider.slug}</code>
                  </div>
                  <div className="flex items-center">
                    <span className="font-bold min-w-[140px]">
                      {t("admin.saml.idpEntityId")}:
                    </span>
                    <span className="break-all">{selectedProvider.idp_entity_id}</span>
                  </div>
                  <div className="flex items-center">
                    <span className="font-bold min-w-[140px]">
                      {t("admin.saml.idpSsoUrl")}:
                    </span>
                    <span className="break-all">{selectedProvider.idp_sso_url}</span>
                  </div>
                  <div className="flex items-center">
                    <span className="font-bold min-w-[140px]">
                      {t("admin.saml.wantAssertionsSigned")}:
                    </span>
                    <Badge
                      variant="outline"
                      className={selectedProvider.want_assertions_signed ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"}
                    >
                      {selectedProvider.want_assertions_signed ? t("common.yes") : t("common.no")}
                    </Badge>
                  </div>
                  <div className="flex items-center">
                    <span className="font-bold min-w-[140px]">
                      {t("admin.saml.authnRequestsSigned")}:
                    </span>
                    <Badge
                      variant="outline"
                      className={selectedProvider.authn_requests_signed ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"}
                    >
                      {selectedProvider.authn_requests_signed ? t("common.yes") : t("common.no")}
                    </Badge>
                  </div>
                  <div className="flex items-center">
                    <span className="font-bold min-w-[140px]">
                      {t("admin.saml.hasSpPrivateKey")}:
                    </span>
                    <Badge variant="outline" className={selectedProvider.has_sp_private_key ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"}>
                      {selectedProvider.has_sp_private_key ? t("common.yes") : t("common.no")}
                    </Badge>
                  </div>
                </div>
              </TabsContent>

              {/* SP Metadata tab */}
              <TabsContent value="spMetadata" className="pt-2">
                <SpMetadataPanel provider={selectedProvider} />
              </TabsContent>

              {/* Test config tab */}
              <TabsContent value="test" className="pt-2">
                <div className="flex flex-col gap-3">
                  <Button
                    size="sm"
                    onClick={handleTestConfig}
                    disabled={testConfig.isPending}
                    className="self-start"
                  >
                    {testConfig.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                    {t("admin.saml.runTest")}
                  </Button>

                  {testResult && (
                    <div>
                      <Alert
                        variant={testResult.valid ? "default" : "destructive"}
                        className="mb-3"
                      >
                        {!testResult.valid && <AlertCircle className="h-4 w-4" />}
                        <AlertDescription>
                          {testResult.valid
                            ? t("admin.saml.testValid")
                            : t("admin.saml.testInvalid")}
                        </AlertDescription>
                      </Alert>

                      {testResult.errors.length > 0 && (
                        <div className="mb-2">
                          <p className="font-bold text-red-600 mb-1">
                          {t("admin.saml.errors")}:
                        </p>
                        {testResult.errors.map((err, i) => (
                            <p key={i} className="text-sm text-destructive pl-2">
                              - {err}
                            </p>
                        ))}
                        </div>
                      )}

                      {testResult.warnings.length > 0 && (
                        <div>
                          <p className="font-bold text-orange-600 mb-1">
                          {t("admin.saml.warnings")}:
                        </p>
                        {testResult.warnings.map((w, i) => (
                            <p key={i} className="text-sm text-orange-500 pl-2">
                              - {w}
                            </p>
                        ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </TabsContent>
            </Tabs>
          )}
          <DialogFooter>
            <Button size="sm" variant="outline" onClick={() => setIsDetailOpen(false)}>{t("common.close")}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

/** Sub-component for displaying SP metadata */
function SpMetadataPanel({ provider }: { provider: SamlProvider }) {
  const { t } = useTranslation();
  const { data: spMeta, isLoading } = useSpMetadata(provider.id);
  const { hasCopied, onCopy } = useClipboard(spMeta?.metadata_xml ?? "");
  const regenerateCert = useRegenerateSpCert();
  const [isRegenerateConfirmOpen, setIsRegenerateConfirmOpen] = useState(false);
  const [isDownloading, setIsDownloading] = useState(false);

  const handleDownload = async () => {
    setIsDownloading(true);
    try {
      await downloadSpCertificate(provider.id, provider.slug);
    } catch (err: any) {
      toast.error(err.response?.data?.detail || t("common.error"));
    } finally {
      setIsDownloading(false);
    }
  };

  const handleRegenerate = () => {
    regenerateCert.mutate(provider.id, {
      onSuccess: () => {
        toast.success(t("admin.saml.regenerated"));
        setIsRegenerateConfirmOpen(false);
      },
      onError: (err: any) => {
        toast.error(err.response?.data?.detail || t("common.error"));
      },
    });
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-4">
        <Loader2 className="h-4 w-4 animate-spin" />
      </div>
    );
  }

  if (!spMeta) {
    return (
      <p className="text-muted-foreground text-sm">
        {t("admin.saml.noSpMetadata")}
      </p>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      {/* SP Certificate section */}
      <div className="rounded-md border p-3">
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4" />
            <span className="font-bold text-sm">{t("admin.saml.spCertificate")}</span>
          </div>
          <Badge
            variant="outline"
            className={`text-[10px] ${provider.sp_x509_cert ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"}`}
          >
            {provider.sp_x509_cert
              ? t("admin.saml.spCertConfigured")
              : t("admin.saml.spCertNotConfigured")}
          </Badge>
        </div>
        <p className="text-xs text-muted-foreground mb-3">
          {t("admin.saml.downloadHelp")}
        </p>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={handleDownload}
            disabled={!provider.sp_x509_cert || isDownloading}
          >
            {isDownloading ? (
              <Loader2 className="mr-2 h-3 w-3 animate-spin" />
            ) : (
              <Download className="mr-2 h-3 w-3" />
            )}
            {t("admin.saml.downloadCert")}
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => setIsRegenerateConfirmOpen(true)}
          >
            <RefreshCw className="mr-2 h-3 w-3" />
            {t("admin.saml.regenerateCert")}
          </Button>
        </div>
      </div>

      {/* Regenerate confirmation dialog */}
      <Dialog open={isRegenerateConfirmOpen} onOpenChange={setIsRegenerateConfirmOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("admin.saml.regenerateCert")}</DialogTitle>
          </DialogHeader>
          <p className="text-sm">{t("admin.saml.regenerateConfirm")}</p>
          <DialogFooter>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setIsRegenerateConfirmOpen(false)}
            >
              {t("common.cancel")}
            </Button>
            <Button
              size="sm"
              variant="destructive"
              onClick={handleRegenerate}
              disabled={regenerateCert.isPending}
            >
              {regenerateCert.isPending && (
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              )}
              {t("admin.saml.regenerateCert")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Existing SP metadata fields */}
      <div className="flex items-center text-sm">
        <span className="font-bold min-w-[100px]">
          {t("admin.saml.spEntityId")}:
        </span>
        <span className="break-all">{spMeta.entity_id}</span>
      </div>
      <div className="flex items-center text-sm">
        <span className="font-bold min-w-[100px]">
          {t("admin.saml.spAcsUrl")}:
        </span>
        <span className="break-all">{spMeta.acs_url || t("common.notConfigured")}</span>
      </div>
      <div>
        <div className="flex items-center justify-between mb-1">
          <span className="font-bold text-sm">
            {t("admin.saml.spMetadataXml")}:
          </span>
          <Button size="sm" variant="outline" onClick={onCopy}>
            {hasCopied ? t("profile.copied") : t("profile.copyKey")}
          </Button>
        </div>
        <code
          className="block rounded bg-muted p-3 text-xs font-mono overflow-x-auto max-h-[300px] whitespace-pre"
        >
          {spMeta.metadata_xml}
        </code>
      </div>
    </div>
  );
}
