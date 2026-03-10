import {
  Badge,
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
import { useMailboxSent } from "@/api/hooks/usePortal";
import { semanticTokens } from "@/styles/themes.css";

export default function MailboxSent(): JSX.Element {
  const { t } = useTranslation();
  const { id } = useParams<{ id: string }>();
  const { data, isLoading } = useMailboxSent(id ?? "");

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
        {t("portalHistory.sent")}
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
                <Th fontSize="xs">{t("portalHistory.to")}</Th>
                <Th fontSize="xs">{t("portalHistory.subject")}</Th>
                <Th fontSize="xs">{t("portalHistory.date")}</Th>
                <Th fontSize="xs">{t("portalHistory.status")}</Th>
              </Tr>
            </Thead>
            <Tbody>
              {items.map((entry) => (
                <Tr key={entry.id}>
                  <Td fontSize="sm">{entry.to}</Td>
                  <Td fontSize="sm">{entry.subject}</Td>
                  <Td fontSize="sm">{entry.date}</Td>
                  <Td>
                    <Badge
                      fontSize="xs"
                      colorScheme={entry.delivery_status === "sent" ? "green" : "orange"}
                    >
                      {entry.delivery_status ?? "—"}
                    </Badge>
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        </Box>
      )}
    </Box>
  );
}
