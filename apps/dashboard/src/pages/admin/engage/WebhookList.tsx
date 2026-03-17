import { Loader2, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useDomains } from "@/api/hooks/useDomains";
import {
  useWebhooks,
  useCreateWebhook,
  useDeleteWebhook,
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

const EVENT_TYPES = ["delivered", "bounced", "failed", "opened", "clicked", "complained", "unsubscribed"] as const;

export default function WebhookList() {
  const { t } = useTranslation();
  const { data: domains } = useDomains();
  const [domainFilter, setDomainFilter] = useState<string>();
  const { data: webhooks, isLoading } = useWebhooks(domainFilter);
  const createMut = useCreateWebhook();
  const deleteMut = useDeleteWebhook();

  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({ domain_id: "", url: "", event_types: [...EVENT_TYPES] as string[] });

  function resetForm() {
    setForm({ domain_id: "", url: "", event_types: [...EVENT_TYPES] });
  }

  async function handleCreate() {
    try {
      await createMut.mutateAsync({ domain_id: form.domain_id, url: form.url, event_types: form.event_types });
      toast.success(t("webhooks.created"));
      setShowCreate(false);
      resetForm();
    } catch {
      toast.error(t("common.error"));
    }
  }

  async function handleDelete(id: string) {
    try {
      await deleteMut.mutateAsync(id);
      toast.success(t("webhooks.deleted"));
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
        <h1 className="text-xl font-bold">{t("webhooks.title")}</h1>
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
            {t("webhooks.create")}
          </Button>
        </div>
      </div>

      {!webhooks?.length ? (
        <p className="text-sm text-muted-foreground py-8 text-center">{t("webhooks.empty")}</p>
      ) : (
        <div className="border border-border rounded-lg overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-muted/50">
              <tr>
                <th className="text-left px-4 py-2 font-medium">{t("webhooks.url")}</th>
                <th className="text-left px-4 py-2 font-medium">{t("webhooks.events")}</th>
                <th className="text-left px-4 py-2 font-medium">{t("webhooks.status")}</th>
                <th className="text-right px-4 py-2 font-medium">{t("common.delete")}</th>
              </tr>
            </thead>
            <tbody>
              {webhooks.map((wh) => (
                <tr key={wh.id} className="border-t border-border">
                  <td className="px-4 py-2 font-mono text-xs">{wh.url}</td>
                  <td className="px-4 py-2">
                    <div className="flex flex-wrap gap-1">
                      {wh.event_types.map((et) => (
                        <Badge key={et} variant="secondary" className="text-[10px]">{et}</Badge>
                      ))}
                    </div>
                  </td>
                  <td className="px-4 py-2">
                    <Badge variant={wh.is_active ? "default" : "outline"}>
                      {wh.is_active ? t("webhooks.active") : t("webhooks.inactive")}
                    </Badge>
                  </td>
                  <td className="px-4 py-2 text-right">
                    <Button variant="ghost" size="icon" onClick={() => handleDelete(wh.id)}>
                      <Trash2 className="h-4 w-4 text-red-500" />
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Dialog open={showCreate} onOpenChange={setShowCreate}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("webhooks.create")}</DialogTitle>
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
              <Label>{t("webhooks.url")}</Label>
              <Input
                placeholder="https://example.com/webhook"
                value={form.url}
                onChange={(e) => setForm({ ...form, url: e.target.value })}
              />
            </div>
            <div>
              <Label>{t("webhooks.events")}</Label>
              <div className="flex flex-wrap gap-2 mt-1">
                {EVENT_TYPES.map((et) => (
                  <label key={et} className="flex items-center gap-1 text-sm">
                    <input
                      type="checkbox"
                      checked={form.event_types.includes(et)}
                      onChange={(e) => {
                        const next = e.target.checked
                          ? [...form.event_types, et]
                          : form.event_types.filter((x) => x !== et);
                        setForm({ ...form, event_types: next });
                      }}
                    />
                    {et}
                  </label>
                ))}
              </div>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setShowCreate(false)}>{t("common.cancel")}</Button>
            <Button onClick={handleCreate} disabled={!form.domain_id || !form.url}>{t("common.create")}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
