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
  Table,
  Tbody,
  Td,
  Text,
  Th,
  Thead,
  Tr,
  useClipboard,
  useDisclosure,
  VStack,
} from "@chakra-ui/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useLoaderData } from "react-router";
import { useApiKeys, useCreateApiKey, useRevokeApiKey } from "@/api/hooks/useApiKeys";
import type { CurrentUser } from "@/api/hooks/useAuth";
import { semanticTokens } from "@/styles/themes.css";

export default function Profile() {
  const { t } = useTranslation();
  const { user } = useLoaderData() as { user: CurrentUser };
  const { data: apiKeys, isLoading: keysLoading } = useApiKeys();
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

  if (keysLoading) {
    return (
      <Center py={10}>
        <Spinner size="xl" />
      </Center>
    );
  }

  return (
    <Box>
      <Heading size="lg" mb={6}>
        {t("profile.title")}
      </Heading>

      <VStack spacing={8} align="stretch">
        {/* User Info */}
        <Box
          bg={semanticTokens.color.bg.surface}
          p={6}
          borderRadius="lg"
          boxShadow="sm"
          borderWidth="1px"
          borderColor={semanticTokens.color.border.subtle}
        >
          <VStack align="start" spacing={3}>
            <HStack>
              <Text fontWeight="semibold">{t("profile.email")}:</Text>
              <Text>{user?.email}</Text>
            </HStack>
            <HStack>
              <Text fontWeight="semibold">{t("profile.roles")}:</Text>
              <HStack spacing={2}>
                {user?.roles.map((role) => (
                  <Badge key={role} colorScheme="blue">
                    {role}
                  </Badge>
                ))}
              </HStack>
            </HStack>
          </VStack>
        </Box>

        <Divider />

        {/* API Keys */}
        <Box
          bg={semanticTokens.color.bg.surface}
          p={6}
          borderRadius="lg"
          boxShadow="sm"
          borderWidth="1px"
          borderColor={semanticTokens.color.border.subtle}
        >
          <Heading size="md" mb={4}>
            {t("profile.apiKeys")}
          </Heading>

          {/* Raw key display */}
          {rawKey && (
            <Alert status="warning" mb={4} borderRadius="md">
              <AlertIcon />
              <Box flex={1}>
                <AlertDescription>{t("profile.rawKeyWarning")}</AlertDescription>
                <HStack mt={2}>
                  <Code p={2} fontSize="sm" wordBreak="break-all">
                    {rawKey}
                  </Code>
                  <Button size="sm" onClick={onCopy}>
                    {hasCopied ? t("profile.copied") : t("profile.copyKey")}
                  </Button>
                </HStack>
              </Box>
            </Alert>
          )}

          {/* Key list */}
          <Box overflowX="auto" mb={6}>
            <Table size="sm">
              <Thead>
                <Tr>
                  <Th>{t("profile.keyName")}</Th>
                  <Th>Prefix</Th>
                  <Th>{t("profile.protocols")}</Th>
                  <Th>{t("profile.lastUsed")}</Th>
                  <Th>{t("dashboard.status")}</Th>
                  <Th />
                </Tr>
              </Thead>
              <Tbody>
                {apiKeys?.map((key) => (
                  <Tr key={key.id}>
                    <Td>{key.name}</Td>
                    <Td>
                      <Code>{key.key_prefix}</Code>
                    </Td>
                    <Td>{key.allowed_protocols.join(", ").toUpperCase()}</Td>
                    <Td>
                      {key.last_used_at
                        ? new Date(key.last_used_at).toLocaleDateString()
                        : t("profile.never")}
                    </Td>
                    <Td>
                      <Badge colorScheme={key.is_active ? "green" : "gray"}>
                        {key.is_active ? t("profile.active") : t("profile.inactive")}
                      </Badge>
                    </Td>
                    <Td>
                      {key.is_active && (
                        <Button
                          size="xs"
                          colorScheme="red"
                          variant="outline"
                          onClick={() => confirmRevoke(key.id)}
                        >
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
          <Heading size="sm" mb={3}>
            {t("profile.createKey")}
          </Heading>
          <VStack spacing={3} align="stretch" maxW="400px">
            <FormControl>
              <FormLabel>{t("profile.keyName")}</FormLabel>
              <Input
                value={keyName}
                onChange={(e) => setKeyName(e.target.value)}
                placeholder="Thunderbird laptop"
              />
            </FormControl>
            <FormControl>
              <FormLabel>{t("profile.protocols")}</FormLabel>
              <HStack spacing={4}>
                <Checkbox
                  isChecked={smtpChecked}
                  onChange={(e) => setSmtpChecked(e.target.checked)}
                >
                  {t("profile.smtp")}
                </Checkbox>
                <Checkbox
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
      </VStack>

      {/* Revoke confirmation modal */}
      <Modal isOpen={isOpen} onClose={onClose} isCentered>
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>{t("profile.revoke")}</ModalHeader>
          <ModalBody>{t("profile.revokeConfirm")}</ModalBody>
          <ModalFooter>
            <Button mr={3} onClick={onClose}>
              Cancel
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
