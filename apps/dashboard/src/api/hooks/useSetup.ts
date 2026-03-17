import { useMutation, useQuery } from "@tanstack/react-query";
import client from "../client";

export interface SetupStatus {
  setup_completed: boolean;
  current_step: number | null;
}

export interface SetupCompletePayload {
  language: string;
  admin_username: string;
  admin_email: string;
  admin_password: string;
  hostname: string;
  server_mode: "inbound" | "outbound" | "both";
  domain: string;
}

export function useSetupStatus() {
  return useQuery<SetupStatus>({
    queryKey: ["setup", "status"],
    queryFn: async () => {
      const { data } = await client.get("/api/setup/status");
      return data;
    },
    retry: false,
  });
}

export function useSetupComplete() {
  return useMutation<void, Error, SetupCompletePayload>({
    mutationFn: async (payload) => {
      await client.post("/api/setup/complete", payload);
    },
  });
}
