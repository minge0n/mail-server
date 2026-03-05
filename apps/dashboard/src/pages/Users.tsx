import { useState } from "react";
import {
  Box,
  Heading,
  Button,
  Table,
  Thead,
  Tbody,
  Tr,
  Th,
  Td,
  Badge,
  Spinner,
  Center,
  Alert,
  AlertIcon,
  HStack,
  VStack,
  Text,
  Input,
  FormControl,
  FormLabel,
  Select,
  useToast,
  useDisclosure,
  Modal,
  ModalOverlay,
  ModalContent,
  ModalHeader,
  ModalBody,
  ModalFooter,
  Tabs,
  TabList,
  TabPanels,
  Tab,
  TabPanel,
  Divider,
} from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import {
  useUsers,
  useCreateUser,
  useUpdateUser,
  useResetPassword,
  type User,
} from "@/api/hooks/useUsers";
import {
  useUserRoles,
  useAssignRole,
  useUnassignRole,
  useRoles,
} from "@/api/hooks/useRbac";

export default function Users() {
  const { t } = useTranslation();
  const toast = useToast();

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

  const {
    isOpen: isCreateOpen,
    onOpen: onCreateOpen,
    onClose: onCreateClose,
  } = useDisclosure();
  const {
    isOpen: isDetailOpen,
    onOpen: onDetailOpen,
    onClose: onDetailClose,
  } = useDisclosure();

  const [selectedUser, setSelectedUser] = useState<User | null>(null);

  // Create form state
  const [newUsername, setNewUsername] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newLang, setNewLang] = useState<"en" | "ko">("en");

  // Edit form state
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
          toast({
            title: t("users.created"),
            status: "success",
            duration: 3000,
          });
          setNewUsername("");
          setNewEmail("");
          setNewPassword("");
          onCreateClose();
        },
        onError: () => {
          toast({ title: t("common.error"), status: "error", duration: 3000 });
        },
      },
    );
  };

  const openDetail = (user: User) => {
    setSelectedUser(user);
    setEditUsername(user.username);
    setEditLang(user.preferred_language);
    onDetailOpen();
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
          toast({
            title: t("users.updated"),
            status: "success",
            duration: 3000,
          });
        },
        onError: () => {
          toast({ title: t("common.error"), status: "error", duration: 3000 });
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
          setSelectedUser((prev) =>
            prev ? { ...prev, is_active: !prev.is_active } : null,
          );
          toast({
            title: t("users.updated"),
            status: "success",
            duration: 3000,
          });
        },
      },
    );
  };

  const handleResetPassword = () => {
    if (!selectedUser) return;
    resetPassword.mutate(selectedUser.id, {
      onSuccess: () => {
        toast({
          title: t("users.passwordReset"),
          status: "success",
          duration: 3000,
        });
      },
      onError: () => {
        toast({ title: t("common.error"), status: "error", duration: 3000 });
      },
    });
  };

  if (isLoading) {
    return (
      <Center py={10}>
        <Spinner size="xl" />
      </Center>
    );
  }

  if (isError) {
    return (
      <Alert status="error" borderRadius="md">
        <AlertIcon />
        {t("common.error")}
      </Alert>
    );
  }

  return (
    <Box>
      <HStack justify="space-between" mb={6}>
        <Heading size="lg">{t("users.title")}</Heading>
        <Button colorScheme="brand" onClick={onCreateOpen}>
          {t("users.create")}
        </Button>
      </HStack>

      {/* Search */}
      <Box mb={4}>
        <Input
          placeholder={t("users.searchPlaceholder")}
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          maxW="400px"
          bg="white"
        />
      </Box>

      <Box bg="white" borderRadius="lg" boxShadow="sm" overflowX="auto">
        <Table>
          <Thead>
            <Tr>
              <Th>{t("users.username")}</Th>
              <Th>{t("users.email")}</Th>
              <Th>{t("users.roles")}</Th>
              <Th>{t("users.status")}</Th>
              <Th>{t("users.actions")}</Th>
            </Tr>
          </Thead>
          <Tbody>
            {data?.items.map((user) => (
              <Tr key={user.id}>
                <Td fontWeight="medium">{user.username}</Td>
                <Td>{user.email}</Td>
                <Td>
                  <HStack spacing={1} flexWrap="wrap">
                    {user.roles.map((role) => (
                      <Badge key={role} colorScheme="blue" fontSize="xs">
                        {role}
                      </Badge>
                    ))}
                  </HStack>
                </Td>
                <Td>
                  <Badge colorScheme={user.is_active ? "green" : "gray"}>
                    {user.is_active
                      ? t("users.active")
                      : t("users.inactive")}
                  </Badge>
                </Td>
                <Td>
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() => openDetail(user)}
                  >
                    {t("users.detail")}
                  </Button>
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </Box>

      {/* Pagination */}
      {data && data.total_pages > 1 && (
        <HStack justify="center" mt={4} spacing={2}>
          <Button
            size="sm"
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            isDisabled={page <= 1}
          >
            {t("common.prev")}
          </Button>
          <Text fontSize="sm">
            {page} / {data.total_pages}
          </Text>
          <Button
            size="sm"
            onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
            isDisabled={page >= data.total_pages}
          >
            {t("common.next")}
          </Button>
        </HStack>
      )}

      {/* Create User Modal */}
      <Modal isOpen={isCreateOpen} onClose={onCreateClose} isCentered>
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>{t("users.create")}</ModalHeader>
          <ModalBody>
            <VStack spacing={4}>
              <FormControl isRequired>
                <FormLabel>{t("users.username")}</FormLabel>
                <Input
                  value={newUsername}
                  onChange={(e) => setNewUsername(e.target.value)}
                />
              </FormControl>
              <FormControl isRequired>
                <FormLabel>{t("users.email")}</FormLabel>
                <Input
                  type="email"
                  value={newEmail}
                  onChange={(e) => setNewEmail(e.target.value)}
                />
              </FormControl>
              <FormControl isRequired>
                <FormLabel>{t("users.password")}</FormLabel>
                <Input
                  type="password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                />
              </FormControl>
              <FormControl>
                <FormLabel>{t("users.language")}</FormLabel>
                <Select
                  value={newLang}
                  onChange={(e) =>
                    setNewLang(e.target.value as "en" | "ko")
                  }
                >
                  <option value="en">English</option>
                  <option value="ko">한국어</option>
                </Select>
              </FormControl>
            </VStack>
          </ModalBody>
          <ModalFooter>
            <Button mr={3} onClick={onCreateClose}>
              {t("common.cancel")}
            </Button>
            <Button
              colorScheme="brand"
              onClick={handleCreate}
              isLoading={createUser.isPending}
              isDisabled={!newUsername || !newEmail || !newPassword}
            >
              {t("common.create")}
            </Button>
          </ModalFooter>
        </ModalContent>
      </Modal>

      {/* User Detail Modal */}
      {selectedUser && (
        <Modal
          isOpen={isDetailOpen}
          onClose={onDetailClose}
          size="xl"
        >
          <ModalOverlay />
          <ModalContent>
            <ModalHeader>{selectedUser.username}</ModalHeader>
            <ModalBody>
              <Tabs>
                <TabList>
                  <Tab>{t("users.info")}</Tab>
                  <Tab>{t("users.roles")}</Tab>
                  <Tab>{t("users.authProviders")}</Tab>
                </TabList>
                <TabPanels>
                  {/* Info Tab */}
                  <TabPanel>
                    <VStack spacing={4} align="stretch">
                      <FormControl>
                        <FormLabel>{t("users.username")}</FormLabel>
                        <Input
                          value={editUsername}
                          onChange={(e) => setEditUsername(e.target.value)}
                        />
                      </FormControl>
                      <FormControl>
                        <FormLabel>{t("users.email")}</FormLabel>
                        <Input value={selectedUser.email} isReadOnly />
                      </FormControl>
                      <FormControl>
                        <FormLabel>{t("users.language")}</FormLabel>
                        <Select
                          value={editLang}
                          onChange={(e) =>
                            setEditLang(e.target.value as "en" | "ko")
                          }
                        >
                          <option value="en">English</option>
                          <option value="ko">한국어</option>
                        </Select>
                      </FormControl>
                      <HStack spacing={3}>
                        <Button
                          colorScheme="brand"
                          onClick={handleUpdate}
                          isLoading={updateUser.isPending}
                        >
                          {t("common.save")}
                        </Button>
                        <Button
                          colorScheme="orange"
                          variant="outline"
                          onClick={handleResetPassword}
                          isLoading={resetPassword.isPending}
                        >
                          {t("users.resetPassword")}
                        </Button>
                        <Button
                          colorScheme={selectedUser.is_active ? "red" : "green"}
                          variant="outline"
                          onClick={handleToggleActive}
                        >
                          {selectedUser.is_active
                            ? t("users.deactivate")
                            : t("users.activate")}
                        </Button>
                      </HStack>
                    </VStack>
                  </TabPanel>

                  {/* Roles Tab */}
                  <TabPanel>
                    <UserRolesPanel
                      userId={selectedUser.id}
                      allRoles={allRoles ?? []}
                    />
                  </TabPanel>

                  {/* Auth Providers Tab */}
                  <TabPanel>
                    {selectedUser.auth_providers.length === 0 ? (
                      <Text color="gray.500">
                        {t("users.noAuthProviders")}
                      </Text>
                    ) : (
                      <VStack align="stretch" spacing={2}>
                        {selectedUser.auth_providers.map((provider) => (
                          <HStack
                            key={`${provider.provider_type}-${provider.provider_name}`}
                            p={3}
                            borderWidth="1px"
                            borderRadius="md"
                          >
                            <Badge colorScheme="purple">
                              {provider.provider_type}
                            </Badge>
                            <Text>{provider.provider_name}</Text>
                            <Text fontSize="sm" color="gray.500" ml="auto">
                              {new Date(
                                provider.linked_at,
                              ).toLocaleDateString()}
                            </Text>
                          </HStack>
                        ))}
                      </VStack>
                    )}
                  </TabPanel>
                </TabPanels>
              </Tabs>
            </ModalBody>
            <ModalFooter>
              <Button onClick={onDetailClose}>{t("common.close")}</Button>
            </ModalFooter>
          </ModalContent>
        </Modal>
      )}
    </Box>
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
  const toast = useToast();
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
          toast({
            title: t("users.roleAssigned"),
            status: "success",
            duration: 3000,
          });
        },
      },
    );
  };

  const handleUnassign = (roleId: string) => {
    unassignRole.mutate(
      { userId, roleId },
      {
        onSuccess: () => {
          toast({
            title: t("users.roleUnassigned"),
            status: "success",
            duration: 3000,
          });
        },
      },
    );
  };

  if (isLoading) {
    return <Spinner />;
  }

  const assignedRoleIds = new Set(userRoles?.map((r) => r.role_id) ?? []);
  const availableRoles = allRoles.filter((r) => !assignedRoleIds.has(r.id));

  return (
    <VStack align="stretch" spacing={4}>
      {/* Current roles */}
      {userRoles?.map((assignment) => (
        <HStack
          key={assignment.role_id}
          p={3}
          borderWidth="1px"
          borderRadius="md"
          justify="space-between"
        >
          <VStack align="start" spacing={0}>
            <Text fontWeight="medium">{assignment.role_name}</Text>
            {assignment.scope && (
              <Text fontSize="xs" color="gray.500">
                {JSON.stringify(assignment.scope)}
              </Text>
            )}
          </VStack>
          <Button
            size="xs"
            colorScheme="red"
            variant="outline"
            onClick={() => handleUnassign(assignment.role_id)}
            isLoading={unassignRole.isPending}
          >
            {t("users.unassignRole")}
          </Button>
        </HStack>
      ))}

      <Divider />

      {/* Assign new role */}
      <HStack>
        <Select
          placeholder={t("users.selectRole")}
          value={selectedRoleId}
          onChange={(e) => setSelectedRoleId(e.target.value)}
          flex={1}
        >
          {availableRoles.map((role) => (
            <option key={role.id} value={role.id}>
              {role.name}
            </option>
          ))}
        </Select>
        <Button
          colorScheme="brand"
          onClick={handleAssign}
          isLoading={assignRole.isPending}
          isDisabled={!selectedRoleId}
        >
          {t("users.assignRole")}
        </Button>
      </HStack>
    </VStack>
  );
}
