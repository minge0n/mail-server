import { Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useDomains } from "@/api/hooks/useDomains";
import { useHealthDetail } from "@/api/hooks/useHealth";
import { useQueueStats } from "@/api/hooks/useQueue";
import { useStatsSummary } from "@/api/hooks/useSending";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

function StatCard({ label, value, sub, color }: { label: string; value: string | number; sub?: string; color?: string }) {
  const cls = color === "green" ? "text-emerald-600" : color === "red" ? "text-red-600" : color === "orange" ? "text-amber-600" : color === "blue" ? "text-blue-600" : "";
  return (
    <div className="border border-border rounded-lg p-4">
      <p className="text-xs text-muted-foreground mb-1">{label}</p>
      <p className={`text-2xl font-bold ${cls}`}>{value}</p>
      {sub && <p className="text-xs text-muted-foreground mt-0.5">{sub}</p>}
    </div>
  );
}

function MiniBar({ data, maxVal }: { data: { date: string; value: number }[]; maxVal: number }) {
  return (
    <div className="flex items-end gap-px h-16">
      {data.map((d) => (
        <div
          key={d.date}
          className="flex-1 bg-blue-500/80 rounded-t-sm min-h-[2px]"
          style={{ height: `${maxVal > 0 ? (d.value / maxVal) * 100 : 0}%` }}
          title={`${d.date}: ${d.value}`}
        />
      ))}
    </div>
  );
}

export default function Overview() {
  const { t } = useTranslation();
  const [days, setDays] = useState(30);
  const { data: stats, isLoading } = useStatsSummary({ days });
  const { data: health } = useHealthDetail();
  const { data: queueStats } = useQueueStats();
  const { data: domains } = useDomains();

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-8 w-8 animate-spin" />
      </div>
    );
  }

  const o = stats?.overview;
  const daily = stats?.daily ?? [];
  const maxDelivered = Math.max(...daily.map((d) => d.delivered), 1);

  const allUp = health && health.postgres.status === "up" && health.redis.status === "up" && health.kafka.status === "up";
  const verifiedDomains = domains?.filter((d) => d.mx_verified).length ?? 0;

  return (
    <div>
      <div className="flex items-center justify-between mb-4">
        <h1 className="text-xl font-bold">{t("admin.overview.title")}</h1>
        <Select value={String(days)} onValueChange={(v) => setDays(Number(v))}>
          <SelectTrigger className="w-[140px]">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="7">{t("admin.overview.last7")}</SelectItem>
            <SelectItem value="30">{t("admin.overview.last30")}</SelectItem>
            <SelectItem value="90">{t("admin.overview.last90")}</SelectItem>
          </SelectContent>
        </Select>
      </div>

      {/* Key metrics */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3 mb-6">
        <StatCard label={t("admin.overview.sent")} value={o?.total_sent ?? 0} color="blue" />
        <StatCard label={t("admin.overview.delivered")} value={o?.total_delivered ?? 0} sub={`${o?.delivery_rate ?? 0}%`} color="green" />
        <StatCard label={t("admin.overview.bounced")} value={o?.total_bounced ?? 0} color="orange" />
        <StatCard label={t("admin.overview.failed")} value={o?.total_failed ?? 0} color="red" />
        <StatCard label={t("admin.overview.opened")} value={o?.total_opened ?? 0} sub={`${o?.open_rate ?? 0}%`} />
        <StatCard label={t("admin.overview.clicked")} value={o?.total_clicked ?? 0} sub={`${o?.click_rate ?? 0}%`} />
      </div>

      {/* Daily chart */}
      {daily.length > 0 && (
        <div className="border border-border rounded-lg p-4 mb-6">
          <p className="text-sm font-semibold mb-3">{t("admin.overview.dailyVolume")}</p>
          <MiniBar data={daily.map((d) => ({ date: d.date, value: d.delivered }))} maxVal={maxDelivered} />
          <div className="flex justify-between mt-1">
            <span className="text-[10px] text-muted-foreground">{daily[0]?.date}</span>
            <span className="text-[10px] text-muted-foreground">{daily[daily.length - 1]?.date}</span>
          </div>
        </div>
      )}

      {/* Quick status */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <div className="border border-border rounded-lg p-4">
          <p className="text-sm font-semibold mb-2">{t("admin.overview.queueStatus")}</p>
          <div className="flex flex-col gap-1 text-sm">
            <div className="flex justify-between"><span className="text-muted-foreground">{t("queue.pending")}</span><span className="font-medium">{queueStats?.pending ?? 0}</span></div>
            <div className="flex justify-between"><span className="text-muted-foreground">{t("queue.sending")}</span><span className="font-medium">{queueStats?.sending ?? 0}</span></div>
            <div className="flex justify-between"><span className="text-muted-foreground">{t("queue.deferred")}</span><span className="font-medium text-amber-600">{queueStats?.deferred ?? 0}</span></div>
            <div className="flex justify-between"><span className="text-muted-foreground">{t("queue.failed")}</span><span className="font-medium text-red-600">{queueStats?.failed ?? 0}</span></div>
          </div>
        </div>

        <div className="border border-border rounded-lg p-4">
          <p className="text-sm font-semibold mb-2">{t("admin.overview.domains")}</p>
          <p className="text-2xl font-bold">{verifiedDomains}<span className="text-sm text-muted-foreground font-normal"> / {domains?.length ?? 0}</span></p>
          <p className="text-xs text-muted-foreground mt-1">{t("admin.overview.domainsVerified")}</p>
        </div>

        <div className="border border-border rounded-lg p-4">
          <p className="text-sm font-semibold mb-2">{t("admin.overview.systemHealth")}</p>
          <div className="flex items-center gap-2">
            <div className={`h-3 w-3 rounded-full ${allUp ? "bg-emerald-500" : "bg-red-500"}`} />
            <span className="text-sm font-medium">{allUp ? t("dashboard.healthy") : t("dashboard.unhealthy")}</span>
          </div>
          {health && (
            <div className="flex flex-col gap-0.5 mt-2 text-xs text-muted-foreground">
              {["postgres", "redis", "kafka"].map((svc) => {
                const info = health[svc as keyof typeof health] as { status: string; latency_ms?: number };
                return (
                  <div key={svc} className="flex justify-between">
                    <span>{svc}</span>
                    <Badge variant="outline" className={`text-[10px] ${info.status === "up" ? "text-emerald-600" : "text-red-600"}`}>
                      {info.status} {info.latency_ms !== undefined ? `${info.latency_ms}ms` : ""}
                    </Badge>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
