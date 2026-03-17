import { AlertCircle, Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";
import { type Domain, useCreateDomain, useDomains, useVerifyDomain } from "@/api/hooks/useDomains";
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
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { toast } from "sonner";

function DnsStatusBadge({ verified, label }: { verified: boolean; label: string }) {
  const { t } = useTranslation();

  return (
    <Tooltip>
      <TooltipTrigger>
        <Badge
          variant="outline"
          className={`${verified ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "border-red-600/30 bg-red-500/10 text-red-600"} text-[10px] px-1 py-0`}
        >
          {label}
        </Badge>
      </TooltipTrigger>
      <TooltipContent>
        {`${label}: ${verified ? t("dnsGuide.status.ok") : t("domains.notVerified")}`}
      </TooltipContent>
    </Tooltip>
  );
}

function dnsScore(d: Domain): number {
  return [d.mx_verified, d.spf_verified, d.dkim_verified, d.dmarc_verified].filter(Boolean).length;
}

export default function DomainList() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { data: domains, isLoading, isError } = useDomains();
  const createDomain = useCreateDomain();
  const verifyDomain = useVerifyDomain();

  const [isOpen, setIsOpen] = useState(false);
  const [newDomain, setNewDomain] = useState("");
  const [search, setSearch] = useState("");

  const handleCreate = () => {
    createDomain.mutate(
      { name: newDomain },
      {
        onSuccess: () => {
          toast.success(t("domains.created"));
          setNewDomain("");
          setIsOpen(false);
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const handleVerify = (e: React.MouseEvent, domain: Domain) => {
    e.stopPropagation();
    verifyDomain.mutate(domain.id, {
      onError: () => {
        toast.error(t("common.error"));
      },
    });
  };

  const filtered = domains?.filter(
    (d) => !search || d.name.toLowerCase().includes(search.toLowerCase()),
  );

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
      <div className="flex items-center justify-between mb-3">
        <h1 className="text-xl font-bold">{t("domains.title")}</h1>
        <Button size="sm" onClick={() => setIsOpen(true)}>
          {t("domains.add")}
        </Button>
      </div>

      <div className="mb-3">
        <Input
          placeholder={t("admin.domains.searchPlaceholder")}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="max-w-[300px]"
        />
      </div>

      <DataTable>
          <TableHeader>
            <TableRow>
              <TableHead>{t("domains.name")}</TableHead>
              <TableHead>{t("domains.dns")}</TableHead>
              <TableHead>{t("admin.domains.dnsScore")}</TableHead>
              <TableHead>{t("domains.catchAll")}</TableHead>
              <TableHead>{t("domains.status")}</TableHead>
              <TableHead>{t("domains.actions")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {filtered?.map((domain) => (
              <TableRow
                key={domain.id}
                className="cursor-pointer hover:bg-muted/50"
                onClick={() => navigate(`/admin/domains/${domain.id}`)}
              >
                <TableCell className="font-medium text-sm">
                  {domain.name}
                </TableCell>
                <TableCell>
                  <div className="flex items-center gap-0.5">
                    <DnsStatusBadge verified={domain.mx_verified} label={t("dnsGuide.record.mx")} />
                    <DnsStatusBadge verified={domain.spf_verified} label={t("dnsGuide.record.spf")} />
                    <DnsStatusBadge verified={domain.dkim_verified} label={t("dnsGuide.record.dkim")} />
                    <DnsStatusBadge verified={domain.dmarc_verified} label={t("dnsGuide.record.dmarc")} />
                  </div>
                </TableCell>
                <TableCell>
                  <span className={`text-xs ${dnsScore(domain) === 4 ? "text-green-600" : "text-orange-500"}`}>
                    {dnsScore(domain)}/4
                  </span>
                </TableCell>
                <TableCell>
                  {domain.catch_all_address ? (
                    <span className="text-xs font-mono">
                      {domain.catch_all_address}
                    </span>
                  ) : (
                    <span className="text-xs text-muted-foreground">
                      {t("domains.noCatchAll")}
                    </span>
                  )}
                </TableCell>
                <TableCell>
                  <Badge variant="outline" className={`${domain.is_active ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"} text-[10px]`}>
                    {domain.is_active ? t("domains.active") : t("domains.inactive")}
                  </Badge>
                </TableCell>
                <TableCell>
                  <div className="flex items-center gap-1">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={(e) => handleVerify(e, domain)}
                      disabled={verifyDomain.isPending}
                    >
                      {verifyDomain.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                      {t("domains.verify")}
                    </Button>
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
      </DataTable>

      {/* Add Domain Dialog */}
      <Dialog open={isOpen} onOpenChange={setIsOpen}>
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
            <Button variant="outline" size="sm" onClick={() => setIsOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              size="sm"
              onClick={handleCreate}
              disabled={createDomain.isPending || !newDomain}
            >
              {createDomain.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("common.create")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
