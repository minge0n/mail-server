import { AlertCircle, Loader2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useAssignRole, useRoles, useUnassignRole, useUserRoles } from "@/api/hooks/useRbac";
import {
  type User,
  useCreateUser,
  useResetPassword,
  useUpdateUser,
  useUsers,
} from "@/api/hooks/useUsers";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { toast } from "sonner";

export default function Users() {
  const { t } = useTranslation();

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const { data, isLoading, isError } = useUsers({
    page,
    page_size: 20,
    search: search || undefined,
  });

  const createUser = useCreateUser();
  const updateUser = useUpdateUser();
  const resetPassword = useResetPassword();
  const { data: allRoles } = useRoles();

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [isDetailOpen, setIsDetailOpen] = useState(false);

  const [selectedUser, setSelectedUser] = useState<User | null>(null);

  const [newUsername, setNewUsername] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newLang, setNewLang] = useState<"en" | "ko">("en");

  const [editUsername, setEditUsername] = useState("");
  const [editLang, setEditLang] = useState<"en" | "ko">("en");

  const handleCreate = () => {
    createUser.mutate(
      {
        username: newUsername,
        email: newEmail,
        password: newPassword,
        preferred_language: newLang,
      },
      {
        onSuccess: () => {
          toast.success(t("users.created"));
          setNewUsername("");
          setNewEmail("");
          setNewPassword("");
          setNewLang("en");
          setIsCreateOpen(false);
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const openDetail = (user: User) => {
    setSelectedUser(user);
    setEditUsername(user.username);
    setEditLang(user.preferred_language);
    setIsDetailOpen(true);
  };

  const handleUpdate = () => {
    if (!selectedUser) return;

    updateUser.mutate(
      {
        id: selectedUser.id,
        username: editUsername,
        preferred_language: editLang,
      },
      {
        onSuccess: () => {
          setSelectedUser((prev) =>
            prev
              ? {
                  ...prev,
                  username: editUsername,
                  preferred_language: editLang,
                }
              : null,
          );
          toast.success(t("users.updated"));
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const handleToggleActive = () => {
    if (!selectedUser) return;

    updateUser.mutate(
      { id: selectedUser.id, is_active: !selectedUser.is_active },
      {
        onSuccess: () => {
          setSelectedUser((prev) => (prev ? { ...prev, is_active: !prev.is_active } : null));
          toast.success(t("users.updated"));
        },
        onError: () => {
          toast.error(t("common.error"));
        },
      },
    );
  };

  const handleResetPassword = () => {
    if (!selectedUser) return;

    resetPassword.mutate(selectedUser.id, {
      onSuccess: () => {
        toast.success(t("users.passwordReset"));
      },
      onError: () => {
        toast.error(t("common.error"));
      },
    });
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
      <div className="flex flex-col md:flex-row items-stretch md:items-center justify-between mb-6 gap-3">
        <h1 className="text-xl font-bold">{t("users.title")}</h1>
        <Button size="sm" onClick={() => setIsCreateOpen(true)} className="self-start md:self-auto">
          {t("users.create")}
        </Button>
      </div>

      <div className="mb-4">
        <Input
          placeholder={t("users.searchPlaceholder")}
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          className="max-w-[400px]"
        />
      </div>

      <div className="overflow-x-auto border border-border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("users.username")}</TableHead>
              <TableHead>{t("users.email")}</TableHead>
              <TableHead>{t("users.roles")}</TableHead>
              <TableHead>{t("users.status")}</TableHead>
              <TableHead>{t("users.actions")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data?.items.map((user) => (
              <TableRow key={user.id}>
                <TableCell className="font-medium">{user.username}</TableCell>
                <TableCell>{user.email}</TableCell>
                <TableCell>
                  <div className="flex items-center gap-1 flex-wrap">
                    {user.roles.map((role) => (
                      <Badge key={role} variant="secondary" className="text-xs">
                        {role}
                      </Badge>
                    ))}
                  </div>
                </TableCell>
                <TableCell>
                  <Badge
                    variant="outline"
                    className={user.is_active ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-600" : "text-muted-foreground"}
                  >
                    {user.is_active ? t("users.active") : t("users.inactive")}
                  </Badge>
                </TableCell>
                <TableCell>
                  <Button size="sm" variant="outline" onClick={() => openDetail(user)}>
                    {t("users.detail")}
                  </Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      {data && data.total_pages > 1 && (
        <div className="flex items-center justify-center mt-4 gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            disabled={page <= 1}
          >
            {t("common.prev")}
          </Button>
          <span className="text-sm">
            {page} / {data.total_pages}
          </span>
          <Button
            size="sm"
            variant="outline"
            onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
            disabled={page >= data.total_pages}
          >
            {t("common.next")}
          </Button>
        </div>
      )}

      {/* Create User Dialog */}
      <Dialog open={isCreateOpen} onOpenChange={setIsCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("users.create")}</DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-3">
            <div className="space-y-1.5">
              <Label>
                {t("users.username")} <span className="text-destructive">*</span>
              </Label>
              <Input value={newUsername} onChange={(e) => setNewUsername(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label>
                {t("users.email")} <span className="text-destructive">*</span>
              </Label>
              <Input
                type="email"
                value={newEmail}
                onChange={(e) => setNewEmail(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label>
                {t("users.password")} <span className="text-destructive">*</span>
              </Label>
              <Input
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label>{t("users.language")}</Label>
              <Select value={newLang} onValueChange={(val) => { if (val) setNewLang(val as "en" | "ko"); }} items={{ en: "English", ko: "한국어" }}>
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="en">English</SelectItem>
                  <SelectItem value="ko">한국어</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>
          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => setIsCreateOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              size="sm"
              onClick={handleCreate}
              disabled={createUser.isPending || !newUsername || !newEmail || !newPassword}
            >
              {createUser.isPending && (
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              )}
              {t("common.create")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* User Detail Dialog */}
      {selectedUser && (
        <Dialog open={isDetailOpen} onOpenChange={setIsDetailOpen}>
          <DialogContent className="max-w-xl">
            <DialogHeader>
              <DialogTitle>{selectedUser.username}</DialogTitle>
            </DialogHeader>
            <Tabs defaultValue="info">
              <TabsList>
                <TabsTrigger value="info">{t("users.info")}</TabsTrigger>
                <TabsTrigger value="roles">{t("users.roles")}</TabsTrigger>
                <TabsTrigger value="auth">{t("users.authProviders")}</TabsTrigger>
              </TabsList>

              <TabsContent value="info" className="pt-4">
                <div className="flex flex-col gap-3">
                  <div className="space-y-1.5">
                    <Label>{t("users.username")}</Label>
                    <Input
                      value={editUsername}
                      onChange={(e) => setEditUsername(e.target.value)}
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label>{t("users.email")}</Label>
                    <Input value={selectedUser.email} readOnly />
                  </div>
                  <div className="space-y-1.5">
                    <Label>{t("users.language")}</Label>
                    <Select value={editLang} onValueChange={(val) => { if (val) setEditLang(val as "en" | "ko"); }} items={{ en: "English", ko: "한국어" }}>
                      <SelectTrigger className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="en">English</SelectItem>
                        <SelectItem value="ko">한국어</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="flex items-center gap-3 flex-wrap">
                    <Button
                      size="sm"
                      onClick={handleUpdate}
                      disabled={updateUser.isPending}
                    >
                      {updateUser.isPending && (
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                      )}
                      {t("common.save")}
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      className=""
                      onClick={handleResetPassword}
                      disabled={resetPassword.isPending}
                    >
                      {resetPassword.isPending && (
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                      )}
                      {t("users.resetPassword")}
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      className=""
                      onClick={handleToggleActive}
                    >
                      {selectedUser.is_active ? t("users.deactivate") : t("users.activate")}
                    </Button>
                  </div>
                </div>
              </TabsContent>

              <TabsContent value="roles" className="pt-4">
                <UserRolesPanel userId={selectedUser.id} allRoles={allRoles ?? []} />
              </TabsContent>

              <TabsContent value="auth" className="pt-4">
                {selectedUser.auth_providers.length === 0 ? (
                  <p className="text-muted-foreground">{t("users.noAuthProviders")}</p>
                ) : (
                  <div className="flex flex-col gap-2">
                    {selectedUser.auth_providers.map((provider) => (
                      <div
                        key={`${provider.provider_type}-${provider.provider_name}`}
                        className="flex items-center p-3 border border-border rounded-md gap-3"
                      >
                        <Badge variant="secondary">
                          {provider.provider_type}
                        </Badge>
                        <span>{provider.provider_name}</span>
                        <span className="text-sm text-muted-foreground ml-auto">
                          {new Date(provider.linked_at).toLocaleDateString()}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </TabsContent>
            </Tabs>
            <DialogFooter>
              <Button size="sm" variant="outline" onClick={() => setIsDetailOpen(false)}>
                {t("common.close")}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}

function UserRolesPanel({
  userId,
  allRoles,
}: {
  userId: string;
  allRoles: Array<{ id: string; name: string }>;
}) {
  const { t } = useTranslation();
  const { data: userRoles, isLoading } = useUserRoles(userId);
  const assignRole = useAssignRole();
  const unassignRole = useUnassignRole();
  const [selectedRoleId, setSelectedRoleId] = useState("");

  const handleAssign = () => {
    if (!selectedRoleId) return;

    assignRole.mutate(
      { userId, role_id: selectedRoleId },
      {
        onSuccess: () => {
          setSelectedRoleId("");
          toast.success(t("users.roleAssigned"));
        },
      },
    );
  };

  const handleUnassign = (roleId: string) => {
    unassignRole.mutate(
      { userId, roleId },
      {
        onSuccess: () => {
          toast.success(t("users.roleUnassigned"));
        },
      },
    );
  };

  if (isLoading) {
    return <Loader2 className="h-4 w-4 animate-spin" />;
  }

  const assignedRoleIds = new Set(userRoles?.map((role) => role.role_id) ?? []);
  const availableRoles = allRoles.filter((role) => !assignedRoleIds.has(role.id));

  return (
    <div className="flex flex-col gap-4">
      {userRoles?.map((assignment) => (
        <div
          key={assignment.role_id}
          className="flex items-start justify-between p-3 border border-border rounded-md"
        >
          <div className="flex flex-col">
            <span className="font-medium">{assignment.role_name}</span>
            {assignment.scope && (
              <span className="text-xs text-muted-foreground">
                {JSON.stringify(assignment.scope)}
              </span>
            )}
          </div>
          <Button
            size="sm"
            variant="destructive"
            onClick={() => handleUnassign(assignment.role_id)}
            disabled={unassignRole.isPending}
          >
            {unassignRole.isPending && (
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            )}
            {t("users.unassignRole")}
          </Button>
        </div>
      ))}

      <Separator />

      <div className="flex items-start gap-2">
        <Select value={selectedRoleId || "__none__"} onValueChange={(val) => setSelectedRoleId(val === "__none__" || val === null ? "" : val)} items={{ __none__: t("users.selectRole"), ...Object.fromEntries(availableRoles.map((role) => [role.id, role.name])) }}>
          <SelectTrigger className="flex-1">
            <SelectValue placeholder={t("users.selectRole")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="__none__">{t("users.selectRole")}</SelectItem>
            {availableRoles.map((role) => (
              <SelectItem key={role.id} value={role.id}>
                {role.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Button
          size="sm"
          onClick={handleAssign}
          disabled={assignRole.isPending || !selectedRoleId}
        >
          {assignRole.isPending && (
            <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          )}
          {t("users.assignRole")}
        </Button>
      </div>
    </div>
  );
}
