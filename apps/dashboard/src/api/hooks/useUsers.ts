import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import client from "../client";

// --- Types ---

export interface User {
  id: string;
  username: string;
  email: string;
  primary_email: string;
  is_active: boolean;
  preferred_language: "ko" | "en";
  roles: string[];
  auth_providers: AuthProviderLink[];
  created_at: string;
  updated_at: string;
}

export interface AuthProviderLink {
  provider_type: string;
  provider_name: string;
  linked_at: string;
}

export interface UsersParams {
  page?: number;
  page_size?: number;
  search?: string;
  is_active?: boolean;
  domain?: string;
}

export interface PaginatedUsers {
  items: User[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface CreateUserPayload {
  username: string;
  email: string;
  password: string;
  preferred_language?: "ko" | "en";
}

export interface UpdateUserPayload {
  id: string;
  username?: string;
  is_active?: boolean;
  preferred_language?: "ko" | "en";
}

/** Map frontend create payload to API field names. */
function toApiCreatePayload(p: CreateUserPayload) {
  return {
    username: p.username,
    primary_email: p.email,
    password: p.password,
    preferred_language: p.preferred_language,
  };
}

/** Map frontend update payload to API field names. */
function toApiUpdatePayload(p: Omit<UpdateUserPayload, "id">) {
  const body: Record<string, unknown> = {};
  if (p.username !== undefined) body.display_name = p.username;
  if (p.preferred_language !== undefined) body.preferred_language = p.preferred_language;
  if (p.is_active !== undefined) body.status = p.is_active ? "active" : "suspended";
  return body;
}

// --- Helpers ---

/** Map a raw API user object to the shape the frontend expects. */
function normalizeUser(u: Record<string, unknown>): User {
  return {
    id: u.id as string,
    username: u.username as string,
    email: (u.email ?? u.primary_email ?? "") as string,
    primary_email: (u.primary_email ?? u.email ?? "") as string,
    is_active: typeof u.is_active === "boolean" ? u.is_active : u.status === "active",
    preferred_language: (u.preferred_language ?? "en") as "ko" | "en",
    roles: (u.roles ?? []) as string[],
    auth_providers: (u.auth_providers ?? []) as AuthProviderLink[],
    created_at: (u.created_at ?? "") as string,
    updated_at: (u.updated_at ?? "") as string,
  };
}

// --- Hooks ---

export function useUsers(params: UsersParams = {}) {
  return useQuery<PaginatedUsers>({
    queryKey: ["users", params],
    queryFn: async () => {
      const { data } = await client.get("/api/users", {
        params: {
          page: params.page,
          per_page: params.page_size,
          status: params.is_active === false ? "suspended" : undefined,
        },
      });

      // API returns a flat array; wrap into paginated shape
      if (Array.isArray(data)) {
        const items = data.map((u: Record<string, unknown>) => normalizeUser(u));
        return {
          items,
          total: items.length,
          page: params.page ?? 1,
          page_size: params.page_size ?? 20,
          total_pages: 1,
        };
      }

      // Already paginated (future-proof)
      const raw = data as Record<string, unknown>;
      const rawItems = (raw.items ?? []) as Record<string, unknown>[];
      return {
        items: rawItems.map(normalizeUser),
        total: (raw.total ?? rawItems.length) as number,
        page: (raw.page ?? 1) as number,
        page_size: (raw.page_size ?? 20) as number,
        total_pages: (raw.total_pages ?? 1) as number,
      };
    },
  });
}

export function useUser(id: string | undefined) {
  return useQuery<User>({
    queryKey: ["users", id],
    queryFn: async () => {
      const { data } = await client.get(`/api/users/${id}`);
      return normalizeUser(data as Record<string, unknown>);
    },
    enabled: !!id,
  });
}

export function useCreateUser() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: CreateUserPayload): Promise<User> => {
      const { data } = await client.post("/api/users", toApiCreatePayload(payload));
      return normalizeUser(data as Record<string, unknown>);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
    },
  });
}

export function useUpdateUser() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ id, ...payload }: UpdateUserPayload): Promise<User> => {
      const { data } = await client.patch(`/api/users/${id}`, toApiUpdatePayload(payload));
      return normalizeUser(data as Record<string, unknown>);
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
      queryClient.invalidateQueries({ queryKey: ["users", variables.id] });
    },
  });
}

export function useResetPassword() {
  return useMutation({
    mutationFn: async (id: string) => {
      const { data } = await client.post(`/api/users/${id}/reset-password`);
      return data;
    },
  });
}

export function useUnlinkAuthProvider() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ userId, providerName }: { userId: string; providerName: string }) => {
      await client.delete(`/api/users/${userId}/auth-providers/${providerName}`);
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ["users"] });
      queryClient.invalidateQueries({
        queryKey: ["users", variables.userId],
      });
    },
  });
}
