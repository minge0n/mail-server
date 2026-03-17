import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Loader2, AlertCircle } from "lucide-react";
import { toast } from "sonner";
import { useConfigNamespace, useUpdateConfig } from "@/api/hooks/useConfig";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { Alert, AlertDescription } from "@/components/ui/alert";

interface FilterConfig {
  name: string;
  enabled: boolean;
  weight: number;
}

function getConfigValue(
  entries: Array<{ key: string; value: unknown }> | undefined,
  key: string,
  fallback: unknown = "",
): unknown {
  const entry = entries?.find((e) => e.key === key);
  return entry?.value ?? fallback;
}

export default function Filters() {
  const { t } = useTranslation();
  const updateConfig = useUpdateConfig();

  const { data: filterConfig, isLoading, isError } = useConfigNamespace("filter");

  const [filters, setFilters] = useState<FilterConfig[]>([]);
  const [spamThreshold, setSpamThreshold] = useState("5.0");
  const [quarantineThreshold, setQuarantineThreshold] = useState("3.0");

  useEffect(() => {
    if (filterConfig) {
      const rawFilters = getConfigValue(filterConfig, "filters", []);
      if (Array.isArray(rawFilters)) {
        setFilters(
          rawFilters.map((f: Record<string, unknown>) => ({
            name: String(f.name ?? ""),
            enabled: Boolean(f.enabled ?? true),
            weight: Number(f.weight ?? 1.0),
          })),
        );
      }
      setSpamThreshold(String(getConfigValue(filterConfig, "spam_threshold", "5.0")));
      setQuarantineThreshold(String(getConfigValue(filterConfig, "quarantine_threshold", "3.0")));
    }
  }, [filterConfig]);

  const showSuccess = useCallback(() => {
    toast.success(t("filters.saved"));
  }, [t]);

  const showError = useCallback(() => {
    toast.error(t("common.error"));
  }, [t]);

  const toggleFilter = (index: number) => {
    setFilters((prev) => prev.map((f, i) => (i === index ? { ...f, enabled: !f.enabled } : f)));
  };

  const setFilterWeight = (index: number, weight: number) => {
    setFilters((prev) => prev.map((f, i) => (i === index ? { ...f, weight } : f)));
  };

  const saveFilters = () => {
    updateConfig.mutate(
      { namespace: "filter", key: "filters", value: filters },
      { onSuccess: showSuccess, onError: showError },
    );
  };

  const saveThresholds = () => {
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
    ])
      .then(showSuccess)
      .catch(showError);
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
      <h1 className="text-xl font-bold mb-6">{t("filters.title")}</h1>

      <div className="flex flex-col gap-8">
        {/* Filter List */}
        <div className="border border-border p-5">
          <h2 className="text-lg font-semibold mb-4">{t("filters.filterList")}</h2>
          <div className="flex flex-col gap-4">
            {filters.length === 0 && (
              <p className="text-muted-foreground">{t("filters.noFilters")}</p>
            )}
            {filters.map((filter, index) => (
              <div key={filter.name} className="rounded-md border p-4">
                <div className="flex items-center justify-between mb-3">
                  <div className="flex items-center gap-3">
                    <span className="font-semibold">{filter.name}</span>
                    <Badge variant="outline" className={filter.enabled ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"}>
                      {filter.enabled ? t("filters.enabled") : t("filters.disabled")}
                    </Badge>
                  </div>
                  <Switch
                    checked={filter.enabled}
                    onCheckedChange={() => toggleFilter(index)}
                  />
                </div>
                <div className="flex items-center gap-4">
                  <span className="text-sm min-w-[60px]">
                    {t("filters.weight")}: {filter.weight.toFixed(1)}
                  </span>
                  <Slider
                    value={[filter.weight]}
                    onValueChange={(value) => setFilterWeight(index, Array.isArray(value) ? value[0] : value)}
                    min={0}
                    max={10}
                    step={0.1}
                    className="flex-1"
                  />
                </div>
              </div>
            ))}
          </div>
          {filters.length > 0 && (
            <Button
              size="sm"
              className="mt-4"
              onClick={saveFilters}
              disabled={updateConfig.isPending}
            >
              {updateConfig.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("filters.saveFilters")}
            </Button>
          )}
        </div>

        <Separator />

        {/* Threshold Settings */}
        <div className="border border-border p-5">
          <h2 className="text-lg font-semibold mb-4">{t("filters.thresholds")}</h2>
          <div className="flex flex-col gap-4">
            <div className="space-y-1.5">
              <Label>{t("filters.spamThreshold")}</Label>
              <Input
                type="number"
                value={spamThreshold}
                onChange={(e) => setSpamThreshold(e.target.value)}
                min={0}
                max={100}
                step={0.1}
                className="max-w-xs"
              />
            </div>
            <div className="space-y-1.5">
              <Label>{t("filters.quarantineThreshold")}</Label>
              <Input
                type="number"
                value={quarantineThreshold}
                onChange={(e) => setQuarantineThreshold(e.target.value)}
                min={0}
                max={100}
                step={0.1}
                className="max-w-xs"
              />
            </div>
            <Button
              size="sm"
              onClick={saveThresholds}
              disabled={updateConfig.isPending}
              className="self-start"
            >
              {updateConfig.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("filters.saveThresholds")}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
