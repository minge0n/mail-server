import { Loader2, Plus, Trash2, Users, ChevronRight } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useDomains } from "@/api/hooks/useDomains";
import {
  useMailingLists,
  useCreateMailingList,
  useDeleteMailingList,
  type MailingListItem,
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

export default function MailingLists() {
  const { t } = useTranslation();
  const { data: domains } = useDomains();
  const [domainFilter, setDomainFilter] = useState<string>();
  const { data: lists, isLoading } = useMailingLists(domainFilter);
  const createMut = useCreateMailingList();
  const deleteMut = useDeleteMailingList();

  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({ domain_id: "", address: "", name: "", description: "" });

  function resetForm() {
    setForm({ domain_id: "", address: "", name: "", description: "" });
  }

  async function handleCreate() {
    try {
      await createMut.mutateAsync(form);
      toast.success(t("mailingLists.created"));
      setShowCreate(false);
      resetForm();
    } catch {
      toast.error(t("common.error"));
    }
  }

  async function handleDelete(id: string) {
    try {
      await deleteMut.mutateAsync(id);
      toast.success(t("mailingLists.deleted"));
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

  return (
    <div>
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-xl font-bold">{t("mailingLists.title")}</h1>
        <div className="flex items-center gap-2">
          <Select value={domainFilter ?? "__all"} onValueChange={(v) => setDomainFilter(!v || v === "__all" ? undefined : v)}>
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
          <Button size="sm" onClick={() => { resetForm(); setShowCreate(true); }}>
            <Plus className="h-4 w-4 mr-1" />
            {t("mailingLists.create")}
          </Button>
        </div>
      </div>

      {!lists?.length ? (
        <p className="text-sm text-muted-foreground py-8 text-center">{t("mailingLists.empty")}</p>
      ) : (
        <div className="grid gap-3">
          {lists.map((ml) => (
            <div
              key={ml.id}
              className="border border-border rounded-lg p-4 flex items-center justify-between hover:bg-muted/30 transition-colors"
            >
              <div className="flex-1">
                <div className="flex items-center gap-2 mb-1">
                  <span className="font-medium">{ml.name}</span>
                  <Badge variant={ml.is_active ? "default" : "outline"} className="text-[10px]">
                    {ml.is_active ? t("mailingLists.active") : t("mailingLists.inactive")}
                  </Badge>
                </div>
                <p className="text-sm text-muted-foreground font-mono">{ml.address}</p>
                {ml.description && (
                  <p className="text-xs text-muted-foreground mt-1">{ml.description}</p>
                )}
              </div>
              <div className="flex items-center gap-4">
                <div className="flex items-center gap-1 text-sm text-muted-foreground">
                  <Users className="h-4 w-4" />
                  <span>{ml.subscriber_count}</span>
                </div>
                <Button variant="ghost" size="icon" onClick={() => handleDelete(ml.id)}>
                  <Trash2 className="h-4 w-4 text-red-500" />
                </Button>
              </div>
            </div>
          ))}
        </div>
      )}

      <Dialog open={showCreate} onOpenChange={setShowCreate}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("mailingLists.create")}</DialogTitle>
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
              <Label>{t("mailingLists.address")}</Label>
              <Input
                placeholder="newsletter@example.com"
                value={form.address}
                onChange={(e) => setForm({ ...form, address: e.target.value })}
              />
            </div>
            <div>
              <Label>{t("mailingLists.name")}</Label>
              <Input
                placeholder={t("mailingLists.namePlaceholder")}
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
              />
            </div>
            <div>
              <Label>{t("mailingLists.description")}</Label>
              <Input
                value={form.description}
                onChange={(e) => setForm({ ...form, description: e.target.value })}
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setShowCreate(false)}>{t("common.cancel")}</Button>
            <Button onClick={handleCreate} disabled={!form.domain_id || !form.address || !form.name}>
              {t("common.create")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
