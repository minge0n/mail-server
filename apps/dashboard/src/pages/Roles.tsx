import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Loader2, AlertCircle } from "lucide-react";
import { toast } from "sonner";
import {
  type Role,
  useCreateRole,
  usePolicies,
  useRoles,
  useUpdateRole,
} from "@/api/hooks/useRbac";
import DataTable from "@/components/DataTable";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Textarea } from "@/components/ui/textarea";
import { Separator } from "@/components/ui/separator";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from "@/components/ui/dialog";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs";

export default function Roles() {
  const { t } = useTranslation();

  const { data: roles, isLoading, isError } = useRoles();
  const { data: allPolicies } = usePolicies();
  const createRole = useCreateRole();
  const updateRole = useUpdateRole();

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [isDetailOpen, setIsDetailOpen] = useState(false);

  const [selectedRole, setSelectedRole] = useState<Role | null>(null);

  // Create form
  const [newName, setNewName] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [newPolicyIds, setNewPolicyIds] = useState<string[]>([]);

  // Edit form
  const [editPolicyIds, setEditPolicyIds] = useState<string[]>([]);

  const handleCreate = () => {
    createRole.mutate(
      {
        name: newName,
        description: newDescription,
        policy_ids: newPolicyIds,
      },
      {
        onSuccess: () => {
          toast.success(t("roles.created"));
          setNewName("");
          setNewDescription("");
          setNewPolicyIds([]);
          setIsCreateOpen(false);
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const openDetail = (role: Role) => {
    setSelectedRole(role);
    setEditPolicyIds(role.policies.map((p) => p.id));
    setIsDetailOpen(true);
  };

  const handleUpdatePolicies = () => {
    if (!selectedRole) return;
    updateRole.mutate(
      { id: selectedRole.id, policy_ids: editPolicyIds },
      {
        onSuccess: () => {
          toast.success(t("roles.updated"));
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const toggleNewPolicy = (policyId: string, checked: boolean) => {
    setNewPolicyIds((prev) =>
      checked ? [...prev, policyId] : prev.filter((id) => id !== policyId),
    );
  };

  const toggleEditPolicy = (policyId: string, checked: boolean) => {
    setEditPolicyIds((prev) =>
      checked ? [...prev, policyId] : prev.filter((id) => id !== policyId),
    );
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-8 w-8 animate-spin" />
      </div>
    );
  }

  if (isError) {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertDescription>{t("common.error")}</AlertDescription>
      </Alert>
    );
  }

  return (
    <div>
      <div className="mb-6 flex items-center justify-between">
        <h1 className="text-2xl font-semibold">{t("roles.title")}</h1>
        <Button onClick={() => setIsCreateOpen(true)}>{t("roles.create")}</Button>
      </div>

      <DataTable>
        <TableHeader>
          <TableRow>
            <TableHead>{t("roles.name")}</TableHead>
            <TableHead>{t("roles.description")}</TableHead>
            <TableHead>{t("roles.system")}</TableHead>
            <TableHead>{t("roles.policyCount")}</TableHead>
            <TableHead>{t("roles.userCount")}</TableHead>
            <TableHead>{t("roles.actions")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {roles?.map((role) => (
            <TableRow key={role.id}>
              <TableCell className="font-medium">{role.name}</TableCell>
              <TableCell className="max-w-[300px] truncate text-sm text-muted-foreground">
                {role.description}
              </TableCell>
              <TableCell>
                {role.is_system && (
                  <Badge className="bg-secondary text-secondary-foreground">{t("roles.systemBadge")}</Badge>
                )}
              </TableCell>
              <TableCell>{role.policies.length}</TableCell>
              <TableCell>{role.user_count}</TableCell>
              <TableCell>
                <Button variant="outline" size="sm" onClick={() => openDetail(role)}>
                  {t("roles.detail")}
                </Button>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </DataTable>

      {/* Create Role Modal */}
      <Dialog open={isCreateOpen} onOpenChange={setIsCreateOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>{t("roles.create")}</DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-4">
            <div className="space-y-1.5">
              <Label>{t("roles.name")}</Label>
              <Input value={newName} onChange={(e) => setNewName(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label>{t("roles.description")}</Label>
              <Textarea
                value={newDescription}
                onChange={(e) => setNewDescription(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label>{t("roles.attachPolicies")}</Label>
              <div className="flex max-h-[200px] flex-col items-start gap-2 overflow-y-auto">
                {allPolicies?.map((policy) => (
                  <div key={policy.id} className="flex items-center gap-2">
                    <Checkbox
                      checked={newPolicyIds.includes(policy.id)}
                      onCheckedChange={(checked) => toggleNewPolicy(policy.id, !!checked)}
                    />
                    <div className="flex items-center gap-2">
                      <span>{policy.name}</span>
                      {policy.is_system && (
                         <Badge variant="secondary" className="text-xs">
                           {t("roles.systemBadge")}
                         </Badge>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setIsCreateOpen(false)}>{t("common.cancel")}</Button>
            <Button
              onClick={handleCreate}
              disabled={!newName || createRole.isPending}
            >
              {createRole.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("common.create")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Role Detail Modal */}
      {selectedRole && (
        <Dialog open={isDetailOpen} onOpenChange={setIsDetailOpen}>
          <DialogContent className="max-w-xl">
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2">
                <span>{selectedRole.name}</span>
                {selectedRole.is_system && (
                  <Badge className="bg-secondary text-secondary-foreground">{t("roles.systemBadge")}</Badge>
                )}
              </DialogTitle>
            </DialogHeader>
            <Tabs defaultValue="policies">
              <TabsList>
                <TabsTrigger value="policies">{t("roles.policies")}</TabsTrigger>
                <TabsTrigger value="users">{t("roles.users")}</TabsTrigger>
              </TabsList>

              {/* Policies Tab */}
              <TabsContent value="policies">
                <div className="flex flex-col gap-4">
                  <p className="text-sm text-muted-foreground">
                    {selectedRole.description}
                  </p>
                  <Separator />
                  <div className="flex flex-col items-start gap-2">
                    {allPolicies?.map((policy) => (
                      <div key={policy.id} className="flex items-center gap-2">
                        <Checkbox
                          checked={editPolicyIds.includes(policy.id)}
                          onCheckedChange={(checked) => toggleEditPolicy(policy.id, !!checked)}
                          disabled={selectedRole.is_system}
                        />
                        <div className="flex items-center gap-2">
                          <span>{policy.name}</span>
                          {policy.is_system && (
                            <Badge variant="secondary" className="text-xs">
                              {t("roles.systemBadge")}
                            </Badge>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                  {!selectedRole.is_system && (
                    <Button
                      onClick={handleUpdatePolicies}
                      disabled={updateRole.isPending}
                      className="self-start"
                    >
                      {updateRole.isPending && (
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                      )}
                      {t("common.save")}
                    </Button>
                  )}
                </div>
              </TabsContent>

              {/* Users Tab */}
              <TabsContent value="users">
                <p className="text-sm text-muted-foreground">
                  {t("roles.userCount")}: {selectedRole.user_count}
                </p>
              </TabsContent>
            </Tabs>
            <DialogFooter>
              <Button variant="outline" onClick={() => setIsDetailOpen(false)}>{t("common.close")}</Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}
