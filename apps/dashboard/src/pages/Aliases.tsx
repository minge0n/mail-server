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
  HStack,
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
  Divider,
  Code,

} from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import {
  useAliases,
  useCreateAlias,
  useDeleteAlias,
  useResolveAlias,
} from "@/api/hooks/useAliases";
import { useMailboxes } from "@/api/hooks/useMailboxes";

export default function Aliases() {
  const { t } = useTranslation();
  const toast = useToast();

  const { data: mailboxData } = useMailboxes({ page_size: 100 });
  const [selectedMailboxId, setSelectedMailboxId] = useState("");
  const { data: aliases, isLoading } = useAliases(
    selectedMailboxId || undefined,
  );

  const createAlias = useCreateAlias();
  const deleteAlias = useDeleteAlias();

  const { isOpen, onOpen, onClose } = useDisclosure();
  const [newAliasAddress, setNewAliasAddress] = useState("");

  // Resolve
  const [resolveInput, setResolveInput] = useState("");
  const [resolveQuery, setResolveQuery] = useState("");
  const { data: resolveResult, isFetching: resolving } =
    useResolveAlias(resolveQuery);

  const handleCreate = () => {
    if (!selectedMailboxId) return;
    createAlias.mutate(
      { mailboxId: selectedMailboxId, address: newAliasAddress },
      {
        onSuccess: () => {
          toast({
            title: t("aliases.created"),
            status: "success",
            duration: 3000,
          });
          setNewAliasAddress("");
          onClose();
        },
        onError: () => {
          toast({ title: t("common.error"), status: "error", duration: 3000 });
        },
      },
    );
  };

  const handleDelete = (aliasId: string) => {
    if (!selectedMailboxId) return;
    deleteAlias.mutate(
      { mailboxId: selectedMailboxId, aliasId },
      {
        onSuccess: () => {
          toast({
            title: t("aliases.deleted"),
            status: "success",
            duration: 3000,
          });
        },
      },
    );
  };

  const handleResolve = () => {
    setResolveQuery(resolveInput);
  };

  return (
    <Box>
      <Heading size="lg" mb={6}>
        {t("aliases.title")}
      </Heading>

      {/* Address Resolution */}
      <Box bg="white" p={6} borderRadius="lg" boxShadow="sm" mb={6}>
        <Heading size="sm" mb={3}>
          {t("aliases.resolve")}
        </Heading>
        <HStack>
          <Input
            placeholder={t("aliases.resolvePlaceholder")}
            value={resolveInput}
            onChange={(e) => setResolveInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleResolve()}
            maxW="400px"
          />
          <Button
            onClick={handleResolve}
            isLoading={resolving}
            colorScheme="brand"
            variant="outline"
          >
            {t("aliases.resolveBtn")}
          </Button>
        </HStack>
        {resolveResult && (
          <Box mt={3} p={3} bg="green.50" borderRadius="md">
            <Text fontSize="sm">
              <Code>{resolveResult.alias_address}</Code> →{" "}
              <Code>{resolveResult.resolved_mailbox}</Code>
            </Text>
          </Box>
        )}
        {resolveQuery && !resolving && !resolveResult && (
          <Box mt={3} p={3} bg="red.50" borderRadius="md">
            <Text fontSize="sm" color="red.600">
              {t("aliases.notFound")}
            </Text>
          </Box>
        )}
      </Box>

      <Divider mb={6} />

      {/* Mailbox selector */}
      <HStack mb={4} justify="space-between">
        <Select
          placeholder={t("aliases.selectMailbox")}
          value={selectedMailboxId}
          onChange={(e) => setSelectedMailboxId(e.target.value)}
          maxW="400px"
          bg="white"
        >
          {mailboxData?.items.map((mb) => (
            <option key={mb.id} value={mb.id}>
              {mb.address}
            </option>
          ))}
        </Select>
        {selectedMailboxId && (
          <Button colorScheme="brand" onClick={onOpen}>
            {t("aliases.create")}
          </Button>
        )}
      </HStack>

      {/* Alias list */}
      {!selectedMailboxId ? (
        <Box bg="white" p={8} borderRadius="lg" textAlign="center">
          <Text color="gray.500">{t("aliases.selectMailboxHint")}</Text>
        </Box>
      ) : isLoading ? (
        <Center py={10}>
          <Spinner size="xl" />
        </Center>
      ) : (
        <Box bg="white" borderRadius="lg" boxShadow="sm" overflowX="auto">
          <Table>
            <Thead>
              <Tr>
                <Th>{t("aliases.address")}</Th>
                <Th>{t("aliases.targetMailbox")}</Th>
                <Th>{t("aliases.status")}</Th>
                <Th>{t("aliases.createdAt")}</Th>
                <Th>{t("aliases.actions")}</Th>
              </Tr>
            </Thead>
            <Tbody>
              {aliases?.length === 0 && (
                <Tr>
                  <Td colSpan={5} textAlign="center" color="gray.500">
                    {t("aliases.noAliases")}
                  </Td>
                </Tr>
              )}
              {aliases?.map((alias) => (
                <Tr key={alias.id}>
                  <Td fontWeight="medium">{alias.address}</Td>
                  <Td>{alias.mailbox_address}</Td>
                  <Td>
                    <Badge colorScheme={alias.is_active ? "green" : "gray"}>
                      {alias.is_active
                        ? t("aliases.active")
                        : t("aliases.inactive")}
                    </Badge>
                  </Td>
                  <Td>
                    {new Date(alias.created_at).toLocaleDateString()}
                  </Td>
                  <Td>
                    <Button
                      size="xs"
                      colorScheme="red"
                      variant="outline"
                      onClick={() => handleDelete(alias.id)}
                      isLoading={deleteAlias.isPending}
                    >
                      {t("common.delete")}
                    </Button>
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        </Box>
      )}

      {/* Create Alias Modal */}
      <Modal isOpen={isOpen} onClose={onClose} isCentered>
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>{t("aliases.create")}</ModalHeader>
          <ModalBody>
            <FormControl isRequired>
              <FormLabel>{t("aliases.address")}</FormLabel>
              <Input
                value={newAliasAddress}
                onChange={(e) => setNewAliasAddress(e.target.value)}
                placeholder="alias@example.com"
              />
            </FormControl>
          </ModalBody>
          <ModalFooter>
            <Button mr={3} onClick={onClose}>
              {t("common.cancel")}
            </Button>
            <Button
              colorScheme="brand"
              onClick={handleCreate}
              isLoading={createAlias.isPending}
              isDisabled={!newAliasAddress}
            >
              {t("common.create")}
            </Button>
          </ModalFooter>
        </ModalContent>
      </Modal>
    </Box>
  );
}
