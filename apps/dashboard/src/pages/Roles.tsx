import {
  Alert,
  AlertIcon,
  Badge,
  Box,
  Button,
  Center,
  Checkbox,
  CheckboxGroup,
  Divider,
  FormControl,
  FormLabel,
  Heading,
  HStack,
  Input,
  Modal,
  ModalBody,
  ModalContent,
  ModalFooter,
  ModalHeader,
  ModalOverlay,
  Spinner,
  Tab,
  TabList,
  Table,
  TabPanel,
  TabPanels,
  Tabs,
  Tbody,
  Td,
  Text,
  Textarea,
  Th,
  Thead,
  Tr,
  useDisclosure,
  useToast,
  VStack,
} from "@chakra-ui/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  type Role,
  useCreateRole,
  usePolicies,
  useRoles,
  useUpdateRole,
} from "@/api/hooks/useRbac";
import { semanticTokens } from "@/styles/themes.css";

export default function Roles() {
  const { t } = useTranslation();
  const toast = useToast();

  const { data: roles, isLoading, isError } = useRoles();
  const { data: allPolicies } = usePolicies();
  const createRole = useCreateRole();
  const updateRole = useUpdateRole();

  const { isOpen: isCreateOpen, onOpen: onCreateOpen, onClose: onCreateClose } = useDisclosure();
  const { isOpen: isDetailOpen, onOpen: onDetailOpen, onClose: onDetailClose } = useDisclosure();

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
          toast({
            title: t("roles.created"),
            status: "success",
            duration: 3000,
          });
          setNewName("");
          setNewDescription("");
          setNewPolicyIds([]);
          onCreateClose();
        },
        onError: () => {
          toast({ title: t("common.error"), status: "error", duration: 3000 });
        },
      },
    );
  };

  const openDetail = (role: Role) => {
    setSelectedRole(role);
    setEditPolicyIds(role.policies.map((p) => p.id));
    onDetailOpen();
  };

  const handleUpdatePolicies = () => {
    if (!selectedRole) return;
    updateRole.mutate(
      { id: selectedRole.id, policy_ids: editPolicyIds },
      {
        onSuccess: () => {
          toast({
            title: t("roles.updated"),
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
        <Heading size="lg">{t("roles.title")}</Heading>
        <Button colorScheme="brand" onClick={onCreateOpen}>
          {t("roles.create")}
        </Button>
      </HStack>

      <Box
        bg={semanticTokens.color.bg.surface}
        borderRadius="lg"
        boxShadow="sm"
        overflowX="auto"
        borderWidth="1px"
        borderColor={semanticTokens.color.border.subtle}
      >
        <Table>
          <Thead>
            <Tr>
              <Th>{t("roles.name")}</Th>
              <Th>{t("roles.description")}</Th>
              <Th>{t("roles.system")}</Th>
              <Th>{t("roles.policyCount")}</Th>
              <Th>{t("roles.userCount")}</Th>
              <Th>{t("roles.actions")}</Th>
            </Tr>
          </Thead>
          <Tbody>
            {roles?.map((role) => (
              <Tr key={role.id}>
                <Td fontWeight="medium">{role.name}</Td>
                <Td fontSize="sm" color={semanticTokens.color.text.muted} maxW="300px" isTruncated>
                  {role.description}
                </Td>
                <Td>
                  {role.is_system && <Badge colorScheme="purple">{t("roles.systemBadge")}</Badge>}
                </Td>
                <Td>{role.policies.length}</Td>
                <Td>{role.user_count}</Td>
                <Td>
                  <Button size="xs" variant="outline" onClick={() => openDetail(role)}>
                    {t("roles.detail")}
                  </Button>
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </Box>

      {/* Create Role Modal */}
      <Modal isOpen={isCreateOpen} onClose={onCreateClose} size="lg">
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>{t("roles.create")}</ModalHeader>
          <ModalBody>
            <VStack spacing={4}>
              <FormControl isRequired>
                <FormLabel>{t("roles.name")}</FormLabel>
                <Input value={newName} onChange={(e) => setNewName(e.target.value)} />
              </FormControl>
              <FormControl>
                <FormLabel>{t("roles.description")}</FormLabel>
                <Textarea
                  value={newDescription}
                  onChange={(e) => setNewDescription(e.target.value)}
                />
              </FormControl>
              <FormControl>
                <FormLabel>{t("roles.attachPolicies")}</FormLabel>
                <CheckboxGroup
                  value={newPolicyIds}
                  onChange={(val) => setNewPolicyIds(val as string[])}
                >
                  <VStack align="start" spacing={2} maxH="200px" overflowY="auto">
                    {allPolicies?.map((policy) => (
                      <Checkbox key={policy.id} value={policy.id}>
                        <HStack spacing={2}>
                          <Text>{policy.name}</Text>
                          {policy.is_system && (
                            <Badge fontSize="xs" colorScheme="purple">
                              {t("roles.systemBadge")}
                            </Badge>
                          )}
                        </HStack>
                      </Checkbox>
                    ))}
                  </VStack>
                </CheckboxGroup>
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
              isLoading={createRole.isPending}
              isDisabled={!newName}
            >
              {t("common.create")}
            </Button>
          </ModalFooter>
        </ModalContent>
      </Modal>

      {/* Role Detail Modal */}
      {selectedRole && (
        <Modal isOpen={isDetailOpen} onClose={onDetailClose} size="xl">
          <ModalOverlay />
          <ModalContent>
            <ModalHeader>
              <HStack>
                <Text>{selectedRole.name}</Text>
                {selectedRole.is_system && (
                  <Badge colorScheme="purple">{t("roles.systemBadge")}</Badge>
                )}
              </HStack>
            </ModalHeader>
            <ModalBody>
              <Tabs>
                <TabList>
                  <Tab>{t("roles.policies")}</Tab>
                  <Tab>{t("roles.users")}</Tab>
                </TabList>
                <TabPanels>
                  {/* Policies Tab */}
                  <TabPanel>
                    <VStack align="stretch" spacing={4}>
                      <Text fontSize="sm" color={semanticTokens.color.text.muted}>
                        {selectedRole.description}
                      </Text>
                      <Divider />
                      <CheckboxGroup
                        value={editPolicyIds}
                        onChange={(val) => setEditPolicyIds(val as string[])}
                      >
                        <VStack align="start" spacing={2}>
                          {allPolicies?.map((policy) => (
                            <Checkbox
                              key={policy.id}
                              value={policy.id}
                              isDisabled={selectedRole.is_system}
                            >
                              <HStack spacing={2}>
                                <Text>{policy.name}</Text>
                                {policy.is_system && (
                                  <Badge fontSize="xs" colorScheme="purple">
                                    {t("roles.systemBadge")}
                                  </Badge>
                                )}
                              </HStack>
                            </Checkbox>
                          ))}
                        </VStack>
                      </CheckboxGroup>
                      {!selectedRole.is_system && (
                        <Button
                          colorScheme="brand"
                          onClick={handleUpdatePolicies}
                          isLoading={updateRole.isPending}
                          alignSelf="flex-start"
                        >
                          {t("common.save")}
                        </Button>
                      )}
                    </VStack>
                  </TabPanel>

                  {/* Users Tab */}
                  <TabPanel>
                    <Text fontSize="sm" color={semanticTokens.color.text.muted}>
                      {t("roles.userCount")}: {selectedRole.user_count}
                    </Text>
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
