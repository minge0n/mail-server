import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import client from "../client";

// --- Types ---

export interface PolicyStatement {
  effect: "allow" | "deny";
  actions: string[];
  resources: string[];
}

export interface Policy {
  id: string;
  name: string;
  description: string;
  is_system: boolean;
  statements: PolicyStatement[];
  role_count: number;
  created_at: string;
  updated_at: string;
}

export interface Role {
  id: string;
  name: string;
  description: string;
  is_system: boolean;
  policies: Policy[];
  user_count: number;
  created_at: string;
  updated_at: string;
}

export interface CreateRolePayload {
  name: string;
  description: string;
  policy_ids: string[];
}

export interface UpdateRolePayload {
  id: string;
  name?: string;
  description?: string;
  policy_ids?: string[];
}

export interface CreatePolicyPayload {
  name: string;
  description: string;
  statements: PolicyStatement[];
}

export interface UserRoleAssignment {
  role_id: string;
  role_name: string;
  scope: Record<string, string[]> | null;
  assigned_at: string;
}

export interface AssignRolePayload {
  userId: string;
  role_id: string;
  scope?: Record<string, string[]>;
}

export interface UnassignRolePayload {
  userId: string;
  roleId: string;
}

export interface SimulateRbacPayload {
  user_id: string;
  action: string;
  resource: string;
}

export interface SimulateRbacResult {
  allowed: boolean;
  matched_role: string | null;
  matched_policy: string | null;
  matched_statement: PolicyStatement | null;
  reason: string;
}

// --- Hooks ---

export function useRoles() {
  return useQuery<Role[]>({
    queryKey: ["roles"],
    queryFn: async () => {
      const { data } = await client.get<Role[]>("/api/roles");
      return data;
    },
  });
}

export function useRole(id: string | undefined) {
  return useQuery<Role>({
    queryKey: ["roles", id],
    queryFn: async () => {
      const { data } = await client.get<Role>(`/api/roles/${id}`);
      return data;
    },
    enabled: !!id,
  });
}

export function useCreateRole() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: CreateRolePayload): Promise<Role> => {
      const { data } = await client.post<Role>("/api/roles", payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["roles"] });
    },
  });
}

export function useUpdateRole() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ id, ...payload }: UpdateRolePayload): Promise<Role> => {
      const { data } = await client.patch<Role>(`/api/roles/${id}`, payload);
      return data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ["roles"] });
      queryClient.invalidateQueries({ queryKey: ["roles", variables.id] });
    },
  });
}

export function usePolicies() {
  return useQuery<Policy[]>({
    queryKey: ["policies"],
    queryFn: async () => {
      const { data } = await client.get<Policy[]>("/api/policies");
      return data;
    },
  });
}

export function usePolicy(id: string | undefined) {
  return useQuery<Policy>({
    queryKey: ["policies", id],
    queryFn: async () => {
      const { data } = await client.get<Policy>(`/api/policies/${id}`);
      return data;
    },
    enabled: !!id,
  });
}

export function useCreatePolicy() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (payload: CreatePolicyPayload): Promise<Policy> => {
      const { data } = await client.post<Policy>("/api/policies", payload);
      return data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["policies"] });
    },
  });
}

export function useUserRoles(userId: string | undefined) {
  return useQuery<UserRoleAssignment[]>({
    queryKey: ["users", userId, "roles"],
    queryFn: async () => {
      const { data } = await client.get<UserRoleAssignment[]>(
        `/api/users/${userId}/roles`,
      );
      return data;
    },
    enabled: !!userId,
  });
}

export function useAssignRole() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ userId, ...payload }: AssignRolePayload) => {
      const { data } = await client.post(
        `/api/users/${userId}/roles`,
        payload,
      );
      return data;
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: ["users", variables.userId, "roles"],
      });
      queryClient.invalidateQueries({ queryKey: ["users"] });
      queryClient.invalidateQueries({ queryKey: ["roles"] });
    },
  });
}

export function useUnassignRole() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ userId, roleId }: UnassignRolePayload) => {
      await client.delete(`/api/users/${userId}/roles/${roleId}`);
    },
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({
        queryKey: ["users", variables.userId, "roles"],
      });
      queryClient.invalidateQueries({ queryKey: ["users"] });
      queryClient.invalidateQueries({ queryKey: ["roles"] });
    },
  });
}

export function useSimulateRbac() {
  return useMutation({
    mutationFn: async (
      payload: SimulateRbacPayload,
    ): Promise<SimulateRbacResult> => {
      const { data } = await client.post<SimulateRbacResult>(
        "/api/rbac/simulate",
        payload,
      );
      return data;
    },
  });
}
