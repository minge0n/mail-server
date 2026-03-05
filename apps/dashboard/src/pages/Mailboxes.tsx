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
  Progress,
  Tabs,
  TabList,
  TabPanels,
  Tab,
  TabPanel,
  NumberInput,
  NumberInputField,
  NumberInputStepper,
  NumberIncrementStepper,
  NumberDecrementStepper,
  Checkbox,
  CheckboxGroup,
  Divider,
} from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import {
  useMailboxes,
  useCreateMailbox,
  useUpdateMailbox,
  useDeleteMailbox,
  useDelegates,
  useGrantDelegate,
  useRevokeDelegate,
  type Mailbox,
} from "@/api/hooks/useMailboxes";
import { useDomains } from "@/api/hooks/useDomains";

function formatBytes(bytes: number): string {
  if (bytes === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  return `${(bytes / Math.pow(1024, i)).toFixed(1)} ${units[i]}`;
}

function quotaPercent(used: number, total: number): number {
  if (total === 0) return 0;
  return Math.min(100, Math.round((used / total) * 100));
}

export default function Mailboxes() {
  const { t } = useTranslation();
  const toast = useToast();

  const [page, setPage] = useState(1);
  const [filterType, setFilterType] = useState("");
  const [filterDomain, setFilterDomain] = useState("");
  const { data, isLoading, isError } = useMailboxes({
    page,
    page_size: 20,
    type: filterType as "personal" | "shared" | "system" | undefined || undefined,
    domain_id: filterDomain || undefined,
  });
  const { data: domains } = useDomains();

  const createMailbox = useCreateMailbox();
  const updateMailbox = useUpdateMailbox();
  const deleteMailbox = useDeleteMailbox();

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

  const [selectedMailbox, setSelectedMailbox] = useState<Mailbox | null>(null);

  // Create form
  const [newAddress, setNewAddress] = useState("");
  const [newDomainId, setNewDomainId] = useState("");
  const [newQuota, setNewQuota] = useState("0");

  // Edit form
  const [editQuota, setEditQuota] = useState("0");

  const handleCreate = () => {
    createMailbox.mutate(
      {
        address: newAddress,
        domain_id: newDomainId,
        type: "shared",
        quota_bytes: Number(newQuota),
      },
      {
        onSuccess: () => {
          toast({
            title: t("mailboxes.created"),
            status: "success",
            duration: 3000,
          });
          setNewAddress("");
          setNewDomainId("");
          setNewQuota("0");
          onCreateClose();
        },
        onError: () => {
          toast({ title: t("common.error"), status: "error", duration: 3000 });
        },
      },
    );
  };

  const openDetail = (mailbox: Mailbox) => {
    setSelectedMailbox(mailbox);
    setEditQuota(String(mailbox.quota_bytes));
    onDetailOpen();
  };

  const handleUpdateQuota = () => {
    if (!selectedMailbox) return;
    updateMailbox.mutate(
      { id: selectedMailbox.id, quota_bytes: Number(editQuota) },
      {
        onSuccess: () => {
          toast({
            title: t("mailboxes.updated"),
            status: "success",
            duration: 3000,
          });
        },
      },
    );
  };

  const handleToggleActive = () => {
    if (!selectedMailbox) return;
    updateMailbox.mutate(
      { id: selectedMailbox.id, is_active: !selectedMailbox.is_active },
      {
        onSuccess: () => {
          setSelectedMailbox((prev) =>
            prev ? { ...prev, is_active: !prev.is_active } : null,
          );
          toast({
            title: t("mailboxes.updated"),
            status: "success",
            duration: 3000,
          });
        },
      },
    );
  };

  const handleDelete = () => {
    if (!selectedMailbox) return;
    deleteMailbox.mutate(selectedMailbox.id, {
      onSuccess: () => {
        toast({
          title: t("mailboxes.deleted"),
          status: "success",
          duration: 3000,
        });
        onDetailClose();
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

  const typeColorMap: Record<string, string> = {
    personal: "blue",
    shared: "purple",
    system: "orange",
  };

  return (
    <Box>
      <HStack justify="space-between" mb={6}>
        <Heading size="lg">{t("mailboxes.title")}</Heading>
        <Button colorScheme="brand" onClick={onCreateOpen}>
          {t("mailboxes.createShared")}
        </Button>
      </HStack>

      {/* Filters */}
      <HStack mb={4} spacing={4}>
        <Select
          placeholder={t("mailboxes.allTypes")}
          value={filterType}
          onChange={(e) => {
            setFilterType(e.target.value);
            setPage(1);
          }}
          maxW="200px"
          bg="white"
        >
          <option value="personal">{t("mailboxes.personal")}</option>
          <option value="shared">{t("mailboxes.shared")}</option>
          <option value="system">{t("mailboxes.system")}</option>
        </Select>
        <Select
          placeholder={t("mailboxes.allDomains")}
          value={filterDomain}
          onChange={(e) => {
            setFilterDomain(e.target.value);
            setPage(1);
          }}
          maxW="200px"
          bg="white"
        >
          {domains?.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </Select>
      </HStack>

      <Box bg="white" borderRadius="lg" boxShadow="sm" overflowX="auto">
        <Table>
          <Thead>
            <Tr>
              <Th>{t("mailboxes.address")}</Th>
              <Th>{t("mailboxes.type")}</Th>
              <Th>{t("mailboxes.owner")}</Th>
              <Th>{t("mailboxes.domain")}</Th>
              <Th>{t("mailboxes.quota")}</Th>
              <Th>{t("mailboxes.status")}</Th>
              <Th>{t("mailboxes.actions")}</Th>
            </Tr>
          </Thead>
          <Tbody>
            {data?.items.map((mb) => {
              const pct = quotaPercent(mb.used_bytes, mb.quota_bytes);
              return (
                <Tr key={mb.id}>
                  <Td fontWeight="medium">{mb.address}</Td>
                  <Td>
                    <Badge colorScheme={typeColorMap[mb.type] ?? "gray"}>
                      {t(`mailboxes.${mb.type}`)}
                    </Badge>
                  </Td>
                  <Td>{mb.owner_email ?? "—"}</Td>
                  <Td>{mb.domain_name}</Td>
                  <Td minW="150px">
                    {mb.quota_bytes === 0 ? (
                      <Text fontSize="sm" color="gray.400">
                        {t("mailboxes.unlimited")}
                      </Text>
                    ) : (
                      <VStack align="stretch" spacing={1}>
                        <Progress
                          value={pct}
                          size="sm"
                          colorScheme={pct > 90 ? "red" : pct > 70 ? "yellow" : "green"}
                          borderRadius="full"
                        />
                        <Text fontSize="xs" color="gray.500">
                          {formatBytes(mb.used_bytes)} / {formatBytes(mb.quota_bytes)}
                        </Text>
                      </VStack>
                    )}
                  </Td>
                  <Td>
                    <Badge colorScheme={mb.is_active ? "green" : "gray"}>
                      {mb.is_active
                        ? t("mailboxes.active")
                        : t("mailboxes.inactive")}
                    </Badge>
                  </Td>
                  <Td>
                    <Button
                      size="xs"
                      variant="outline"
                      onClick={() => openDetail(mb)}
                    >
                      {t("mailboxes.detail")}
                    </Button>
                  </Td>
                </Tr>
              );
            })}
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

      {/* Create Shared Mailbox Modal */}
      <Modal isOpen={isCreateOpen} onClose={onCreateClose} isCentered>
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>{t("mailboxes.createShared")}</ModalHeader>
          <ModalBody>
            <VStack spacing={4}>
              <FormControl isRequired>
                <FormLabel>{t("mailboxes.address")}</FormLabel>
                <Input
                  value={newAddress}
                  onChange={(e) => setNewAddress(e.target.value)}
                  placeholder="info@example.com"
                />
              </FormControl>
              <FormControl isRequired>
                <FormLabel>{t("mailboxes.domain")}</FormLabel>
                <Select
                  placeholder={t("mailboxes.selectDomain")}
                  value={newDomainId}
                  onChange={(e) => setNewDomainId(e.target.value)}
                >
                  {domains?.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.name}
                    </option>
                  ))}
                </Select>
              </FormControl>
              <FormControl>
                <FormLabel>
                  {t("mailboxes.quotaBytes")} (0 = {t("mailboxes.unlimited")})
                </FormLabel>
                <NumberInput
                  value={newQuota}
                  onChange={setNewQuota}
                  min={0}
                >
                  <NumberInputField />
                  <NumberInputStepper>
                    <NumberIncrementStepper />
                    <NumberDecrementStepper />
                  </NumberInputStepper>
                </NumberInput>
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
              isLoading={createMailbox.isPending}
              isDisabled={!newAddress || !newDomainId}
            >
              {t("common.create")}
            </Button>
          </ModalFooter>
        </ModalContent>
      </Modal>

      {/* Mailbox Detail Modal */}
      {selectedMailbox && (
        <Modal isOpen={isDetailOpen} onClose={onDetailClose} size="xl">
          <ModalOverlay />
          <ModalContent>
            <ModalHeader>{selectedMailbox.address}</ModalHeader>
            <ModalBody>
              <Tabs>
                <TabList>
                  <Tab>{t("mailboxes.settings")}</Tab>
                  <Tab>{t("mailboxes.delegation")}</Tab>
                </TabList>
                <TabPanels>
                  {/* Settings Tab */}
                  <TabPanel>
                    <VStack spacing={4} align="stretch">
                      <HStack>
                        <Text fontWeight="semibold">{t("mailboxes.type")}:</Text>
                        <Badge colorScheme={typeColorMap[selectedMailbox.type] ?? "gray"}>
                          {t(`mailboxes.${selectedMailbox.type}`)}
                        </Badge>
                      </HStack>
                      <HStack>
                        <Text fontWeight="semibold">{t("mailboxes.owner")}:</Text>
                        <Text>{selectedMailbox.owner_email ?? "—"}</Text>
                      </HStack>
                      <FormControl>
                        <FormLabel>
                          {t("mailboxes.quotaBytes")} (0 = {t("mailboxes.unlimited")})
                        </FormLabel>
                        <NumberInput
                          value={editQuota}
                          onChange={setEditQuota}
                          min={0}
                        >
                          <NumberInputField />
                          <NumberInputStepper>
                            <NumberIncrementStepper />
                            <NumberDecrementStepper />
                          </NumberInputStepper>
                        </NumberInput>
                      </FormControl>
                      <HStack spacing={3}>
                        <Button
                          colorScheme="brand"
                          onClick={handleUpdateQuota}
                          isLoading={updateMailbox.isPending}
                        >
                          {t("common.save")}
                        </Button>
                        <Button
                          colorScheme={selectedMailbox.is_active ? "red" : "green"}
                          variant="outline"
                          onClick={handleToggleActive}
                        >
                          {selectedMailbox.is_active
                            ? t("mailboxes.deactivate")
                            : t("mailboxes.activate")}
                        </Button>
                        {selectedMailbox.type === "shared" && (
                          <Button
                            colorScheme="red"
                            onClick={handleDelete}
                            isLoading={deleteMailbox.isPending}
                          >
                            {t("common.delete")}
                          </Button>
                        )}
                      </HStack>
                    </VStack>
                  </TabPanel>

                  {/* Delegation Tab */}
                  <TabPanel>
                    <DelegationPanel mailboxId={selectedMailbox.id} />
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

const MAIL_PERMISSIONS = ["mail:read", "mail:send", "mail:manage", "mail:delegate"];

function DelegationPanel({ mailboxId }: { mailboxId: string }) {
  const { t } = useTranslation();
  const toast = useToast();
  const { data: delegates, isLoading } = useDelegates(mailboxId);
  const grantDelegate = useGrantDelegate();
  const revokeDelegate = useRevokeDelegate();

  const [userId, setUserId] = useState("");
  const [permissions, setPermissions] = useState<string[]>(["mail:read"]);

  const handleGrant = () => {
    grantDelegate.mutate(
      { mailboxId, user_id: userId, permissions },
      {
        onSuccess: () => {
          setUserId("");
          setPermissions(["mail:read"]);
          toast({
            title: t("mailboxes.delegateGranted"),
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

  const handleRevoke = (delegateUserId: string) => {
    revokeDelegate.mutate(
      { mailboxId, userId: delegateUserId },
      {
        onSuccess: () => {
          toast({
            title: t("mailboxes.delegateRevoked"),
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

  return (
    <VStack align="stretch" spacing={4}>
      {/* Current delegates */}
      {delegates?.length === 0 && (
        <Text color="gray.500">{t("mailboxes.noDelegates")}</Text>
      )}
      {delegates?.map((delegate) => (
        <HStack
          key={delegate.user_id}
          p={3}
          borderWidth="1px"
          borderRadius="md"
          justify="space-between"
        >
          <VStack align="start" spacing={1}>
            <Text fontWeight="medium">{delegate.user_email}</Text>
            <HStack spacing={1}>
              {delegate.permissions.map((perm) => (
                <Badge key={perm} fontSize="xs" colorScheme="teal">
                  {perm}
                </Badge>
              ))}
            </HStack>
          </VStack>
          <Button
            size="xs"
            colorScheme="red"
            variant="outline"
            onClick={() => handleRevoke(delegate.user_id)}
            isLoading={revokeDelegate.isPending}
          >
            {t("mailboxes.revokeDelegate")}
          </Button>
        </HStack>
      ))}

      <Divider />

      {/* Grant new delegate */}
      <Heading size="sm">{t("mailboxes.grantDelegate")}</Heading>
      <FormControl>
        <FormLabel>{t("mailboxes.userId")}</FormLabel>
        <Input
          value={userId}
          onChange={(e) => setUserId(e.target.value)}
          placeholder={t("mailboxes.userIdPlaceholder")}
        />
      </FormControl>
      <FormControl>
        <FormLabel>{t("mailboxes.permissions")}</FormLabel>
        <CheckboxGroup
          value={permissions}
          onChange={(val) => setPermissions(val as string[])}
        >
          <VStack align="start" spacing={1}>
            {MAIL_PERMISSIONS.map((perm) => (
              <Checkbox key={perm} value={perm}>
                {perm}
              </Checkbox>
            ))}
          </VStack>
        </CheckboxGroup>
      </FormControl>
      <Button
        colorScheme="brand"
        onClick={handleGrant}
        isLoading={grantDelegate.isPending}
        isDisabled={!userId || permissions.length === 0}
        alignSelf="flex-start"
      >
        {t("mailboxes.grantDelegate")}
      </Button>
    </VStack>
  );
}
