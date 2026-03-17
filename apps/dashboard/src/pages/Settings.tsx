import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Loader2, AlertCircle } from "lucide-react";
import { toast } from "sonner";
import { useConfigNamespace, useUpdateConfig } from "@/api/hooks/useConfig";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";

function getConfigValue(
  entries: Array<{ key: string; value: unknown }> | undefined,
  key: string,
  fallback: unknown = "",
): unknown {
  const entry = entries?.find((e) => e.key === key);
  return entry?.value ?? fallback;
}

export default function Settings() {
  const { t } = useTranslation();
  const updateConfig = useUpdateConfig();

  const {
    data: serverConfig,
    isLoading: serverLoading,
    isError: serverError,
  } = useConfigNamespace("server");
  const {
    data: filterConfig,
    isLoading: filterLoading,
    isError: filterError,
  } = useConfigNamespace("filter");

  const [serverMode, setServerMode] = useState("both");
  const [maxMessageSize, setMaxMessageSize] = useState("26214400");
  const [maxRecipients, setMaxRecipients] = useState("100");
  const [spamThreshold, setSpamThreshold] = useState("5.0");
  const [quarantineThreshold, setQuarantineThreshold] = useState("3.0");

  useEffect(() => {
    if (serverConfig) {
      setServerMode(String(getConfigValue(serverConfig, "mode", "both")));
      setMaxMessageSize(String(getConfigValue(serverConfig, "max_message_size", "26214400")));
      setMaxRecipients(String(getConfigValue(serverConfig, "max_recipients", "100")));
    }
  }, [serverConfig]);

  useEffect(() => {
    if (filterConfig) {
      setSpamThreshold(String(getConfigValue(filterConfig, "spam_threshold", "5.0")));
      setQuarantineThreshold(String(getConfigValue(filterConfig, "quarantine_threshold", "3.0")));
    }
  }, [filterConfig]);

  const showSuccess = useCallback(() => {
    toast.success(t("settings.saved"));
  }, [t]);

  const saveServerMode = () => {
    updateConfig.mutate(
      { namespace: "server", key: "mode", value: serverMode },
      { onSuccess: showSuccess },
    );
  };

  const saveMailSettings = () => {
    Promise.all([
      updateConfig.mutateAsync({
        namespace: "server",
        key: "max_message_size",
        value: Number(maxMessageSize),
      }),
      updateConfig.mutateAsync({
        namespace: "server",
        key: "max_recipients",
        value: Number(maxRecipients),
      }),
    ]).then(showSuccess);
  };

  const saveFilterSettings = () => {
    Promise.all([
      updateConfig.mutateAsync({
        namespace: "filter",
        key: "spam_threshold",
        value: Number(spamThreshold),
      }),
      updateConfig.mutateAsync({
        namespace: "filter",
        key: "quarantine_threshold",
        value: Number(quarantineThreshold),
      }),
    ]).then(showSuccess);
  };

  if (serverLoading || filterLoading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-8 w-8 animate-spin" />
      </div>
    );
  }

  if (serverError || filterError) {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertDescription>{t("common.error")}</AlertDescription>
      </Alert>
    );
  }

  return (
    <div>
      <h1 className="mb-6 text-2xl font-semibold">{t("settings.title")}</h1>

      <div className="flex flex-col gap-8">
        {/* Server Mode */}
        <div className="border border-border p-6">
          <h2 className="mb-4 text-lg font-semibold">{t("settings.serverSettings")}</h2>
          <div className="mb-4 space-y-1.5">
            <Label>{t("settings.serverMode")}</Label>
            <RadioGroup value={serverMode} onValueChange={setServerMode} className="flex flex-row gap-6">
              <div className="flex items-center gap-2">
                <RadioGroupItem value="inbound-only" id="mode-inbound" />
                <Label htmlFor="mode-inbound">{t("settings.inboundOnly")}</Label>
              </div>
              <div className="flex items-center gap-2">
                <RadioGroupItem value="outbound-only" id="mode-outbound" />
                <Label htmlFor="mode-outbound">{t("settings.outboundOnly")}</Label>
              </div>
              <div className="flex items-center gap-2">
                <RadioGroupItem value="both" id="mode-both" />
                <Label htmlFor="mode-both">{t("settings.both")}</Label>
              </div>
            </RadioGroup>
          </div>
          <Button onClick={saveServerMode} disabled={updateConfig.isPending}>
            {updateConfig.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {t("settings.save")}
          </Button>
        </div>

        <Separator />

        {/* Mail Settings */}
        <div className="border border-border p-6">
          <h2 className="mb-4 text-lg font-semibold">{t("settings.mailSettings")}</h2>
          <div className="flex flex-col gap-4">
            <div className="space-y-1.5">
              <Label>{t("settings.maxMessageSize")}</Label>
              <Input
                type="number"
                value={maxMessageSize}
                onChange={(e) => setMaxMessageSize(e.target.value)}
                min={0}
              />
            </div>
            <div className="space-y-1.5">
              <Label>{t("settings.maxRecipients")}</Label>
              <Input
                type="number"
                value={maxRecipients}
                onChange={(e) => setMaxRecipients(e.target.value)}
                min={1}
              />
            </div>
            <Button
              onClick={saveMailSettings}
              disabled={updateConfig.isPending}
              className="self-start"
            >
              {updateConfig.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("settings.save")}
            </Button>
          </div>
        </div>

        <Separator />

        {/* Filter Settings */}
        <div className="border border-border p-6">
          <h2 className="mb-4 text-lg font-semibold">{t("settings.filterSettings")}</h2>
          <div className="flex flex-col gap-4">
            <div className="space-y-1.5">
              <Label>{t("settings.spamThreshold")}</Label>
              <Input
                type="number"
                value={spamThreshold}
                onChange={(e) => setSpamThreshold(e.target.value)}
                min={0}
                step={0.1}
              />
            </div>
            <div className="space-y-1.5">
              <Label>{t("settings.quarantineThreshold")}</Label>
              <Input
                type="number"
                value={quarantineThreshold}
                onChange={(e) => setQuarantineThreshold(e.target.value)}
                min={0}
                step={0.1}
              />
            </div>
            <Button
              onClick={saveFilterSettings}
              disabled={updateConfig.isPending}
              className="self-start"
            >
              {updateConfig.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("settings.save")}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
