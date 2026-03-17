import { Loader2, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useDomains } from "@/api/hooks/useDomains";
import {
  useSuppressions,
  useCreateSuppression,
  useDeleteSuppression,
} from "@/api/hooks/useSending";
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
import { toast } from "sonner";

const SUPPRESSION_TYPES = ["bounce", "complaint", "unsubscribe", "manual"] as const;

export default function Suppressions() {
  const { t } = useTranslation();
  const { data: domains } = useDomains();

  const [domainFilter, setDomainFilter] = useState<string>();
  const [typeFilter, setTypeFilter] = useState<string>();
  const [page, setPage] = useState(1);

  const { data, isLoading } = useSuppressions({
    domain_id: domainFilter,
    type: typeFilter,
    page,
  });
  const createMut = useCreateSuppression();
  const deleteMut = useDeleteSuppression();

  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({ domain_id: "", address: "", type: "manual", reason: "" });

  function resetForm() {
    setForm({ domain_id: "", address: "", type: "manual", reason: "" });
  }

  async function handleCreate() {
    try {
      await createMut.mutateAsync(form);
      toast.success(t("suppressions.created"));
      setShowCreate(false);
      resetForm();
    } catch {
      toast.error(t("common.error"));
    }
  }

  async function handleDelete(id: string) {
    try {
      await deleteMut.mutateAsync(id);
      toast.success(t("suppressions.deleted"));
    } catch {
      toast.error(t("common.error"));
    }
  }

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-8 w-8 animate-spin" />
      </div>
    );
  }

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const pageSize = 50;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <div>
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-xl font-bold">{t("suppressions.title")}</h1>
        <div className="flex items-center gap-2">
          <Select value={domainFilter ?? "__all"} onValueChange={(v) => { setDomainFilter(!v || v === "__all" ? undefined : v); setPage(1); }}>
            <SelectTrigger className="w-[180px]">
              <SelectValue placeholder={t("mailboxes.allDomains")} />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="__all">{t("mailboxes.allDomains")}</SelectItem>
              {domains?.map((d) => (
                <SelectItem key={d.id} value={d.id}>{d.name}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select value={typeFilter ?? "__all"} onValueChange={(v) => { setTypeFilter(!v || v === "__all" ? undefined : v); setPage(1); }}>
            <SelectTrigger className="w-[150px]">
              <SelectValue placeholder={t("suppressions.allTypes")} />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="__all">{t("suppressions.allTypes")}</SelectItem>
              {SUPPRESSION_TYPES.map((st) => (
                <SelectItem key={st} value={st}>{t(`suppressions.type_${st}`)}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button size="sm" onClick={() => { resetForm(); setShowCreate(true); }}>
            <Plus className="h-4 w-4 mr-1" />
            {t("suppressions.add")}
          </Button>
        </div>
      </div>

      {!items.length ? (
        <p className="text-sm text-muted-foreground py-8 text-center">{t("suppressions.empty")}</p>
      ) : (
        <>
          <div className="border border-border rounded-lg overflow-hidden">
            <table className="w-full text-sm">
              <thead className="bg-muted/50">
                <tr>
                  <th className="text-left px-4 py-2 font-medium">{t("suppressions.address")}</th>
                  <th className="text-left px-4 py-2 font-medium">{t("suppressions.type")}</th>
                  <th className="text-left px-4 py-2 font-medium">{t("suppressions.reason")}</th>
                  <th className="text-left px-4 py-2 font-medium">{t("suppressions.createdAt")}</th>
                  <th className="text-right px-4 py-2 font-medium">{t("common.delete")}</th>
                </tr>
              </thead>
              <tbody>
                {items.map((s) => (
                  <tr key={s.id} className="border-t border-border">
                    <td className="px-4 py-2 font-mono text-xs">{s.address}</td>
                    <td className="px-4 py-2">
                      <Badge variant="outline">{s.type}</Badge>
                    </td>
                    <td className="px-4 py-2 text-muted-foreground">{s.reason ?? "—"}</td>
                    <td className="px-4 py-2 text-muted-foreground">{new Date(s.created_at).toLocaleDateString()}</td>
                    <td className="px-4 py-2 text-right">
                      <Button variant="ghost" size="icon" onClick={() => handleDelete(s.id)}>
                        <Trash2 className="h-4 w-4 text-red-500" />
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {totalPages > 1 && (
            <div className="flex items-center justify-center gap-2 mt-4">
              <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                {t("common.prev")}
              </Button>
              <span className="text-sm text-muted-foreground">{page} / {totalPages}</span>
              <Button variant="outline" size="sm" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>
                {t("common.next")}
              </Button>
            </div>
          )}
        </>
      )}

      {/* Create dialog */}
      <Dialog open={showCreate} onOpenChange={setShowCreate}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("suppressions.add")}</DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-3">
            <div>
              <Label>{t("mailboxes.domain")}</Label>
              <Select value={form.domain_id} onValueChange={(v) => setForm({ ...form, domain_id: v ?? "" })}>
                <SelectTrigger><SelectValue placeholder={t("mailboxes.selectDomain")} /></SelectTrigger>
                <SelectContent>
                  {domains?.map((d) => (
                    <SelectItem key={d.id} value={d.id}>{d.name}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <Label>{t("suppressions.address")}</Label>
              <Input
                placeholder="user@example.com"
                value={form.address}
                onChange={(e) => setForm({ ...form, address: e.target.value })}
              />
            </div>
            <div>
              <Label>{t("suppressions.type")}</Label>
              <Select value={form.type} onValueChange={(v) => setForm({ ...form, type: v ?? "" })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  {SUPPRESSION_TYPES.map((st) => (
                    <SelectItem key={st} value={st}>{t(`suppressions.type_${st}`)}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div>
              <Label>{t("suppressions.reason")}</Label>
              <Input
                value={form.reason}
                onChange={(e) => setForm({ ...form, reason: e.target.value })}
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setShowCreate(false)}>{t("common.cancel")}</Button>
            <Button onClick={handleCreate} disabled={!form.domain_id || !form.address}>
              {t("common.create")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
