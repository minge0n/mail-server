import {
  Box,
  Center,
  Heading,
  Spinner,
  Table,
  Tbody,
  Td,
  Text,
  Th,
  Thead,
  Tr,
} from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router";
import { useMailboxInbox } from "@/api/hooks/usePortal";
import { semanticTokens } from "@/styles/themes.css";

export default function MailboxInbox(): JSX.Element {
  const { t } = useTranslation();
  const { id } = useParams<{ id: string }>();
  const { data, isLoading } = useMailboxInbox(id ?? "");

  if (isLoading) {
    return (
      <Center py={10}>
        <Spinner />
      </Center>
    );
  }

  const items = data !== undefined ? data.items : [];

  return (
    <Box>
      <Heading size="md" mb={4}>
        {t("portalHistory.inbox")}
      </Heading>
      {items.length === 0 ? (
        <Text color={semanticTokens.color.text.muted}>{t("portalHistory.empty")}</Text>
      ) : (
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
                <Th fontSize="xs">{t("portalHistory.from")}</Th>
                <Th fontSize="xs">{t("portalHistory.subject")}</Th>
                <Th fontSize="xs">{t("portalHistory.date")}</Th>
              </Tr>
            </Thead>
            <Tbody>
              {items.map((entry) => (
                <Tr key={entry.id}>
                  <Td fontSize="sm">{entry.from}</Td>
                  <Td fontSize="sm">{entry.subject}</Td>
                  <Td fontSize="sm">{entry.date}</Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        </Box>
      )}
    </Box>
  );
}
