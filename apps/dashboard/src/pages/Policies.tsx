import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Loader2, AlertCircle } from "lucide-react";
import { toast } from "sonner";
import {
  type Policy,
  type PolicyStatement,
  useCreatePolicy,
  usePolicies,
} from "@/api/hooks/useRbac";
import DataTable from "@/components/DataTable";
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
import { Textarea } from "@/components/ui/textarea";
import { Separator } from "@/components/ui/separator";
import { Alert, AlertDescription } from "@/components/ui/alert";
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
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";

const ALL_ACTIONS = [
  "users:create",
  "users:read",
  "users:update",
  "users:delete",
  "users:list",
  "domains:create",
  "domains:read",
  "domains:update",
  "domains:delete",
  "domains:list",
  "config:read",
  "config:update",
  "mailbox:create",
  "mailbox:delete",
  "mailbox:update",
  "mailbox:list",
  "apikey:create",
  "apikey:revoke",
  "apikey:list",
  "apikey:admin",
  "mail:read",
  "mail:send",
  "mail:manage",
  "mail:delegate",
];

interface StatementForm {
  effect: "allow" | "deny";
  actions: string[];
  resources: string[];
}

const emptyStatement: StatementForm = {
  effect: "allow",
  actions: [],
  resources: ["*"],
};

