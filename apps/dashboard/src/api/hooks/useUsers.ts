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

// --- Hooks ---

export function useUsers(params: UsersParams = {}) {
  return useQuery<PaginatedUsers>({
    queryKey: ["users", params],
    queryFn: async () => {
      const { data } = await client.get<PaginatedUsers>("/api/users", {
        params,
      });
      return data;
    },
  });
}

export function useUser(id: string | undefined) {
  return useQuery<User>({
    queryKey: ["users", id],
    queryFn: async () => {
      const { data } = await client.get<User>(`/api/users/${id}`);
      return data;
    },
    enabled: !!id,
  });
}

export function useCreateUser() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: CreateUserPayload): Promise<User> => {
      const { data } = await client.post<User>("/api/users", payload);
      return data;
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
      const { data } = await client.patch<User>(`/api/users/${id}`, payload);
      return data;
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
