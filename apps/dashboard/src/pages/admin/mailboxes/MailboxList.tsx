import {
  Alert,
  AlertIcon,
  Badge,
  Box,
  Button,
  Center,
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
  NumberDecrementStepper,
  NumberIncrementStepper,
  NumberInput,
  NumberInputField,
  NumberInputStepper,
  Progress,
  Select,
  Spinner,
  Table,
  Tbody,
  Td,
  Text,
  Th,
  Thead,
  Tr,
  useDisclosure,
  useToast,
  VStack,
} from "@chakra-ui/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";
import { useDomains } from "@/api/hooks/useDomains";
import { useCreateMailbox, useMailboxes } from "@/api/hooks/useMailboxes";

function formatBytes(bytes: number): string {
  if (bytes === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(1024));
  return `${(bytes / 1024 ** i).toFixed(1)} ${units[i]}`;
}

function quotaPercent(used: number, total: number): number {
  if (total === 0) return 0;
  return Math.min(100, Math.round((used / total) * 100));
}

const typeColorMap: Record<string, string> = {
  personal: "blue",
  shared: "purple",
  system: "orange",
};

export default function MailboxList() {
  const { t } = useTranslation();
  const toast = useToast();
  const navigate = useNavigate();

  const [page, setPage] = useState(1);
  const [filterType, setFilterType] = useState("");
  const [filterDomain, setFilterDomain] = useState("");
  const [search, setSearch] = useState("");

  const { data, isLoading, isError } = useMailboxes({
    page,
    page_size: 25,
    type: (filterType as "personal" | "shared" | "system") || undefined,
    domain_id: filterDomain || undefined,
    search: search || undefined,
  });
  const { data: domains } = useDomains();
  const createMailbox = useCreateMailbox();

  const { isOpen, onOpen, onClose } = useDisclosure();
  const [newAddress, setNewAddress] = useState("");
  const [newDomainId, setNewDomainId] = useState("");
  const [newQuota, setNewQuota] = useState("0");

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
          toast({ title: t("mailboxes.created"), status: "success", duration: 3000 });
          setNewAddress("");
          setNewDomainId("");
          setNewQuota("0");
          onClose();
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
        <Spinner size="lg" />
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
      <HStack justify="space-between" mb={3}>
        <Heading size="lg">{t("mailboxes.title")}</Heading>
        <Button colorScheme="brand" onClick={onOpen}>
          {t("mailboxes.createShared")}
        </Button>
      </HStack>

      {/* Filters */}
      <HStack mb={3} spacing={3}>
        <Input
          placeholder={t("admin.mailboxes.searchPlaceholder")}
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          maxW="250px"
          bg="white"
        />
        <Select
          placeholder={t("mailboxes.allTypes")}
          value={filterType}
          onChange={(e) => {
            setFilterType(e.target.value);
            setPage(1);
          }}
          maxW="150px"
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

      <Box bg="white" borderRadius="md" boxShadow="sm" overflowX="auto">
        <Table>
          <Thead>
            <Tr>
              <Th>{t("mailboxes.address")}</Th>
              <Th>{t("mailboxes.type")}</Th>
              <Th>{t("mailboxes.domain")}</Th>
              <Th>{t("mailboxes.quota")}</Th>
              <Th>{t("admin.mailboxes.messages")}</Th>
              <Th>{t("mailboxes.status")}</Th>
            </Tr>
          </Thead>
          <Tbody>
            {data?.items.map((mb) => {
              const pct = quotaPercent(mb.used_bytes, mb.quota_bytes);
              return (
                <Tr
                  key={mb.id}
                  cursor="pointer"
                  _hover={{ bg: "gray.50" }}
                  onClick={() => navigate(`/admin/mailboxes/${mb.id}`)}
                >
                  <Td fontWeight="medium" fontSize="sm">
                    {mb.address}
                  </Td>
                  <Td>
                    <Badge colorScheme={typeColorMap[mb.type] ?? "gray"} fontSize="2xs">
                      {t(`mailboxes.${mb.type}`)}
                    </Badge>
                  </Td>
                  <Td fontSize="xs" color="gray.600">
                    {mb.domain_name}
                  </Td>
                  <Td minW="130px">
                    {mb.quota_bytes === 0 ? (
                      <Text fontSize="xs" color="gray.400">
                        {t("mailboxes.unlimited")}
                      </Text>
                    ) : (
                      <VStack align="stretch" spacing={0.5}>
                        <Progress
                          value={pct}
                          size="xs"
                          colorScheme={pct > 90 ? "red" : pct > 70 ? "yellow" : "green"}
                          borderRadius="full"
                        />
                        <Text fontSize="2xs" color="gray.500">
                          {formatBytes(mb.used_bytes)} / {formatBytes(mb.quota_bytes)}
                        </Text>
                      </VStack>
                    )}
                  </Td>
                  <Td>
                    <Text fontSize="xs" color="gray.600">
                      {formatBytes(mb.used_bytes)}
                    </Text>
                  </Td>
                  <Td>
                    <Badge colorScheme={mb.is_active ? "green" : "gray"} fontSize="2xs">
                      {mb.is_active ? t("mailboxes.active") : t("mailboxes.inactive")}
                    </Badge>
                  </Td>
                </Tr>
              );
            })}
          </Tbody>
        </Table>
      </Box>

      {/* Pagination */}
      {data && data.total_pages > 1 && (
        <HStack justify="center" mt={3} spacing={2}>
          <Button
            variant="outline"
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            isDisabled={page <= 1}
          >
            {t("common.prev")}
          </Button>
          <Text fontSize="xs">
            {page} / {data.total_pages}
          </Text>
          <Button
            variant="outline"
            onClick={() => setPage((p) => Math.min(data.total_pages, p + 1))}
            isDisabled={page >= data.total_pages}
          >
            {t("common.next")}
          </Button>
        </HStack>
      )}

      {/* Create Modal */}
      <Modal isOpen={isOpen} onClose={onClose} isCentered size="sm">
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>{t("mailboxes.createShared")}</ModalHeader>
          <ModalBody>
            <VStack spacing={3}>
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
                <NumberInput value={newQuota} onChange={setNewQuota} min={0}>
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
            <Button mr={2} onClick={onClose}>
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
    </Box>
  );
}
