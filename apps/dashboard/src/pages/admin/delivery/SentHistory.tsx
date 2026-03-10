import {
  Alert,
  AlertIcon,
  Badge,
  Box,
  Button,
  Center,
  Heading,
  HStack,
  Input,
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
import { useQueueMessages } from "@/api/hooks/useQueue";

function statusColor(status: string): string {
  switch (status) {
    case "sent":
      return "green";
    case "sending":
      return "blue";
    case "pending":
      return "yellow";
    case "deferred":
      return "orange";
    case "failed":
      return "red";
    default:
      return "gray";
  }
}

function formatDate(dateStr: string): string {
  const d = new Date(dateStr);
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export default function SentHistory() {
  const { t } = useTranslation();
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState("sent");
  const [search, setSearch] = useState("");

  const { data, isLoading, isError } = useQueueMessages({
    page,
    page_size: 25,
    status: statusFilter || undefined,
  });

  const filtered = data?.items.filter(
    (msg) =>
      !search ||
      msg.sender.toLowerCase().includes(search.toLowerCase()) ||
      msg.recipient.toLowerCase().includes(search.toLowerCase()) ||
      msg.subject.toLowerCase().includes(search.toLowerCase()),
  );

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
      <Heading size="lg" mb={3}>
        {t("admin.delivery.sentHistory")}
      </Heading>

      <HStack mb={3} spacing={3}>
        <Input
          placeholder={t("admin.delivery.searchPlaceholder")}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          maxW="250px"
          bg="white"
        />
        <Select
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          maxW="150px"
          bg="white"
        >
          <option value="sent">{t("queue.sent")}</option>
          <option value="sending">{t("queue.sending")}</option>
          <option value="">{t("queue.allStatuses")}</option>
        </Select>
      </HStack>

      <Box bg="white" borderRadius="md" boxShadow="sm" overflowX="auto">
        <Table>
          <Thead>
            <Tr>
              <Th>{t("queue.sender")}</Th>
              <Th>{t("queue.recipient")}</Th>
              <Th>{t("queue.subject")}</Th>
              <Th>{t("queue.status")}</Th>
              <Th>{t("queue.createdAt")}</Th>
              <Th>{t("admin.delivery.deliveredAt")}</Th>
            </Tr>
          </Thead>
          <Tbody>
            {filtered?.length === 0 && (
              <Tr>
                <Td colSpan={6}>
                  <Text fontSize="sm" color="gray.500" textAlign="center" py={4}>
                    {t("queue.noMessages")}
                  </Text>
                </Td>
              </Tr>
            )}
            {filtered?.map((msg) => (
              <Tr key={msg.id}>
                <Td fontSize="xs" maxW="180px" isTruncated title={msg.sender}>
                  {msg.sender}
                </Td>
                <Td fontSize="xs" maxW="180px" isTruncated title={msg.recipient}>
                  {msg.recipient}
                </Td>
                <Td fontSize="xs" maxW="200px" isTruncated title={msg.subject}>
                  {msg.subject}
                </Td>
                <Td>
                  <Badge colorScheme={statusColor(msg.status)} fontSize="2xs">
                    {t(`queue.${msg.status}`)}
                  </Badge>
                </Td>
                <Td fontSize="xs" color="gray.600" whiteSpace="nowrap">
                  {formatDate(msg.created_at)}
                </Td>
                <Td fontSize="xs" color="gray.600" whiteSpace="nowrap">
                  {formatDate(msg.updated_at)}
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </Box>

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
    </Box>
  );
}
