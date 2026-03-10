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
  Spinner,
  Table,
  Tbody,
  Td,
  Th,
  Thead,
  Tr,
  useClipboard,
  VStack,
} from "@chakra-ui/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useApiKeys, useCreateApiKey, useRevokeApiKey } from "@/api/hooks/useApiKeys";
import { semanticTokens } from "@/styles/themes.css";

export default function PortalApiKeys(): JSX.Element {
  const { t } = useTranslation();
  const { data: apiKeys, isLoading } = useApiKeys();
  const createKey = useCreateApiKey();
  const revokeKey = useRevokeApiKey();

  const [keyName, setKeyName] = useState("");
  const [smtpChecked, setSmtpChecked] = useState(true);
  const [imapChecked, setImapChecked] = useState(true);
  const [rawKey, setRawKey] = useState<string | null>(null);
  const { hasCopied, onCopy } = useClipboard(rawKey ?? "");

  function handleCreate(): void {
    const protocols: Array<string> = [];
    if (smtpChecked) protocols.push("smtp");
    if (imapChecked) protocols.push("imap");

    createKey.mutate(
      { name: keyName, allowed_protocols: protocols, expires_at: null },
      {
        onSuccess: (data) => {
          setRawKey(data.key);
          setKeyName("");
        },
      },
    );
  }

  if (isLoading) {
    return (
      <Center py={10}>
        <Spinner />
      </Center>
    );
  }

  return (
    <Box>
      <Heading size="md" mb={4}>
        {t("portalNav.apiKeys")}
      </Heading>

      {rawKey !== null && (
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

      <Box
        bg={semanticTokens.color.bg.surface}
        p={4}
        borderRadius="md"
        borderWidth="1px"
        borderColor={semanticTokens.color.border.subtle}
        mb={4}
      >
        <VStack spacing={3} align="stretch">
          <FormControl>
            <FormLabel fontSize="sm">{t("profile.keyName")}</FormLabel>
            <Input size="sm" value={keyName} onChange={(e) => setKeyName(e.target.value)} />
          </FormControl>
          <HStack>
            <Checkbox isChecked={smtpChecked} onChange={(e) => setSmtpChecked(e.target.checked)}>
              SMTP
            </Checkbox>
            <Checkbox isChecked={imapChecked} onChange={(e) => setImapChecked(e.target.checked)}>
              IMAP
            </Checkbox>
          </HStack>
          <Button
            size="sm"
            colorScheme="brand"
            onClick={handleCreate}
            isDisabled={keyName.length === 0}
          >
            {t("profile.createKey")}
          </Button>
        </VStack>
      </Box>

      <Box
        bg={semanticTokens.color.bg.surface}
        borderRadius="md"
        borderWidth="1px"
        borderColor={semanticTokens.color.border.subtle}
        overflowX="auto"
      >
        <Table size="sm">
          <Thead>
            <Tr>
              <Th fontSize="xs">{t("profile.keyName")}</Th>
              <Th fontSize="xs">{t("profile.keyPrefix")}</Th>
              <Th fontSize="xs">{t("profile.protocols")}</Th>
              <Th fontSize="xs">{t("profile.lastUsed")}</Th>
              <Th fontSize="xs">{t("dashboard.status")}</Th>
              <Th />
            </Tr>
          </Thead>
          <Tbody>
            {(apiKeys ?? []).map((key) => (
              <Tr key={key.id}>
                <Td fontSize="sm">{key.name}</Td>
                <Td>
                  <Code fontSize="xs">{key.key_prefix}</Code>
                </Td>
                <Td fontSize="sm">{key.allowed_protocols.join(", ").toUpperCase()}</Td>
                <Td fontSize="sm">
                  {key.last_used_at !== null && key.last_used_at !== undefined
                    ? new Date(key.last_used_at).toLocaleDateString()
                    : t("profile.never")}
                </Td>
                <Td>
                  <Badge fontSize="xs" colorScheme={key.is_active ? "green" : "gray"}>
                    {key.is_active ? t("profile.active") : t("profile.inactive")}
                  </Badge>
                </Td>
                <Td>
                  {key.is_active && (
                    <Button
                      size="xs"
                      colorScheme="red"
                      variant="outline"
                      onClick={() => revokeKey.mutate(key.id)}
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
    </Box>
  );
}
