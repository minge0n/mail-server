import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import { useNavigate } from "react-router";
import client, { setAccessToken } from "../client";

export interface LoginPayload {
  username: string;
  password: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface CurrentUser {
  id: string;
  username: string;
  email: string;
  roles: string[];
  mailboxes: string[];
}

export interface OIDCProviderInfo {
  name: string;
  display_name: string;
  icon: string | null;
}

let pendingSilentRefresh: Promise<boolean> | null = null;

export function extractAuthErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data;
    if (typeof data === "object" && data !== null) {
      const record = data as Record<string, unknown>;
      if (typeof record.detail === "string") {
        return record.detail;
      }
      if (typeof record.error === "object" && record.error !== null) {
        const nested = record.error as Record<string, unknown>;
        if (typeof nested.message === "string") {
          return nested.message;
        }
      }
    }
    if (typeof error.message === "string" && error.message.length > 0) {
      return error.message;
    }
  }

  return "Authentication failed";
}

export async function loginWithPassword(payload: LoginPayload): Promise<LoginResponse> {
  const { data } = await client.post<LoginResponse>("/auth/login", payload, {
    withCredentials: true,
  });

  setAccessToken(data.access_token);

  return data;
}

export async function fetchCurrentUser(): Promise<CurrentUser> {
  const { data } = await client.get<CurrentUser>("/auth/me");

  return data;
}

export async function logoutRequest(): Promise<void> {
  await client.post("/auth/logout", null, { withCredentials: true });
  setAccessToken(null);
}

export async function restoreSessionUser(): Promise<CurrentUser | null> {
  const refreshed = await silentRefresh();
  if (!refreshed) {
    setAccessToken(null);

    return null;
  }

  try {
    const user = await fetchCurrentUser();

    return user;
  } catch {
    setAccessToken(null);

    return null;
  }
}

export function useLogin() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: loginWithPassword,
    onSuccess: (_data) => {
      queryClient.invalidateQueries({ queryKey: ["currentUser"] });
    },
  });
}

export function useCurrentUser() {
  return useQuery<CurrentUser>({
    queryKey: ["currentUser"],
    queryFn: fetchCurrentUser,
    retry: false,
    staleTime: 5 * 60 * 1000,
  });
}

export function useLogout() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  return useMutation({
    mutationFn: logoutRequest,
    onSettled: () => {
      queryClient.clear();
      navigate("/login");
    },
  });
}

/**
 * Fetch configured OIDC providers (public endpoint, no auth required).
 * Used by the Login page to render SSO buttons.
 */
export function useOidcProviders() {
  return useQuery<OIDCProviderInfo[]>({
    queryKey: ["oidcProviders"],
    queryFn: async () => {
      const { data } = await axios.get<OIDCProviderInfo[]>("/auth/oauth/providers");
      return data;
    },
    staleTime: 5 * 60 * 1000,
    retry: false,
  });
}

/**
 * Start OIDC login flow by redirecting to the provider's authorization URL.
 */
export function useOidcLogin() {
  return useMutation({
    mutationFn: async (providerName: string) => {
      const { data } = await axios.get<{ authorization_url: string }>(
        `/auth/oauth/${providerName}/authorize`,
      );
      window.location.href = data.authorization_url;
    },
  });
}

/**
 * Extract access token from URL hash fragment after OIDC callback redirect.
 * Returns the token if found, null otherwise. Cleans up the hash.
 */
export function extractOidcToken(): string | null {
  const hash = window.location.hash;
  if (!hash) return null;

  const params = new URLSearchParams(hash.substring(1));
  const token = params.get("access_token");

  if (token) {
    // Clean up the URL hash
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
  }

  return token;
}

/**
 * Extract OIDC error from URL search params after callback failure.
 * Returns error info if found, null otherwise. Cleans up the params.
 */
export function extractOidcError(): { provider: string; message: string } | null {
  const params = new URLSearchParams(window.location.search);
  const error = params.get("error");

  if (error !== "oidc_error" && error !== "oidc_failed") return null;

  const provider = params.get("provider") ?? "unknown";
  const message = params.get("message") ?? "Authentication failed";

  // Clean up the URL params
  window.history.replaceState(null, "", window.location.pathname);

  return { provider, message };
}

export async function silentRefresh(): Promise<boolean> {
  if (pendingSilentRefresh !== null) {
    return pendingSilentRefresh;
  }

  pendingSilentRefresh = (async (): Promise<boolean> => {
    try {
      const { data } = await axios.post<LoginResponse>("/auth/refresh", null, {
        withCredentials: true,
      });
      setAccessToken(data.access_token);

      return true;
    } catch {
      return false;
    } finally {
      pendingSilentRefresh = null;
    }
  })();

  return pendingSilentRefresh;
}