export default function Policies() {
  const { t } = useTranslation();

  const { data: policies, isLoading, isError } = usePolicies();
  const createPolicy = useCreatePolicy();

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [isDetailOpen, setIsDetailOpen] = useState(false);

  const [selectedPolicy, setSelectedPolicy] = useState<Policy | null>(null);

  // Create form
  const [newName, setNewName] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [statements, setStatements] = useState<StatementForm[]>([{ ...emptyStatement }]);
  const [useJsonMode, setUseJsonMode] = useState(false);
  const [jsonInput, setJsonInput] = useState("[]");

  const addStatement = () => {
    setStatements((prev) => [...prev, { ...emptyStatement }]);
  };

  const removeStatement = (index: number) => {
    setStatements((prev) => prev.filter((_, i) => i !== index));
  };

  const updateStatement = (index: number, field: keyof StatementForm, value: unknown) => {
    setStatements((prev) => prev.map((s, i) => (i === index ? { ...s, [field]: value } : s)));
  };

  const handleCreate = () => {
    let finalStatements: PolicyStatement[];

    if (useJsonMode) {
      try {
        finalStatements = JSON.parse(jsonInput);
      } catch {
        toast.error(t("policies.invalidJson"));
        return;
      }
    } else {
      finalStatements = statements.map((s) => ({
        effect: s.effect,
        actions: s.actions,
        resources: s.resources,
      }));
    }

    createPolicy.mutate(
      {
        name: newName,
        description: newDescription,
        statements: finalStatements,
      },
      {
        onSuccess: () => {
          toast.success(t("policies.created"));
          setNewName("");
          setNewDescription("");
          setStatements([{ ...emptyStatement }]);
          setJsonInput("[]");
          setIsCreateOpen(false);
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const openDetail = (policy: Policy) => {
    setSelectedPolicy(policy);
    setIsDetailOpen(true);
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
      <div className="mb-6 flex items-center justify-between">
        <h1 className="text-2xl font-semibold">{t("policies.title")}</h1>
        <Button onClick={() => setIsCreateOpen(true)}>{t("policies.create")}</Button>
      </div>

      <DataTable>
        <TableHeader>
          <TableRow>
            <TableHead>{t("policies.name")}</TableHead>
            <TableHead>{t("policies.description")}</TableHead>
            <TableHead>{t("policies.system")}</TableHead>
            <TableHead>{t("policies.roleCount")}</TableHead>
            <TableHead>{t("policies.actions")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {policies?.map((policy) => (
            <TableRow key={policy.id}>
              <TableCell className="font-medium">{policy.name}</TableCell>
              <TableCell className="max-w-[300px] truncate text-sm text-muted-foreground">
                {policy.description}
              </TableCell>
              <TableCell>
                {policy.is_system && (
                  <Badge className="bg-secondary text-secondary-foreground">{t("policies.systemBadge")}</Badge>
                )}
              </TableCell>
              <TableCell>{policy.role_count}</TableCell>
              <TableCell>
                <Button variant="outline" size="sm" onClick={() => openDetail(policy)}>
                  {t("policies.detail")}
                </Button>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </DataTable>

      {/* Create Policy Modal */}
      <Dialog open={isCreateOpen} onOpenChange={setIsCreateOpen}>
        <DialogContent className="max-w-[700px]">
          <DialogHeader>
            <DialogTitle>{t("policies.create")}</DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-4">
            <div className="space-y-1.5">
              <Label>{t("policies.name")}</Label>
              <Input value={newName} onChange={(e) => setNewName(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label>{t("policies.description")}</Label>
              <Input value={newDescription} onChange={(e) => setNewDescription(e.target.value)} />
            </div>

            <Separator />

            <Tabs
              value={useJsonMode ? "json" : "guided"}
              onValueChange={(val) => setUseJsonMode(val === "json")}
              className="w-full"
            >
              <TabsList>
                <TabsTrigger value="guided">{t("policies.guidedMode")}</TabsTrigger>
                <TabsTrigger value="json">{t("policies.jsonMode")}</TabsTrigger>
              </TabsList>

              {/* Guided Mode */}
              <TabsContent value="guided">
                <div className="flex flex-col gap-4">
                  {statements.map((stmt, stmtIndex) => (
                    <div
                      key={`stmt-${stmtIndex}-${stmt.effect}`}
                      className="rounded-md border p-4"
                    >
                      <div className="mb-3 flex items-center justify-between">
                        <span className="font-semibold">
                          {t("policies.statement")} {stmtIndex + 1}
                        </span>
                        {statements.length > 1 && (
                          <Button
                            variant="ghost"
                            size="sm"
                            className="text-destructive"
                            onClick={() => removeStatement(stmtIndex)}
                          >
                            {t("common.delete")}
                          </Button>
                        )}
                      </div>
                      <div className="flex flex-col gap-3">
                        <div className="space-y-1.5">
                          <Label className="text-sm">{t("policies.effect")}</Label>
                          <Select value={stmt.effect} onValueChange={(val) => { if (val) updateStatement(stmtIndex, "effect", val); }} items={{ allow: t("policies.allow"), deny: t("policies.deny") }}>
                            <SelectTrigger className="w-full">
                              <SelectValue />
                            </SelectTrigger>
                            <SelectContent>
                              <SelectItem value="allow">{t("policies.allow")}</SelectItem>
                              <SelectItem value="deny">{t("policies.deny")}</SelectItem>
                            </SelectContent>
                          </Select>
                        </div>
                        <div className="space-y-1.5">
                          <Label className="text-sm">{t("policies.actionsLabel")}</Label>
                          <Select value="__placeholder__" onValueChange={(val) => {
                            if (val && val !== "__placeholder__" && !stmt.actions.includes(val)) {
                              updateStatement(stmtIndex, "actions", [
                                ...stmt.actions,
                                val,
                              ]);
                            }
                          }} items={{ __placeholder__: t("policies.selectAction"), ...Object.fromEntries(ALL_ACTIONS.map((a) => [a, a])) }}>
                            <SelectTrigger className="w-full">
                              <SelectValue placeholder={t("policies.selectAction")} />
                            </SelectTrigger>
                            <SelectContent>
                              <SelectItem value="__placeholder__">{t("policies.selectAction")}</SelectItem>
                              {ALL_ACTIONS.map((a) => (
                                <SelectItem key={a} value={a}>
                                  {a}
                                </SelectItem>
                              ))}
                            </SelectContent>
                          </Select>
                          <div className="mt-2 flex flex-wrap gap-1">
                            {stmt.actions.map((action) => (
                               <Badge
                                key={action}
                                variant="secondary"
                                className="cursor-pointer"
                                onClick={() =>
                                  updateStatement(
                                    stmtIndex,
                                    "actions",
                                    stmt.actions.filter((a) => a !== action),
                                  )
                                }
                              >
                                {action} ×
                              </Badge>
                            ))}
                          </div>
                        </div>
                        <div className="space-y-1.5">
                          <Label className="text-sm">{t("policies.resources")}</Label>
                          <Input
                            value={stmt.resources.join(", ")}
                            onChange={(e) =>
                              updateStatement(
                                stmtIndex,
                                "resources",
                                e.target.value
                                  .split(",")
                                  .map((s) => s.trim())
                                  .filter(Boolean),
                              )
                            }
                            placeholder={t("common.resourceExample")}
                          />
                        </div>
                      </div>
                    </div>
                  ))}
                  <Button variant="outline" onClick={addStatement} className="self-start">
                    {t("policies.addStatement")}
                  </Button>
                </div>
              </TabsContent>

              {/* JSON Mode */}
              <TabsContent value="json">
                <Textarea
                  value={jsonInput}
                  onChange={(e) => setJsonInput(e.target.value)}
                  className="min-h-[200px] font-mono text-sm"
                  placeholder='[{"effect":"allow","actions":["users:read"],"resources":["*"]}]'
                />
              </TabsContent>
            </Tabs>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setIsCreateOpen(false)}>{t("common.cancel")}</Button>
            <Button
              onClick={handleCreate}
              disabled={!newName || createPolicy.isPending}
            >
              {createPolicy.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("common.create")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Policy Detail Modal */}
      {selectedPolicy && (
        <Dialog open={isDetailOpen} onOpenChange={setIsDetailOpen}>
          <DialogContent className="max-w-xl">
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2">
                <span>{selectedPolicy.name}</span>
                {selectedPolicy.is_system && (
                  <Badge className="bg-secondary text-secondary-foreground">{t("policies.systemBadge")}</Badge>
                )}
              </DialogTitle>
            </DialogHeader>
            <div className="flex flex-col gap-4">
              <p className="text-sm text-muted-foreground">
                {selectedPolicy.description}
              </p>
              <Separator />
              <h3 className="text-sm font-semibold">{t("policies.statements")}</h3>
              {selectedPolicy.statements.map((stmt) => (
                <div
                  key={`${stmt.effect}-${stmt.actions.join(",")}`}
                  className={`border p-4 ${
                    stmt.effect === "allow"
                      ? "border-emerald-500/20 bg-emerald-500/5"
                      : "border-red-500/20 bg-red-500/5"
                  }`}
                >
                  <div className="mb-2">
                    <Badge
                      variant="outline"
                      className={
                        stmt.effect === "allow"
                          ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600"
                          : "border-red-600/30 bg-red-500/10 text-red-600"
                      }
                    >
                      {stmt.effect.toUpperCase()}
                    </Badge>
                  </div>
                  <div className="flex flex-col items-start gap-1">
                    <span className="text-sm font-medium">
                      {t("policies.actionsLabel")}:
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {stmt.actions.map((action) => (
                        <Badge key={action} variant="secondary" className="text-xs">
                          {action}
                        </Badge>
                      ))}
                    </div>
                    <span className="mt-1 text-sm font-medium">
                      {t("policies.resources")}:
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {stmt.resources.map((resource) => (
                        <code
                          key={resource}
                          className="rounded bg-muted px-1 py-0.5 text-xs font-mono"
                        >
                          {resource}
                        </code>
                      ))}
                    </div>
                  </div>
                </div>
              ))}
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => setIsDetailOpen(false)}>{t("common.close")}</Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}
