import { useQuery } from "@tanstack/react-query";
import client from "../client";

interface ServiceStatus {
  status: "up" | "down";
  latency_ms?: number;
}

interface HealthDetail {
  status: "healthy" | "unhealthy";
  postgres: ServiceStatus;
  redis: ServiceStatus;
  kafka: ServiceStatus;
}

export function useHealthDetail() {
  return useQuery<HealthDetail>({
    queryKey: ["health"],
    queryFn: async () => {
      const { data } = await client.get<HealthDetail>(
        "/api/health/detail",
      );
      return data;
    },
    refetchInterval: 30_000,
  });
}
