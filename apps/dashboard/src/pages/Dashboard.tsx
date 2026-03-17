import { AlertCircle, Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useHealthDetail } from "@/api/hooks/useHealth";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";

export default function Dashboard() {
  const { t } = useTranslation();
  const { data, isLoading, isError } = useHealthDetail();

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-8 w-8 animate-spin" />
      </div>
    );
  }

  if (isError || !data) {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertDescription>{t("common.error")}</AlertDescription>
      </Alert>
    );
  }

  const services = [
    { name: "PostgreSQL", ...data.postgres },
    { name: "Redis", ...data.redis },
    { name: "Kafka", ...data.kafka },
  ];

  return (
    <div>
      <h1 className="text-xl font-bold mb-6">{t("dashboard.title")}</h1>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {services.map((svc) => (
          <div
            key={svc.name}
            className="p-4 border border-border"
          >
            <div>
              <p className="text-sm font-semibold mb-2">{svc.name}</p>
              <div>
                <Badge
                  variant="outline"
                  className={
                    svc.status === "up"
                      ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600"
                      : "border-red-600/30 bg-red-500/10 text-red-600"
                  }
                >
                  {svc.status === "up"
                    ? t("dashboard.healthy")
                    : t("dashboard.unhealthy")}
                </Badge>
              </div>
              {svc.latency_ms !== undefined && (
                <p className="text-xs text-muted-foreground mt-1">
                  {t("dashboard.latency")}: {svc.latency_ms}ms
                </p>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
