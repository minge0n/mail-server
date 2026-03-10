import {
  Badge,
  Box,
  Center,
  Heading,
  HStack,
  Select,
  Spinner,
  Table,
  Tbody,
  Td,
  Text,
  Th,
  Thead,
  Tr,
} from "@chakra-ui/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useMailboxDeliveryLog, useMyMailboxes } from "@/api/hooks/usePortal";
import { semanticTokens } from "@/styles/themes.css";

const STATUS_COLORS: Record<string, string> = {
  sent: "green",
  deferred: "orange",
  failed: "red",
  bounced: "red",
};

export default function DeliveryStatus(): JSX.Element {
  const { t } = useTranslation();
  const { data: mailboxes, isLoading: mbLoading } = useMyMailboxes();
  const [selectedId, setSelectedId] = useState("");

  const deliverable = (mailboxes ?? []).filter((mb) => mb.capabilities.can_view_delivery_log);

  const effectiveId =
    selectedId.length > 0 ? selectedId : deliverable.length > 0 ? deliverable[0].id : "";
  const { data: log, isLoading: logLoading } = useMailboxDeliveryLog(effectiveId);

  if (mbLoading) {
    return (
      <Center py={10}>
        <Spinner />
      </Center>
    );
  }

  if (deliverable.length === 0) {
    return (
      <Box>
        <Heading size="md" mb={4}>
          {t("portalNav.deliveryStatus")}
        </Heading>
        <Text color={semanticTokens.color.text.muted}>{t("portalDelivery.noAccess")}</Text>
      </Box>
    );
  }

  const items = log !== undefined ? log.items : [];

  return (
    <Box>
      <HStack mb={4} justify="space-between">
        <Heading size="md">{t("portalNav.deliveryStatus")}</Heading>
        <Select
          size="sm"
          w="260px"
          value={effectiveId}
          onChange={(e) => setSelectedId(e.target.value)}
        >
          {deliverable.map((mb) => (
            <option key={mb.id} value={mb.id}>
              {mb.address}
            </option>
          ))}
        </Select>
      </HStack>

      {logLoading ? (
        <Center py={6}>
          <Spinner />
        </Center>
      ) : items.length === 0 ? (
        <Text color={semanticTokens.color.text.muted}>{t("portalDelivery.empty")}</Text>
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
                <Th fontSize="xs">{t("portalDelivery.recipient")}</Th>
                <Th fontSize="xs">{t("portalHistory.status")}</Th>
                <Th fontSize="xs">{t("portalDelivery.error")}</Th>
                <Th fontSize="xs">{t("portalDelivery.retries")}</Th>
                <Th fontSize="xs">{t("portalHistory.date")}</Th>
              </Tr>
            </Thead>
            <Tbody>
              {items.map((entry) => (
                <Tr key={entry.id}>
                  <Td fontSize="sm">{entry.recipient}</Td>
                  <Td>
                    <Badge fontSize="xs" colorScheme={STATUS_COLORS[entry.status] ?? "gray"}>
                      {entry.status}
                    </Badge>
                  </Td>
                  <Td fontSize="xs" maxW="200px" isTruncated>
                    {entry.error_message ?? "—"}
                  </Td>
                  <Td fontSize="sm">{entry.retry_count}</Td>
                  <Td fontSize="sm">{entry.created_at}</Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        </Box>
      )}
    </Box>
  );
}
