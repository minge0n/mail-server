import {
  Alert,
  AlertDescription,
  AlertIcon,
  Badge,
  Box,
  Button,
  Center,
  Checkbox,
  Code,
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
  Table,
  Tbody,
  Td,
  Text,
  Th,
  Thead,
  Tr,
  useClipboard,
  useDisclosure,
  useToast,
  VStack,
} from "@chakra-ui/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useApiKeys, useCreateApiKey, useRevokeApiKey } from "@/api/hooks/useApiKeys";

export default function ApiKeys() {
  const { t } = useTranslation();
  const _toast = useToast();
  const { data: apiKeys, isLoading } = useApiKeys();
  const createKey = useCreateApiKey();
  const revokeKey = useRevokeApiKey();

  const [keyName, setKeyName] = useState("");
  const [smtpChecked, setSmtpChecked] = useState(true);
  const [imapChecked, setImapChecked] = useState(true);
  const [expiresAt, setExpiresAt] = useState("");
  const [rawKey, setRawKey] = useState<string | null>(null);
  const { hasCopied, onCopy } = useClipboard(rawKey ?? "");

  const { isOpen, onOpen, onClose } = useDisclosure();
  const [revokeTargetId, setRevokeTargetId] = useState<string | null>(null);

  const handleCreate = () => {
    const protocols: string[] = [];
    if (smtpChecked) protocols.push("smtp");
    if (imapChecked) protocols.push("imap");

    createKey.mutate(
      {
        name: keyName,
        allowed_protocols: protocols,
        expires_at: expiresAt || null,
      },
      {
        onSuccess: (data) => {
          setRawKey(data.key);
          setKeyName("");
          setExpiresAt("");
        },
      },
    );
  };

  const confirmRevoke = (id: string) => {
    setRevokeTargetId(id);
    onOpen();
  };

  const handleRevoke = () => {
    if (revokeTargetId) {
      revokeKey.mutate(revokeTargetId, {
        onSettled: () => {
          onClose();
          setRevokeTargetId(null);
        },
      });
    }
  };

  if (isLoading) {
    return (
      <Center py={10}>
        <Spinner size="lg" />
      </Center>
    );
  }

  return (
    <Box>
      <Heading size="lg" mb={3}>
        {t("admin.security.apiKeys")}
      </Heading>

      {rawKey && (
        <Alert status="warning" mb={3} borderRadius="md">
          <AlertIcon />
          <Box flex={1}>
            <AlertDescription fontSize="sm">{t("profile.rawKeyWarning")}</AlertDescription>
            <HStack mt={1}>
              <Code p={1} fontSize="xs" wordBreak="break-all">
                {rawKey}
              </Code>
              <Button variant="dense" onClick={onCopy}>
                {hasCopied ? t("profile.copied") : t("profile.copyKey")}
              </Button>
            </HStack>
          </Box>
        </Alert>
      )}

      <Box bg="white" borderRadius="md" boxShadow="sm" overflowX="auto" mb={4}>
        <Table>
          <Thead>
            <Tr>
              <Th>{t("profile.keyName")}</Th>
              <Th>Prefix</Th>
              <Th>{t("profile.protocols")}</Th>
              <Th>{t("profile.lastUsed")}</Th>
              <Th>{t("dashboard.status")}</Th>
              <Th>{t("queue.actions")}</Th>
            </Tr>
          </Thead>
          <Tbody>
            {apiKeys?.map((key) => (
              <Tr key={key.id}>
                <Td fontSize="sm">{key.name}</Td>
                <Td>
                  <Code fontSize="xs">{key.key_prefix}</Code>
                </Td>
                <Td fontSize="xs">{key.allowed_protocols.join(", ").toUpperCase()}</Td>
                <Td fontSize="xs" color="gray.600">
                  {key.last_used_at
                    ? new Date(key.last_used_at).toLocaleDateString()
                    : t("profile.never")}
                </Td>
                <Td>
                  <Badge colorScheme={key.is_active ? "green" : "gray"} fontSize="2xs">
                    {key.is_active ? t("profile.active") : t("profile.inactive")}
                  </Badge>
                </Td>
                <Td>
                  {key.is_active && (
                    <Button variant="dense" colorScheme="red" onClick={() => confirmRevoke(key.id)}>
                      {t("profile.revoke")}
                    </Button>
                  )}
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </Box>

      {/* Create new key */}
      <Box bg="white" p={4} borderRadius="md" boxShadow="sm">
        <Heading size="sm" mb={3}>
          {t("profile.createKey")}
        </Heading>
        <VStack spacing={3} align="stretch" maxW="350px">
          <FormControl>
            <FormLabel>{t("profile.keyName")}</FormLabel>
            <Input
              value={keyName}
              onChange={(e) => setKeyName(e.target.value)}
              placeholder="My API Key"
            />
          </FormControl>
          <FormControl>
            <FormLabel>{t("profile.protocols")}</FormLabel>
            <HStack spacing={4}>
              <Checkbox
                size="sm"
                isChecked={smtpChecked}
                onChange={(e) => setSmtpChecked(e.target.checked)}
              >
                {t("profile.smtp")}
              </Checkbox>
              <Checkbox
                size="sm"
                isChecked={imapChecked}
                onChange={(e) => setImapChecked(e.target.checked)}
              >
                {t("profile.imap")}
              </Checkbox>
            </HStack>
          </FormControl>
          <FormControl>
            <FormLabel>
              {t("profile.expiresAt")} ({t("profile.noExpiry")})
            </FormLabel>
            <Input type="date" value={expiresAt} onChange={(e) => setExpiresAt(e.target.value)} />
          </FormControl>
          <Button
            colorScheme="brand"
            onClick={handleCreate}
            isLoading={createKey.isPending}
            isDisabled={!keyName || (!smtpChecked && !imapChecked)}
            alignSelf="flex-start"
          >
            {t("profile.create")}
          </Button>
        </VStack>
      </Box>

      {/* Revoke confirmation */}
      <Modal isOpen={isOpen} onClose={onClose} isCentered size="sm">
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>{t("profile.revoke")}</ModalHeader>
          <ModalBody>
            <Text fontSize="sm">{t("profile.revokeConfirm")}</Text>
          </ModalBody>
          <ModalFooter>
            <Button mr={2} onClick={onClose}>
              {t("common.cancel")}
            </Button>
            <Button colorScheme="red" onClick={handleRevoke} isLoading={revokeKey.isPending}>
              {t("profile.revoke")}
            </Button>
          </ModalFooter>
        </ModalContent>
      </Modal>
    </Box>
  );
}
