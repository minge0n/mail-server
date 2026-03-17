import { Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useHealthDetail } from "@/api/hooks/useHealth";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

export default function Health(): JSX.Element {
  const { t } = useTranslation();
  const { data, isLoading } = useHealthDetail();

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-8 w-8 animate-spin" />
      </div>
    );
  }

  const services =
    data !== undefined
      ? [
          { name: "PostgreSQL", ...data.postgres },
          { name: "Redis", ...data.redis },
          { name: "Kafka", ...data.kafka },
        ]
      : [];

  return (
    <div>
      <h2 className="text-lg font-semibold mb-4">
        {t("admin.overview.health")}
      </h2>
      <div className="border border-border overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("common.service")}</TableHead>
              <TableHead>{t("dashboard.status")}</TableHead>
              <TableHead>{t("dashboard.latency")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {services.map((svc) => (
              <TableRow key={svc.name}>
                <TableCell className="text-sm font-medium">
                  {svc.name}
                </TableCell>
                <TableCell>
                  <Badge variant="outline" className={`${svc.status === "up" ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "border-red-600/30 bg-red-500/10 text-red-600"} text-xs`}>
                    {svc.status === "up" ? t("dashboard.healthy") : t("dashboard.unhealthy")}
                  </Badge>
                </TableCell>
                <TableCell className="text-sm">{svc.latency_ms !== undefined ? `${svc.latency_ms}ms` : "—"}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
