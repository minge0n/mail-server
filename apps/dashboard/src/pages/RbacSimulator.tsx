import { useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertCircle } from "lucide-react";
import { Loader2 } from "lucide-react";
import { type SimulateRbacResult, useSimulateRbac } from "@/api/hooks/useRbac";
import { useUsers } from "@/api/hooks/useUsers";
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
import { Alert, AlertDescription } from "@/components/ui/alert";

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

export default function RbacSimulator() {
  const { t } = useTranslation();
  const simulate = useSimulateRbac();
  const { data: usersData } = useUsers({ page_size: 100 });

  const [userId, setUserId] = useState("");
  const [action, setAction] = useState("");
  const [resource, setResource] = useState("*");
  const [result, setResult] = useState<SimulateRbacResult | null>(null);

  const handleSimulate = () => {
    if (!userId || !action) return;
    simulate.mutate(
      { user_id: userId, action, resource },
      {
        onSuccess: (data) => {
          setResult(data);
        },
      },
    );
  };

  return (
    <div>
      <h1 className="mb-6 text-2xl font-semibold">{t("rbacSimulator.title")}</h1>

      <div className="mb-6 border border-border p-6">
        <div className="flex max-w-[500px] flex-col gap-4">
          <div className="space-y-1.5">
            <Label>{t("rbacSimulator.user")}</Label>
            <Select value={userId || "__none__"} onValueChange={(val) => setUserId(val === "__none__" || val === null ? "" : val)} items={{ __none__: t("rbacSimulator.selectUser"), ...Object.fromEntries(usersData?.items.map((user) => [user.id, `${user.username} (${user.email})`]) ?? []) }}>
              <SelectTrigger className="w-full">
                <SelectValue placeholder={t("rbacSimulator.selectUser")} />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__none__">{t("rbacSimulator.selectUser")}</SelectItem>
                {usersData?.items.map((user) => (
                  <SelectItem key={user.id} value={user.id}>
                    {user.username} ({user.email})
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-1.5">
            <Label>{t("rbacSimulator.action")}</Label>
            <Select value={action || "__none__"} onValueChange={(val) => setAction(val === "__none__" || val === null ? "" : val)} items={{ __none__: t("rbacSimulator.selectAction"), ...Object.fromEntries(ALL_ACTIONS.map((a) => [a, a])) }}>
              <SelectTrigger className="w-full">
                <SelectValue placeholder={t("rbacSimulator.selectAction")} />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="__none__">{t("rbacSimulator.selectAction")}</SelectItem>
                {ALL_ACTIONS.map((a) => (
                  <SelectItem key={a} value={a}>
                    {a}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-1.5">
            <Label>{t("rbacSimulator.resource")}</Label>
            <Input
              value={resource}
              onChange={(e) => setResource(e.target.value)}
              placeholder={t("common.resourceExample")}
            />
          </div>

          <Button
            onClick={handleSimulate}
            disabled={!userId || !action || simulate.isPending}
            className="self-start"
          >
            {simulate.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {t("rbacSimulator.simulate")}
          </Button>
        </div>
      </div>

      {/* Result Display */}
      {result && (
        <div
          className={`border p-6 ${
            result.allowed
              ? "border-emerald-500/20 bg-emerald-500/5"
              : "border-red-500/20 bg-red-500/5"
          }`}
        >
          <div className="mb-4">
            <Badge
              variant="outline"
              className={`px-3 py-1 text-base ${
                result.allowed ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "border-red-600/30 bg-red-500/10 text-red-600"
              }`}
            >
              {result.allowed ? t("rbacSimulator.allowed") : t("rbacSimulator.denied")}
            </Badge>
          </div>

          <div className="flex flex-col gap-3">
            <div className="flex items-center gap-2">
              <span className="min-w-[120px] font-semibold">
                {t("rbacSimulator.reason")}:
              </span>
              <span>{result.reason}</span>
            </div>

            {result.matched_role && (
              <div className="flex items-center gap-2">
                <span className="min-w-[120px] font-semibold">
                  {t("rbacSimulator.matchedRole")}:
                </span>
                <Badge variant="secondary">{result.matched_role}</Badge>
              </div>
            )}

            {result.matched_policy && (
              <div className="flex items-center gap-2">
                <span className="min-w-[120px] font-semibold">
                  {t("rbacSimulator.matchedPolicy")}:
                </span>
                <Badge variant="secondary">{result.matched_policy}</Badge>
              </div>
            )}

            {result.matched_statement && (
              <div>
                <span className="mb-2 block font-semibold">
                  {t("rbacSimulator.matchedStatement")}:
                </span>
                <div className="border border-border p-3">
                  <code className="block whitespace-pre p-2 text-sm font-mono">
                    {JSON.stringify(result.matched_statement, null, 2)}
                  </code>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {simulate.isError && (
        <Alert variant="destructive" className="mt-4">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>{t("common.error")}</AlertDescription>
        </Alert>
      )}
    </div>
  );
}
