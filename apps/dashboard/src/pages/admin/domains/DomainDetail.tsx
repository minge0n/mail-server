import { AlertCircle, Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router";
import {
  useDeleteCatchAll,
  useDomain,
  useDnsGuide,
  useSetCatchAll,
  useVerifyDomain,
} from "@/api/hooks/useDomains";
import { useMailboxes } from "@/api/hooks/useMailboxes";
import DataTable from "@/components/DataTable";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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
import {
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { toast } from "sonner";

export default function DomainDetail() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { id } = useParams<{ id: string }>();
  const { data: domain, isLoading, isError } = useDomain(id);
  const { data: dnsGuide, isLoading: dnsGuideLoading } = useDnsGuide(id ?? "");
  const verifyDomain = useVerifyDomain();
  const setCatchAll = useSetCatchAll();
  const deleteCatchAll = useDeleteCatchAll();

  const [catchAllAddress, setCatchAllAddress] = useState("");
  const [dnsOverrides, setDnsOverrides] = useState("");
  const [dmarcPolicy, setDmarcPolicy] = useState("none");
  const [dmarcPct, setDmarcPct] = useState("100");
  const [dmarcRua, setDmarcRua] = useState("");
  const [dmarcRuf, setDmarcRuf] = useState("");

  // Load mailboxes for this domain for routing dropdowns
  const { data: mailboxData } = useMailboxes({
    domain_id: id,
    page_size: 100,
  });

  const [postmasterMailbox, setPostmasterMailbox] = useState("");
  const [abuseMailbox, setAbuseMailbox] = useState("");
  const [catchAllMailbox, setCatchAllMailbox] = useState("");

  const handleVerify = () => {
    if (!id) return;
    verifyDomain.mutate(id, {
      onError: () => {
        toast.error(t("common.error"));
      },
    });
  };

  const handleSaveCatchAll = () => {
    if (!id) return;
    setCatchAll.mutate(
      { domainId: id, address: catchAllAddress },
      {
        onSuccess: () => {
          toast.success(t("domains.catchAllSaved"));
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const handleRemoveCatchAll = () => {
    if (!id) return;
    deleteCatchAll.mutate(id, {
      onSuccess: () => {
        toast.success(t("domains.catchAllRemoved"));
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

  if (isError || !domain) {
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
        <div className="flex items-center gap-3">
          <Button variant="outline" size="sm" onClick={() => navigate("/admin/domains")}>
            {t("common.back")}
          </Button>
          <h1 className="text-xl font-bold">{domain.name}</h1>
          <Badge variant="outline" className={`${domain.is_active ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"} text-xs`}>
            {domain.is_active ? t("domains.active") : t("domains.inactive")}
          </Badge>
        </div>
        <Button size="sm" onClick={handleVerify} disabled={verifyDomain.isPending}>
          {verifyDomain.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
          {t("domains.verify")}
        </Button>
      </div>

      <Tabs defaultValue="general">
        <TabsList>
          <TabsTrigger value="general">{t("admin.domains.tabGeneral")}</TabsTrigger>
          <TabsTrigger value="dnsGuide">{t("admin.domains.tabDnsGuide")}</TabsTrigger>
          <TabsTrigger value="dnsOverrides">{t("admin.domains.tabDnsOverrides")}</TabsTrigger>
          <TabsTrigger value="routing">{t("admin.domains.tabRouting")}</TabsTrigger>
        </TabsList>

        {/* General Tab */}
        <TabsContent value="general">
          <div className="border border-border p-4">
            <div className="flex flex-col gap-4">
              <div className="flex items-center gap-6">
                <div className="flex flex-col gap-1">
                  <span className="text-xs text-muted-foreground font-medium">
                    {t("domains.name")}
                  </span>
                  <span className="font-semibold">{domain.name}</span>
                </div>
                <div className="flex flex-col gap-1">
                  <span className="text-xs text-muted-foreground font-medium">
                    {t("admin.domains.createdAt")}
                  </span>
                  <span className="text-sm">{new Date(domain.created_at).toLocaleDateString()}</span>
                </div>
              </div>

              <Separator />

              <p className="font-medium text-sm">
                {t("domains.dns")}
              </p>
              <div className="flex items-center gap-2">
                {[
                  { key: "mx_verified", label: "MX" },
                  { key: "spf_verified", label: "SPF" },
                  { key: "dkim_verified", label: "DKIM" },
                  { key: "dmarc_verified", label: "DMARC" },
                ].map(({ key, label }) => (
                  <Badge
                    key={key}
                    variant="outline"
                    className={`${domain[key as keyof typeof domain] ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "border-red-600/30 bg-red-500/10 text-red-600"} px-2 py-0.5`}
                  >
                    {label}:{" "}
                    {domain[key as keyof typeof domain]
                      ? t("domains.verified")
                      : t("domains.notVerified")}
                  </Badge>
                ))}
              </div>

              <Separator />

              <p className="font-medium text-sm">
                {t("domains.catchAll")}
              </p>
              <div className="flex items-center gap-2">
                <Input
                  value={catchAllAddress || domain.catch_all_address || ""}
                  onChange={(e) => setCatchAllAddress(e.target.value)}
                  placeholder="catchall@example.com"
                  className="max-w-[300px]"
                />
                <Button
                  size="sm"
                  onClick={handleSaveCatchAll}
                  disabled={setCatchAll.isPending || !catchAllAddress}
                >
                  {setCatchAll.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                  {t("common.save")}
                </Button>
                {domain.catch_all_address && (
                  <Button
                    size="sm"
                    variant="outline"
                    className=""
                    onClick={handleRemoveCatchAll}
                    disabled={deleteCatchAll.isPending}
                  >
                    {deleteCatchAll.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                    {t("common.delete")}
                  </Button>
                )}
              </div>
            </div>
          </div>
        </TabsContent>

        {/* DNS Guide Tab */}
        <TabsContent value="dnsGuide">
          <div className="border border-border p-4">
            <div className="flex flex-col gap-3">
              <p className="text-sm text-muted-foreground mb-2">
                {t("admin.domains.dnsGuideDesc")}
              </p>
              {dnsGuideLoading ? (
                <div className="flex items-center justify-center py-8">
                  <Loader2 className="h-6 w-6 animate-spin" />
                </div>
              ) : dnsGuide === undefined || dnsGuide.records.length === 0 ? (
                <p className="text-muted-foreground text-sm">
                  {t("admin.domains.noDnsRecords")}
                </p>
              ) : (
                <DataTable>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t("admin.domains.recordType")}</TableHead>
                      <TableHead>{t("admin.domains.recordName")}</TableHead>
                      <TableHead>{t("dnsGuide.expected")}</TableHead>
                      <TableHead>{t("dnsGuide.current")}</TableHead>
                      <TableHead>{t("domains.status")}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {dnsGuide.records.map((rec) => (
                      <TableRow key={`${rec.type}-${rec.host}`}>
                        <TableCell>
                          <Badge className="bg-primary text-primary-foreground text-[10px]">
                            {rec.type}
                          </Badge>
                        </TableCell>
                        <TableCell>
                          <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">{rec.host}</code>
                        </TableCell>
                        <TableCell className="max-w-[320px]">
                          <code className="block rounded bg-muted px-1 py-0.5 text-xs font-mono whitespace-pre-wrap break-all">
                            {rec.expected}
                          </code>
                        </TableCell>
                        <TableCell className="max-w-[320px]">
                          <code className="block rounded bg-muted px-1 py-0.5 text-xs font-mono whitespace-pre-wrap break-all">
                            {rec.current ?? t("common.notAvailable")}
                          </code>
                        </TableCell>
                        <TableCell>
                          <Badge
                            variant="outline"
                            className={`text-[10px] ${
                              rec.status === "ok"
                                ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600"
                                : rec.status === "missing"
                                  ? "border-amber-600/30 bg-amber-500/10 text-amber-600"
                                  : "border-red-600/30 bg-red-500/10 text-red-600"
                            }`}
                          >
                            {rec.status === "ok"
                              ? t("dnsGuide.status.ok")
                              : rec.status === "missing"
                                ? t("dnsGuide.status.missing")
                                : rec.status === "mismatch"
                                  ? t("dnsGuide.status.mismatch")
                                  : t("dnsGuide.status.misconfigured")}
                          </Badge>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </DataTable>
              )}
            </div>
          </div>
        </TabsContent>

        {/* DNS Overrides Tab (9D-09) */}
        <TabsContent value="dnsOverrides">
          <div className="border border-border p-4">
            <div className="flex flex-col gap-4">
              <h3 className="text-sm font-semibold">{t("admin.domains.dmarcAdvanced")}</h3>
              <div className="flex items-end gap-4">
                <div className="space-y-1.5 max-w-[150px]">
                  <Label>{t("admin.domains.dmarcPolicy")}</Label>
                  <Select value={dmarcPolicy} onValueChange={(val) => { if (val) setDmarcPolicy(val); }} items={{ none: "none", quarantine: "quarantine", reject: "reject" }}>
                    <SelectTrigger className="w-full">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="none">none</SelectItem>
                      <SelectItem value="quarantine">quarantine</SelectItem>
                      <SelectItem value="reject">reject</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5 max-w-[100px]">
                  <Label>{t("admin.domains.dmarcPct")}</Label>
                  <Input
                    value={dmarcPct}
                    onChange={(e) => setDmarcPct(e.target.value)}
                    type="number"
                    min={0}
                    max={100}
                  />
                </div>
                <div className="space-y-1.5 max-w-[250px]">
                  <Label>{t("admin.domains.dmarcRua")}</Label>
                  <Input
                    value={dmarcRua}
                    onChange={(e) => setDmarcRua(e.target.value)}
                    placeholder="mailto:dmarc@example.com"
                  />
                </div>
                <div className="space-y-1.5 max-w-[250px]">
                  <Label>{t("admin.domains.dmarcRuf")}</Label>
                  <Input
                    value={dmarcRuf}
                    onChange={(e) => setDmarcRuf(e.target.value)}
                    placeholder="mailto:forensic@example.com"
                  />
                </div>
              </div>

              <Separator />

              <h3 className="text-sm font-semibold">{t("admin.domains.rawOverrides")}</h3>
              <p className="text-xs text-muted-foreground">
                {t("admin.domains.rawOverridesDesc")}
              </p>
              <Textarea
                value={dnsOverrides}
                onChange={(e) => setDnsOverrides(e.target.value)}
                placeholder={`# One record per line\n_dmarc.example.com TXT "v=DMARC1; p=reject; pct=100;"\nexample.com MX 10 mail.example.com`}
                className="font-mono text-xs min-h-[120px]"
              />
              <Button size="sm" className="self-start">
                {t("common.save")}
              </Button>
            </div>
          </div>
        </TabsContent>

        {/* Routing Tab (9D-09) */}
        <TabsContent value="routing">
          <div className="border border-border p-4">
            <div className="flex flex-col gap-4">
              <p className="text-sm text-muted-foreground">
                {t("admin.domains.routingDesc")}
              </p>

              <div className="space-y-1.5 max-w-[400px]">
                <Label>{t("admin.domains.postmasterMailbox")}</Label>
                <Select value={postmasterMailbox || "__none__"} onValueChange={(val) => setPostmasterMailbox(val === "__none__" || val === null ? "" : val)} items={{ __none__: t("admin.domains.selectMailbox"), ...Object.fromEntries(mailboxData?.items.map((mb) => [mb.id, mb.address]) ?? []) }}>
                  <SelectTrigger className="w-full">
                    <SelectValue placeholder={t("admin.domains.selectMailbox")} />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="__none__">{t("admin.domains.selectMailbox")}</SelectItem>
                    {mailboxData?.items.map((mb) => (
                      <SelectItem key={mb.id} value={mb.id}>
                        {mb.address}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5 max-w-[400px]">
                <Label>{t("admin.domains.abuseMailbox")}</Label>
                <Select value={abuseMailbox || "__none__"} onValueChange={(val) => setAbuseMailbox(val === "__none__" || val === null ? "" : val)} items={{ __none__: t("admin.domains.selectMailbox"), ...Object.fromEntries(mailboxData?.items.map((mb) => [mb.id, mb.address]) ?? []) }}>
                  <SelectTrigger className="w-full">
                    <SelectValue placeholder={t("admin.domains.selectMailbox")} />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="__none__">{t("admin.domains.selectMailbox")}</SelectItem>
                    {mailboxData?.items.map((mb) => (
                      <SelectItem key={mb.id} value={mb.id}>
                        {mb.address}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="space-y-1.5 max-w-[400px]">
                <Label>{t("admin.domains.catchAllMailbox")}</Label>
                <Select value={catchAllMailbox || "__none__"} onValueChange={(val) => setCatchAllMailbox(val === "__none__" || val === null ? "" : val)} items={{ __none__: t("admin.domains.selectMailbox"), ...Object.fromEntries(mailboxData?.items.map((mb) => [mb.id, mb.address]) ?? []) }}>
                  <SelectTrigger className="w-full">
                    <SelectValue placeholder={t("admin.domains.selectMailbox")} />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="__none__">{t("admin.domains.selectMailbox")}</SelectItem>
                    {mailboxData?.items.map((mb) => (
                      <SelectItem key={mb.id} value={mb.id}>
                        {mb.address}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <Button size="sm" className="self-start">
                {t("common.save")}
              </Button>
            </div>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
