import { AlertCircle, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  type DnsRecordStatus,
  type Domain,
  type DomainDnsOverridePayload,
  useCreateDomain,
  useDeleteCatchAll,
  useDeleteDnsOverrides,
  useDnsGuide,
  useDnsOverrides,
  useDomainRouting,
  useDomains,
  useSetCatchAll,
  useUpdateDomainRouting,
  useUpsertDnsOverrides,
} from "@/api/hooks/useDomains";
import { useMailboxes } from "@/api/hooks/useMailboxes";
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
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Separator } from "@/components/ui/separator";
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { toast } from "sonner";

function DnsStatusIcon({ verified, label }: { verified: boolean; label: string }) {
  return (
    <Tooltip>
      <TooltipTrigger>
        <Badge
          variant="secondary"
          className={`text-xs px-1 ${verified ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "border-red-600/30 bg-red-500/10 text-red-600"}`}
        >
          {label}
        </Badge>
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}

export default function Domains() {
  const { t } = useTranslation();
  const { data: domains, isLoading, isError } = useDomains();
  const createDomain = useCreateDomain();
  const setCatchAll = useSetCatchAll();
  const deleteCatchAll = useDeleteCatchAll();

  const [isAddOpen, setIsAddOpen] = useState(false);
  const [isDnsOpen, setIsDnsOpen] = useState(false);
  const [isCatchAllOpen, setIsCatchAllOpen] = useState(false);
  const [isRoutingOpen, setIsRoutingOpen] = useState(false);
  const [isOverridesOpen, setIsOverridesOpen] = useState(false);

  const [newDomain, setNewDomain] = useState("");
  const [selectedDomain, setSelectedDomain] = useState<Domain | null>(null);
  const [catchAllAddress, setCatchAllAddress] = useState("");
  const [routingPostmasterMailboxId, setRoutingPostmasterMailboxId] = useState("");
  const [routingAbuseMailboxId, setRoutingAbuseMailboxId] = useState("");
  const [routingCatchAllMailboxId, setRoutingCatchAllMailboxId] = useState("");
  const [dnsOverrideForm, setDnsOverrideForm] = useState<DomainDnsOverridePayload>({
    dkim_record_type: null,
    dkim_cname_target: null,
    spf_extra_includes: null,
    dmarc_policy: null,
    dmarc_sp: null,
    dmarc_pct: null,
    dmarc_rua: null,
    dmarc_ruf: null,
    dmarc_adkim: null,
    dmarc_aspf: null,
    dmarc_fo: null,
    dmarc_rf: null,
    dmarc_ri: null,
    mta_sts_mode: null,
    tls_rpt_rua: null,
    raw_spf: null,
    raw_dkim: null,
    raw_dmarc: null,
    raw_mta_sts: null,
    raw_tls_rpt: null,
    use_global_defaults: false,
  });
  const { data: dnsGuide, isLoading: dnsGuideLoading } = useDnsGuide(selectedDomain?.id ?? "");
  const { data: routingData } = useDomainRouting(selectedDomain?.id ?? "");
  const { data: dnsOverridesData } = useDnsOverrides(selectedDomain?.id ?? "");
  const updateDomainRouting = useUpdateDomainRouting();
  const upsertDnsOverrides = useUpsertDnsOverrides();
  const deleteDnsOverrides = useDeleteDnsOverrides();
  const { data: domainMailboxes } = useMailboxes({
    domain_id: selectedDomain?.id ?? "",
    page_size: 200,
  });

  const handleCreate = () => {
    createDomain.mutate(
      { name: newDomain },
      {
        onSuccess: () => {
          toast.success(t("domains.created"));
          setNewDomain("");
          setIsAddOpen(false);
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const openDnsGuide = (domain: Domain) => {
    setSelectedDomain(domain);
    setIsDnsOpen(true);
  };

  const dnsStatusColorMap: Record<DnsRecordStatus, string> = {
    ok: "border-emerald-600/30 bg-emerald-500/10 text-emerald-600",
    missing: "border-red-600/30 bg-red-500/10 text-red-600",
    mismatch: "border-amber-600/30 bg-amber-500/10 text-amber-600",
    misconfigured: "border-amber-600/30 bg-amber-500/10 text-amber-600",
  };

  const dnsGuideStatusLabelMap: Record<DnsRecordStatus, string> = {
    ok: t("dnsGuide.status.ok"),
    missing: t("dnsGuide.status.missing"),
    mismatch: t("dnsGuide.status.mismatch"),
    misconfigured: t("dnsGuide.status.misconfigured"),
  };

  useEffect(() => {
    if (routingData === undefined) {
      return;
    }

    setRoutingPostmasterMailboxId(routingData.postmaster_mailbox_id ?? "");
    setRoutingAbuseMailboxId(routingData.abuse_mailbox_id ?? "");
    setRoutingCatchAllMailboxId(routingData.catch_all_mailbox_id ?? "");
  }, [routingData]);

  useEffect(() => {
    if (dnsOverridesData === undefined) {
      return;
    }

    if (dnsOverridesData === null) {
      setDnsOverrideForm({
        dkim_record_type: null,
        dkim_cname_target: null,
        spf_extra_includes: null,
        dmarc_policy: null,
        dmarc_sp: null,
        dmarc_pct: null,
        dmarc_rua: null,
        dmarc_ruf: null,
        dmarc_adkim: null,
        dmarc_aspf: null,
        dmarc_fo: null,
        dmarc_rf: null,
        dmarc_ri: null,
        mta_sts_mode: null,
        tls_rpt_rua: null,
        raw_spf: null,
        raw_dkim: null,
        raw_dmarc: null,
        raw_mta_sts: null,
        raw_tls_rpt: null,
        use_global_defaults: false,
      });

      return;
    }

    setDnsOverrideForm({
      dkim_record_type: dnsOverridesData.dkim_record_type,
      dkim_cname_target: dnsOverridesData.dkim_cname_target,
      spf_extra_includes: dnsOverridesData.spf_extra_includes,
      dmarc_policy: dnsOverridesData.dmarc_policy,
      dmarc_sp: dnsOverridesData.dmarc_sp,
      dmarc_pct: dnsOverridesData.dmarc_pct,
      dmarc_rua: dnsOverridesData.dmarc_rua,
      dmarc_ruf: dnsOverridesData.dmarc_ruf,
      dmarc_adkim: dnsOverridesData.dmarc_adkim,
      dmarc_aspf: dnsOverridesData.dmarc_aspf,
      dmarc_fo: dnsOverridesData.dmarc_fo,
      dmarc_rf: dnsOverridesData.dmarc_rf,
      dmarc_ri: dnsOverridesData.dmarc_ri,
      mta_sts_mode: dnsOverridesData.mta_sts_mode,
      tls_rpt_rua: dnsOverridesData.tls_rpt_rua,
      raw_spf: dnsOverridesData.raw_spf,
      raw_dkim: dnsOverridesData.raw_dkim,
      raw_dmarc: dnsOverridesData.raw_dmarc,
      raw_mta_sts: dnsOverridesData.raw_mta_sts,
      raw_tls_rpt: dnsOverridesData.raw_tls_rpt,
      use_global_defaults: dnsOverridesData.use_global_defaults,
    });
  }, [dnsOverridesData]);

  const setNullableField = (field: keyof DomainDnsOverridePayload, value: string) => {
    setDnsOverrideForm((current) => ({
      ...current,
      [field]: value === "" ? null : value,
    }));
  };

  const setNullableNumberField = (field: keyof DomainDnsOverridePayload, value: string) => {
    setDnsOverrideForm((current) => ({
      ...current,
      [field]: value === "" ? null : Number(value),
    }));
  };

  const openCatchAll = (domain: Domain) => {
    setSelectedDomain(domain);
    setCatchAllAddress(domain.catch_all_address ?? "");
    setIsCatchAllOpen(true);
  };

  const openRouting = (domain: Domain) => {
    setSelectedDomain(domain);
    setIsRoutingOpen(true);
  };

  const openDnsOverrides = (domain: Domain) => {
    setSelectedDomain(domain);
    setIsOverridesOpen(true);
  };

  const handleSetCatchAll = () => {
    if (!selectedDomain) return;
    setCatchAll.mutate(
      { domainId: selectedDomain.id, address: catchAllAddress },
      {
        onSuccess: () => {
          toast.success(t("domains.catchAllSaved"));
          setIsCatchAllOpen(false);
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const handleDeleteCatchAll = () => {
    if (!selectedDomain) return;
    deleteCatchAll.mutate(selectedDomain.id, {
      onSuccess: () => {
        toast.success(t("domains.catchAllRemoved"));
        setIsCatchAllOpen(false);
      },
    });
  };

  const handleSaveRouting = () => {
    if (selectedDomain === null) {
      return;
    }

    updateDomainRouting.mutate(
      {
        domainId: selectedDomain.id,
        payload: {
          postmaster_mailbox_id:
            routingPostmasterMailboxId === "" ? null : routingPostmasterMailboxId,
          abuse_mailbox_id: routingAbuseMailboxId === "" ? null : routingAbuseMailboxId,
          catch_all_mailbox_id: routingCatchAllMailboxId === "" ? null : routingCatchAllMailboxId,
        },
      },
      {
        onSuccess: () => {
          toast.success(t("domains.routingSaved"));
          setIsRoutingOpen(false);
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const handleSaveDnsOverrides = () => {
    if (selectedDomain === null) {
      return;
    }

    upsertDnsOverrides.mutate(
      {
        domainId: selectedDomain.id,
        payload: dnsOverrideForm,
      },
      {
        onSuccess: () => {
          toast.success(t("domains.dnsOverridesSaved"));
          setIsOverridesOpen(false);
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const handleResetDnsOverrides = () => {
    if (selectedDomain === null) {
      return;
    }

    deleteDnsOverrides.mutate(selectedDomain.id, {
      onSuccess: () => {
        toast.success(t("domains.dnsOverridesDeleted"));
        setIsOverridesOpen(false);
      },
      onError: () => {
        toast.error(t("common.error"));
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

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-xl font-bold">{t("domains.title")}</h1>
        <Button onClick={() => setIsAddOpen(true)}>{t("domains.add")}</Button>
      </div>

      <DataTable>
        <TableHeader>
          <TableRow>
            <TableHead>{t("domains.name")}</TableHead>
            <TableHead>{t("domains.dns")}</TableHead>
            <TableHead>{t("domains.catchAll")}</TableHead>
            <TableHead>{t("domains.status")}</TableHead>
            <TableHead>{t("domains.actions")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {domains?.map((domain) => (
            <TableRow key={domain.id}>
              <TableCell className="font-medium">{domain.name}</TableCell>
              <TableCell>
                <div className="flex items-center gap-1">
                  <DnsStatusIcon verified={domain.mx_verified} label="MX" />
                  <DnsStatusIcon verified={domain.spf_verified} label="SPF" />
                  <DnsStatusIcon verified={domain.dkim_verified} label="DKIM" />
                  <DnsStatusIcon verified={domain.dmarc_verified} label="DMARC" />
                </div>
              </TableCell>
              <TableCell>
                {domain.catch_all_address ? (
                  <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">
                    {domain.catch_all_address}
                  </code>
                ) : (
                  <span className="text-sm text-muted-foreground">
                    {t("domains.noCatchAll")}
                  </span>
                )}
              </TableCell>
              <TableCell>
                <Badge
                  variant="outline"
                  className={domain.is_active ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"}
                >
                  {domain.is_active ? t("domains.active") : t("domains.inactive")}
                </Badge>
              </TableCell>
              <TableCell>
                <div className="flex items-center gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => openDnsGuide(domain)}
                  >
                    {t("domains.openDnsGuide")}
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => openRouting(domain)}>
                    {t("domains.routing")}
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => openDnsOverrides(domain)}>
                    {t("domains.dnsOverrides")}
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => openCatchAll(domain)}>
                    {t("domains.catchAll")}
                  </Button>
                </div>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </DataTable>

      {/* Add Domain Dialog */}
      <Dialog open={isAddOpen} onOpenChange={setIsAddOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("domains.add")}</DialogTitle>
          </DialogHeader>
          <div className="space-y-1.5">
            <Label>{t("domains.name")}</Label>
            <Input
              value={newDomain}
              onChange={(e) => setNewDomain(e.target.value)}
              placeholder={t("domains.examplePlaceholder")}
            />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setIsAddOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              onClick={handleCreate}
              disabled={createDomain.isPending || !newDomain}
            >
              {createDomain.isPending && (
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              )}
              {t("common.create")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* DNS Guide Dialog */}
      <Dialog open={isDnsOpen} onOpenChange={setIsDnsOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>
              {t("domains.dnsGuideTitle")} — {selectedDomain?.name}
            </DialogTitle>
          </DialogHeader>
          <div>
            {dnsGuideLoading ? (
              <div className="flex items-center justify-center py-8">
                <Loader2 className="h-6 w-6 animate-spin" />
              </div>
            ) : dnsGuide === undefined || dnsGuide.records.length === 0 ? (
              <Alert>
                <AlertCircle className="h-4 w-4" />
                <AlertDescription>{t("domains.dnsGuideEmpty")}</AlertDescription>
              </Alert>
            ) : (
              <div className="flex flex-col gap-3">
                <p className="text-sm text-muted-foreground">
                  {t("domains.dnsGuideDescription")}
                </p>
                {dnsGuide.records.map((record) => (
                  <div
                    key={`${record.type}-${record.host}`}
                    className="p-4 border border-border"
                  >
                    <div className="flex justify-between items-start mb-2">
                      <div className="flex flex-col gap-1">
                        <div className="flex items-center gap-2">
                          <Badge variant="secondary">
                            {record.type}
                          </Badge>
                          {record.raw_override ? (
                            <Badge
                              variant="outline"
                            >
                              {t("domains.dnsGuideRawBadge")}
                            </Badge>
                          ) : null}
                        </div>
                        <span className="text-sm font-semibold">{record.host}</span>
                      </div>
                      <Badge
                        variant="secondary"
                        className={dnsStatusColorMap[record.status]}
                      >
                        {dnsGuideStatusLabelMap[record.status]}
                      </Badge>
                    </div>
                    <div className="flex flex-col gap-2">
                      <div>
                        <p className="text-xs text-muted-foreground mb-1">
                          {t("dnsGuide.expected")}
                        </p>
                        <code className="block rounded bg-muted px-1 py-0.5 text-xs font-mono whitespace-pre-wrap break-all">
                          {record.expected}
                        </code>
                      </div>
                      <div>
                        <p className="text-xs text-muted-foreground mb-1">
                          {t("dnsGuide.current")}
                        </p>
                        <code className="block rounded bg-muted px-1 py-0.5 text-xs font-mono whitespace-pre-wrap break-all">
                          {record.current ?? t("common.notAvailable")}
                        </code>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setIsDnsOpen(false)}>
              {t("common.close")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Catch-All Dialog */}
      <Dialog open={isCatchAllOpen} onOpenChange={setIsCatchAllOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>
              {t("domains.catchAll")} — {selectedDomain?.name}
            </DialogTitle>
          </DialogHeader>
          <div className="space-y-1.5">
            <Label>{t("domains.catchAllAddress")}</Label>
            <Input
              value={catchAllAddress}
              onChange={(e) => setCatchAllAddress(e.target.value)}
              placeholder={t("domains.catchAllExample")}
            />
          </div>
          <DialogFooter>
            <div className="flex items-center gap-2">
              {selectedDomain?.catch_all_address && (
                <Button
                  variant="destructive"
                  onClick={handleDeleteCatchAll}
                  disabled={deleteCatchAll.isPending}
                >
                  {deleteCatchAll.isPending && (
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                  )}
                  {t("common.delete")}
                </Button>
              )}
              <Button variant="outline" onClick={() => setIsCatchAllOpen(false)}>
                {t("common.cancel")}
              </Button>
              <Button
                onClick={handleSetCatchAll}
                disabled={setCatchAll.isPending || !catchAllAddress}
              >
                {setCatchAll.isPending && (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                )}
                {t("common.save")}
              </Button>
            </div>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Routing Dialog */}
      <Dialog open={isRoutingOpen} onOpenChange={setIsRoutingOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>
              {t("domains.routing")} — {selectedDomain?.name}
            </DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-4">
            <p className="text-sm text-muted-foreground">
              {t("domains.routingIntro")}
            </p>
            <div className="space-y-1.5">
              <Label>{t("domains.routingPostmaster")}</Label>
              <Select value={routingPostmasterMailboxId || "__none__"} onValueChange={(val) => setRoutingPostmasterMailboxId(val === "__none__" || val === null ? "" : val)} items={{ __none__: t("domains.routingSelectMailbox"), ...Object.fromEntries(domainMailboxes?.items.map((mb) => [mb.id, mb.address]) ?? []) }}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={t("domains.routingSelectMailbox")} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__none__">{t("domains.routingSelectMailbox")}</SelectItem>
                  {domainMailboxes?.items.map((mailbox) => (
                    <SelectItem key={mailbox.id} value={mailbox.id}>
                      {mailbox.address}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">
                {t("domains.routingPostmasterHelp")}
              </p>
            </div>
            <div className="space-y-1.5">
              <Label>{t("domains.routingAbuse")}</Label>
              <Select value={routingAbuseMailboxId || "__none__"} onValueChange={(val) => setRoutingAbuseMailboxId(val === "__none__" || val === null ? "" : val)} items={{ __none__: t("domains.routingSelectMailbox"), ...Object.fromEntries(domainMailboxes?.items.map((mb) => [mb.id, mb.address]) ?? []) }}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={t("domains.routingSelectMailbox")} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__none__">{t("domains.routingSelectMailbox")}</SelectItem>
                  {domainMailboxes?.items.map((mailbox) => (
                    <SelectItem key={mailbox.id} value={mailbox.id}>
                      {mailbox.address}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">
                {t("domains.routingAbuseHelp")}
              </p>
            </div>
            <div className="space-y-1.5">
              <Label>{t("domains.routingCatchAll")}</Label>
              <Select value={routingCatchAllMailboxId || "__none__"} onValueChange={(val) => setRoutingCatchAllMailboxId(val === "__none__" || val === null ? "" : val)} items={{ __none__: t("domains.routingSelectMailbox"), ...Object.fromEntries(domainMailboxes?.items.map((mb) => [mb.id, mb.address]) ?? []) }}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={t("domains.routingSelectMailbox")} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__none__">{t("domains.routingSelectMailbox")}</SelectItem>
                  {domainMailboxes?.items.map((mailbox) => (
                    <SelectItem key={mailbox.id} value={mailbox.id}>
                      {mailbox.address}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">
                {t("domains.routingCatchAllHelp")}
              </p>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setIsRoutingOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              onClick={handleSaveRouting}
              disabled={updateDomainRouting.isPending}
            >
              {updateDomainRouting.isPending && (
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              )}
              {t("common.save")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* DNS Overrides Dialog */}
      <Dialog open={isOverridesOpen} onOpenChange={setIsOverridesOpen}>
        <DialogContent className="max-w-xl max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>
              {t("domains.dnsOverrides")} — {selectedDomain?.name}
            </DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-5">
            <p className="text-sm text-muted-foreground">
              {t("domains.dnsOverridesIntro")}
            </p>

            <div className="flex items-center gap-3">
              <Label className="mb-0">{t("domains.useGlobalDefaults")}</Label>
              <Switch
                checked={dnsOverrideForm.use_global_defaults ?? false}
                onCheckedChange={(checked) => {
                  setDnsOverrideForm((current) => ({
                    ...current,
                    use_global_defaults: checked,
                  }));
                }}
              />
            </div>

            <Separator />

            <div className="space-y-1.5">
              <Label>{t("settings.dkimRecordType")}</Label>
              <Select value={dnsOverrideForm.dkim_record_type ?? "__default__"} onValueChange={(val) => setNullableField("dkim_record_type", val === "__default__" || val === null ? "" : val)} items={{ __default__: t("domains.globalDefault"), cname: t("settings.dkimCname"), txt: t("settings.dkimTxt") }}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={t("domains.globalDefault")} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__default__">{t("domains.globalDefault")}</SelectItem>
                  <SelectItem value="cname">{t("settings.dkimCname")}</SelectItem>
                  <SelectItem value="txt">{t("settings.dkimTxt")}</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label>{t("domains.dkimCnameTarget")}</Label>
              <Input
                value={dnsOverrideForm.dkim_cname_target ?? ""}
                onChange={(e) => setNullableField("dkim_cname_target", e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <Label>{t("settings.spfExtraIncludes")}</Label>
              <Input
                value={dnsOverrideForm.spf_extra_includes ?? ""}
                onChange={(e) => setNullableField("spf_extra_includes", e.target.value)}
              />
            </div>

            <Separator />

            <div className="space-y-1.5">
              <Label>{t("settings.dmarcPolicy")}</Label>
              <Select value={dnsOverrideForm.dmarc_policy ?? "__default__"} onValueChange={(val) => setNullableField("dmarc_policy", val === "__default__" || val === null ? "" : val)} items={{ __default__: t("domains.globalDefault"), none: t("settings.dmarcPolicyNone"), quarantine: t("settings.dmarcPolicyQuarantine"), reject: t("settings.dmarcPolicyReject") }}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={t("domains.globalDefault")} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__default__">{t("domains.globalDefault")}</SelectItem>
                  <SelectItem value="none">{t("settings.dmarcPolicyNone")}</SelectItem>
                  <SelectItem value="quarantine">{t("settings.dmarcPolicyQuarantine")}</SelectItem>
                  <SelectItem value="reject">{t("settings.dmarcPolicyReject")}</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label>{t("settings.dmarcSp")}</Label>
              <Select value={dnsOverrideForm.dmarc_sp ?? "__default__"} onValueChange={(val) => setNullableField("dmarc_sp", val === "__default__" || val === null ? "" : val)} items={{ __default__: t("domains.globalDefault"), none: t("settings.dmarcPolicyNone"), quarantine: t("settings.dmarcPolicyQuarantine"), reject: t("settings.dmarcPolicyReject") }}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={t("domains.globalDefault")} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__default__">{t("domains.globalDefault")}</SelectItem>
                  <SelectItem value="none">{t("settings.dmarcPolicyNone")}</SelectItem>
                  <SelectItem value="quarantine">{t("settings.dmarcPolicyQuarantine")}</SelectItem>
                  <SelectItem value="reject">{t("settings.dmarcPolicyReject")}</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label>{t("settings.dmarcPct")}</Label>
              <Input
                type="number"
                min={0}
                max={100}
                value={dnsOverrideForm.dmarc_pct ?? ""}
                onChange={(e) => setNullableNumberField("dmarc_pct", e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <Label>{t("settings.dmarcRua")}</Label>
              <Input
                value={dnsOverrideForm.dmarc_rua ?? ""}
                onChange={(e) => setNullableField("dmarc_rua", e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <Label>{t("settings.dmarcRuf")}</Label>
              <Input
                value={dnsOverrideForm.dmarc_ruf ?? ""}
                onChange={(e) => setNullableField("dmarc_ruf", e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <Label>{t("domains.dmarcAdkim")}</Label>
              <Select value={dnsOverrideForm.dmarc_adkim ?? "__default__"} onValueChange={(val) => setNullableField("dmarc_adkim", val === "__default__" || val === null ? "" : val)} items={{ __default__: t("domains.globalDefault"), r: t("domains.dmarcAlignRelaxed"), s: t("domains.dmarcAlignStrict") }}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={t("domains.globalDefault")} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__default__">{t("domains.globalDefault")}</SelectItem>
                  <SelectItem value="r">{t("domains.dmarcAlignRelaxed")}</SelectItem>
                  <SelectItem value="s">{t("domains.dmarcAlignStrict")}</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label>{t("domains.dmarcAspf")}</Label>
              <Select value={dnsOverrideForm.dmarc_aspf ?? "__default__"} onValueChange={(val) => setNullableField("dmarc_aspf", val === "__default__" || val === null ? "" : val)} items={{ __default__: t("domains.globalDefault"), r: t("domains.dmarcAlignRelaxed"), s: t("domains.dmarcAlignStrict") }}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={t("domains.globalDefault")} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__default__">{t("domains.globalDefault")}</SelectItem>
                  <SelectItem value="r">{t("domains.dmarcAlignRelaxed")}</SelectItem>
                  <SelectItem value="s">{t("domains.dmarcAlignStrict")}</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label>{t("domains.dmarcFo")}</Label>
              <Input
                value={dnsOverrideForm.dmarc_fo ?? ""}
                onChange={(e) => setNullableField("dmarc_fo", e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <Label>{t("domains.dmarcRf")}</Label>
              <Input
                value={dnsOverrideForm.dmarc_rf ?? ""}
                onChange={(e) => setNullableField("dmarc_rf", e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <Label>{t("domains.dmarcRi")}</Label>
              <Input
                type="number"
                min={0}
                value={dnsOverrideForm.dmarc_ri ?? ""}
                onChange={(e) => setNullableNumberField("dmarc_ri", e.target.value)}
              />
            </div>

            <Separator />

            <div className="space-y-1.5">
              <Label>{t("settings.mtaStsMode")}</Label>
              <Select value={dnsOverrideForm.mta_sts_mode ?? "__default__"} onValueChange={(val) => setNullableField("mta_sts_mode", val === "__default__" || val === null ? "" : val)} items={{ __default__: t("domains.globalDefault"), testing: t("settings.mtaStsTesting"), enforce: t("settings.mtaStsEnforce"), none: t("settings.mtaStsNone") }}>
                <SelectTrigger className="w-full">
                  <SelectValue placeholder={t("domains.globalDefault")} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="__default__">{t("domains.globalDefault")}</SelectItem>
                  <SelectItem value="testing">{t("settings.mtaStsTesting")}</SelectItem>
                  <SelectItem value="enforce">{t("settings.mtaStsEnforce")}</SelectItem>
                  <SelectItem value="none">{t("settings.mtaStsNone")}</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label>{t("settings.tlsRptRua")}</Label>
              <Input
                value={dnsOverrideForm.tls_rpt_rua ?? ""}
                onChange={(e) => setNullableField("tls_rpt_rua", e.target.value)}
              />
            </div>

            <Separator />

            <div className="flex flex-col gap-3">
              <h3 className="text-sm font-semibold">{t("domains.rawOverrides")}</h3>
              <p className="text-sm text-muted-foreground">
                {t("domains.rawOverridesIntro")}
              </p>

              <div className="space-y-1.5">
                <Label>{t("domains.rawSpf")}</Label>
                <Textarea
                  value={dnsOverrideForm.raw_spf ?? ""}
                  onChange={(e) => setNullableField("raw_spf", e.target.value)}
                />
              </div>
              {dnsOverrideForm.raw_spf ? (
                <Alert>
                  <AlertCircle className="h-4 w-4" />
                  <AlertDescription>{t("domains.rawOverrideActive")}</AlertDescription>
                </Alert>
              ) : null}

              <div className="space-y-1.5">
                <Label>{t("domains.rawDkim")}</Label>
                <Textarea
                  value={dnsOverrideForm.raw_dkim ?? ""}
                  onChange={(e) => setNullableField("raw_dkim", e.target.value)}
                />
              </div>
              {dnsOverrideForm.raw_dkim ? (
                <Alert>
                  <AlertCircle className="h-4 w-4" />
                  <AlertDescription>{t("domains.rawOverrideActive")}</AlertDescription>
                </Alert>
              ) : null}

              <div className="space-y-1.5">
                <Label>{t("domains.rawDmarc")}</Label>
                <Textarea
                  value={dnsOverrideForm.raw_dmarc ?? ""}
                  onChange={(e) => setNullableField("raw_dmarc", e.target.value)}
                />
              </div>
              {dnsOverrideForm.raw_dmarc ? (
                <Alert>
                  <AlertCircle className="h-4 w-4" />
                  <AlertDescription>{t("domains.rawOverrideActive")}</AlertDescription>
                </Alert>
              ) : null}

              <div className="space-y-1.5">
                <Label>{t("domains.rawMtaSts")}</Label>
                <Textarea
                  value={dnsOverrideForm.raw_mta_sts ?? ""}
                  onChange={(e) => setNullableField("raw_mta_sts", e.target.value)}
                />
              </div>
              {dnsOverrideForm.raw_mta_sts ? (
                <Alert>
                  <AlertCircle className="h-4 w-4" />
                  <AlertDescription>{t("domains.rawOverrideActive")}</AlertDescription>
                </Alert>
              ) : null}

              <div className="space-y-1.5">
                <Label>{t("domains.rawTlsRpt")}</Label>
                <Textarea
                  value={dnsOverrideForm.raw_tls_rpt ?? ""}
                  onChange={(e) => setNullableField("raw_tls_rpt", e.target.value)}
                />
              </div>
              {dnsOverrideForm.raw_tls_rpt ? (
                <Alert>
                  <AlertCircle className="h-4 w-4" />
                  <AlertDescription>{t("domains.rawOverrideActive")}</AlertDescription>
                </Alert>
              ) : null}
            </div>
          </div>
          <DialogFooter>
            <div className="flex items-center gap-2">
              <Button
                variant="destructive"
                onClick={handleResetDnsOverrides}
                disabled={deleteDnsOverrides.isPending}
              >
                {deleteDnsOverrides.isPending && (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                )}
                {t("domains.dnsOverridesReset")}
              </Button>
              <Button variant="outline" onClick={() => setIsOverridesOpen(false)}>
                {t("common.cancel")}
              </Button>
              <Button
                onClick={handleSaveDnsOverrides}
                disabled={upsertDnsOverrides.isPending}
              >
                {upsertDnsOverrides.isPending && (
                  <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                )}
                {t("common.save")}
              </Button>
            </div>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
