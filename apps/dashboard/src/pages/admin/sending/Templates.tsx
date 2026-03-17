import { Loader2, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useDomains } from "@/api/hooks/useDomains";
import {
  useTemplates,
  useCreateTemplate,
  useUpdateTemplate,
  useDeleteTemplate,
  type EmailTemplate,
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
import { Textarea } from "@/components/ui/textarea";
import { toast } from "sonner";

export default function Templates() {
  const { t } = useTranslation();
  const { data: domains } = useDomains();
  const [domainFilter, setDomainFilter] = useState<string>();
  const { data: templates, isLoading } = useTemplates(domainFilter);
  const createMut = useCreateTemplate();
  const updateMut = useUpdateTemplate();
  const deleteMut = useDeleteTemplate();

  const [showCreate, setShowCreate] = useState(false);
  const [editing, setEditing] = useState<EmailTemplate | null>(null);

  // Form state
  const [form, setForm] = useState({
    domain_id: "",
    name: "",
    description: "",
    subject: "",
    html_body: "",
    text_body: "",
  });

  function resetForm() {
    setForm({ domain_id: "", name: "", description: "", subject: "", html_body: "", text_body: "" });
  }

  function openCreate() {
    resetForm();
    setEditing(null);
    setShowCreate(true);
  }

  function openEdit(tpl: EmailTemplate) {
    setForm({
      domain_id: tpl.domain_id,
      name: tpl.name,
      description: tpl.description ?? "",
      subject: tpl.subject ?? "",
      html_body: tpl.html_body ?? "",
      text_body: tpl.text_body ?? "",
    });
    setEditing(tpl);
    setShowCreate(true);
  }

  async function handleSave() {
    try {
      if (editing) {
        await updateMut.mutateAsync({ id: editing.id, ...form });
        toast.success(t("templates.updated"));
      } else {
        await createMut.mutateAsync({ ...form, domain_id: form.domain_id, name: form.name });
        toast.success(t("templates.created"));
      }
      setShowCreate(false);
      resetForm();
      setEditing(null);
    } catch {
      toast.error(t("common.error"));
    }
  }

  async function handleDelete(id: string) {
    try {
      await deleteMut.mutateAsync(id);
      toast.success(t("templates.deleted"));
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
        <h1 className="text-xl font-bold">{t("templates.title")}</h1>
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
          <Button size="sm" onClick={openCreate}>
            <Plus className="h-4 w-4 mr-1" />
            {t("templates.create")}
          </Button>
        </div>
      </div>

      {!templates?.length ? (
        <p className="text-sm text-muted-foreground py-8 text-center">{t("templates.empty")}</p>
      ) : (
        <div className="border border-border rounded-lg overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-muted/50">
              <tr>
                <th className="text-left px-4 py-2 font-medium">{t("templates.name")}</th>
                <th className="text-left px-4 py-2 font-medium">{t("templates.subject")}</th>
                <th className="text-left px-4 py-2 font-medium">{t("templates.variables")}</th>
                <th className="text-left px-4 py-2 font-medium">{t("templates.version")}</th>
                <th className="text-right px-4 py-2 font-medium">{t("common.delete")}</th>
              </tr>
            </thead>
            <tbody>
              {templates.map((tpl) => (
                <tr
                  key={tpl.id}
                  className="border-t border-border hover:bg-muted/30 cursor-pointer"
                  onClick={() => openEdit(tpl)}
                >
                  <td className="px-4 py-2 font-medium">{tpl.name}</td>
                  <td className="px-4 py-2 text-muted-foreground">{tpl.subject ?? "—"}</td>
                  <td className="px-4 py-2">
                    {tpl.variables.length > 0 ? (
                      <div className="flex flex-wrap gap-1">
                        {tpl.variables.map((v) => (
                          <Badge key={v} variant="secondary" className="text-[10px]">{v}</Badge>
                        ))}
                      </div>
                    ) : "—"}
                  </td>
                  <td className="px-4 py-2">v{tpl.version}</td>
                  <td className="px-4 py-2 text-right">
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={(e) => { e.stopPropagation(); handleDelete(tpl.id); }}
                    >
                      <Trash2 className="h-4 w-4 text-red-500" />
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Create / Edit dialog */}
      <Dialog open={showCreate} onOpenChange={setShowCreate}>
        <DialogContent className="max-w-2xl max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>{editing ? t("templates.edit") : t("templates.create")}</DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-3">
            {!editing && (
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
            )}
            <div>
              <Label>{t("templates.name")}</Label>
              <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </div>
            <div>
              <Label>{t("templates.description")}</Label>
              <Input value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
            </div>
            <div>
              <Label>{t("templates.subject")}</Label>
              <Input value={form.subject} onChange={(e) => setForm({ ...form, subject: e.target.value })} />
            </div>
            <div>
              <Label>{t("templates.htmlBody")}</Label>
              <Textarea
                rows={8}
                className="font-mono text-xs"
                value={form.html_body}
                onChange={(e) => setForm({ ...form, html_body: e.target.value })}
              />
            </div>
            <div>
              <Label>{t("templates.textBody")}</Label>
              <Textarea
                rows={4}
                className="font-mono text-xs"
                value={form.text_body}
                onChange={(e) => setForm({ ...form, text_body: e.target.value })}
              />
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setShowCreate(false)}>{t("common.cancel")}</Button>
            <Button onClick={handleSave} disabled={!form.name || (!editing && !form.domain_id)}>
              {editing ? t("common.save") : t("common.create")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
