import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import client, { setAccessToken } from "../client";

interface LoginPayload {
  username: string;
  password: string;
}

interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
}

interface CurrentUser {
  id: string;
  username: string;
  email: string;
  roles: string[];
  mailboxes: string[];
}

export function useLogin() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: LoginPayload): Promise<LoginResponse> => {
      const { data } = await client.post<LoginResponse>(
        "/auth/login",
        payload,
        { withCredentials: true },
      );
      return data;
    },
    onSuccess: (data) => {
      setAccessToken(data.access_token);
      queryClient.invalidateQueries({ queryKey: ["currentUser"] });
    },
  });
}

export function useCurrentUser() {
  return useQuery<CurrentUser>({
    queryKey: ["currentUser"],
    queryFn: async () => {
      const { data } = await client.get<CurrentUser>("/auth/me");
      return data;
    },
    retry: false,
    staleTime: 5 * 60 * 1000,
  });
}

export function useLogout() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  return useMutation({
    mutationFn: async () => {
      await client.post("/auth/logout", null, { withCredentials: true });
    },
    onSettled: () => {
      setAccessToken(null);
      queryClient.clear();
      navigate("/login");
    },
  });
}

export async function silentRefresh(): Promise<boolean> {
  try {
    const { data } = await client.post<LoginResponse>("/auth/refresh", null, {
      withCredentials: true,
    });
    setAccessToken(data.access_token);
    return true;
  } catch {
    return false;
  }
}
