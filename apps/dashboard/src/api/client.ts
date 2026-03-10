import axios, { type AxiosError, type InternalAxiosRequestConfig } from "axios";
import toast from "react-hot-toast";

// Extend Axios config to support the _retry flag used by token refresh logic
declare module "axios" {
  interface InternalAxiosRequestConfig {
    _retry?: boolean;
  }
}

let accessToken: string | null = null;
let isRefreshing = false;

interface RefreshSubscriber {
  resolve: (token: string) => void;
  reject: (error: unknown) => void;
}

/**
 * Extract a human-readable error message from an Axios error.
 *
 * Tries the structured `{ error: { message } }` shape first (from our
 * global exception handlers), then falls back to `{ detail }` (legacy
 * FastAPI), and finally the raw status text.
 */
function extractErrorMessage(error: AxiosError): string | null {
  const data = error.response?.data as Record<string, unknown> | undefined;
  if (!data) {
    // Network error / no response
    return error.message || "Network error";
  }

  // Structured format: { error: { message, code, detail? } }
  if (data.error && typeof data.error === "object") {
    const errObj = data.error as Record<string, unknown>;
    if (typeof errObj.message === "string") {
      return errObj.message;
    }
  }

  // Legacy FastAPI format: { detail: "..." }
  if (typeof data.detail === "string") {
    return data.detail;
  }
  if (data.detail && typeof data.detail === "object") {
    const det = data.detail as Record<string, unknown>;
    if (typeof det.message === "string") return det.message;
  }

  return `Error ${error.response?.status ?? "unknown"}`;
}

let refreshSubscribers: Array<RefreshSubscriber> = [];

export function setAccessToken(token: string | null) {
  accessToken = token;
}

export function getAccessToken(): string | null {
  return accessToken;
}

function getCookie(name: string): string | null {
  const match = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return match ? decodeURIComponent(match[1]) : null;
}

function onRefreshed(token: string): void {
  for (const subscriber of refreshSubscribers) subscriber.resolve(token);
  refreshSubscribers = [];
}

function onRefreshFailed(error: unknown): void {
  for (const subscriber of refreshSubscribers) subscriber.reject(error);
  refreshSubscribers = [];
}

function addRefreshSubscriber(subscriber: RefreshSubscriber): void {
  refreshSubscribers.push(subscriber);
}

// Dashboard requests always go through same-origin /api and /auth proxies.
const client = axios.create();

client.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  if (accessToken) {
    config.headers.Authorization = `Bearer ${accessToken}`;
  }

  const method = config.method;
  if (method !== undefined) {
    const upperMethod = method.toUpperCase();
    if (["POST", "PUT", "PATCH", "DELETE"].includes(upperMethod)) {
      const csrfToken = getCookie("CSRF-Token");
      if (csrfToken) {
        config.headers["X-CSRF-Token"] = csrfToken;
      }
    }
  }

  return config;
});

client.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config;
    if (originalRequest === undefined) {
      toast.error(extractErrorMessage(error) ?? "Network error");
      return Promise.reject(error);
    }

    const response = error.response;
    const status = response === undefined ? undefined : response.status;
    const url = typeof originalRequest.url === "string" ? originalRequest.url : "";

    // 401 → attempt token refresh (don't toast yet)
    if (status === 401 && !originalRequest._retry && !url.startsWith("/auth/")) {
      if (isRefreshing) {
        return new Promise((resolve, reject) => {
          addRefreshSubscriber({
            resolve: (token: string) => {
              originalRequest.headers.Authorization = `Bearer ${token}`;
              resolve(client(originalRequest));
            },
            reject: (refreshError: unknown) => {
              reject(refreshError);
            },
          });
        });
      }

      originalRequest._retry = true;
      isRefreshing = true;

      try {
        const { data } = await axios.post("/auth/refresh", null, {
          withCredentials: true,
        });
        const newToken: string = data.access_token;
        setAccessToken(newToken);
        onRefreshed(newToken);
        originalRequest.headers.Authorization = `Bearer ${newToken}`;
        return client(originalRequest);
      } catch (refreshError) {
        setAccessToken(null);
        onRefreshFailed(refreshError);
        return Promise.reject(refreshError);
      } finally {
        isRefreshing = false;
      }
    }

    // For all other errors → show toast with the backend error message
    // Skip toasting for 401 on /auth/ paths (login failures handled by Login page)
    const skipToast = status === 401 && url.startsWith("/auth/");
    if (!skipToast) {
      const msg = extractErrorMessage(error);
      if (msg) {
        toast.error(msg);
      }
    }

    return Promise.reject(error);
  },
);

export default client;
