import {
  Alert,
  AlertIcon,
  Badge,
  Box,
  Button,
  Center,
  Code,
  Heading,
  HStack,
  Input,
  Spinner,
  Table,
  Tbody,
  Td,
  Text,
  Th,
  Thead,
  Tooltip,
  Tr,
  useToast,
} from "@chakra-ui/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useDeleteMessage, useQueueMessages, useRetryMessage } from "@/api/hooks/useQueue";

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

export default function FailureLog() {
  const { t } = useTranslation();
  const toast = useToast();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");

  const { data, isLoading, isError } = useQueueMessages({
    page,
    page_size: 25,
    status: "failed",
  });

  const retryMessage = useRetryMessage();
  const deleteMessage = useDeleteMessage();

  const filtered = data?.items.filter(
    (msg) =>
      !search ||
      msg.sender.toLowerCase().includes(search.toLowerCase()) ||
      msg.recipient.toLowerCase().includes(search.toLowerCase()) ||
      msg.subject.toLowerCase().includes(search.toLowerCase()) ||
      (msg.error_message ?? "").toLowerCase().includes(search.toLowerCase()),
  );

  const handleRetry = (id: string) => {
    retryMessage.mutate(id, {
      onSuccess: () => {
        toast({ title: t("queue.retrySuccess"), status: "success", duration: 3000 });
      },
      onError: () => {
        toast({ title: t("common.error"), status: "error", duration: 3000 });
      },
    });
  };

  const handleDelete = (id: string) => {
    deleteMessage.mutate(id, {
      onSuccess: () => {
        toast({ title: t("queue.deleteSuccess"), status: "success", duration: 3000 });
      },
    });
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
      <Heading size="lg" mb={3}>
        {t("admin.delivery.failureLog")}
      </Heading>

      <Box mb={3}>
        <Input
          placeholder={t("admin.delivery.searchPlaceholder")}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          maxW="300px"
          bg="white"
        />
      </Box>

      <Box bg="white" borderRadius="md" boxShadow="sm" overflowX="auto">
        <Table>
          <Thead>
            <Tr>
              <Th>{t("queue.sender")}</Th>
              <Th>{t("queue.recipient")}</Th>
              <Th>{t("queue.subject")}</Th>
              <Th>{t("queue.retries")}</Th>
              <Th>{t("admin.delivery.errorMessage")}</Th>
              <Th>{t("queue.createdAt")}</Th>
              <Th>{t("queue.actions")}</Th>
            </Tr>
          </Thead>
          <Tbody>
            {filtered?.length === 0 && (
              <Tr>
                <Td colSpan={7}>
                  <Text fontSize="sm" color="gray.500" textAlign="center" py={4}>
                    {t("admin.delivery.noFailures")}
                  </Text>
                </Td>
              </Tr>
            )}
            {filtered?.map((msg) => (
              <Tr key={msg.id}>
                <Td fontSize="xs" maxW="160px" isTruncated title={msg.sender}>
                  {msg.sender}
                </Td>
                <Td fontSize="xs" maxW="160px" isTruncated title={msg.recipient}>
                  {msg.recipient}
                </Td>
                <Td fontSize="xs" maxW="180px" isTruncated title={msg.subject}>
                  {msg.subject}
                </Td>
                <Td>
                  <Badge colorScheme="red" fontSize="2xs">
                    {msg.retry_count}
                  </Badge>
                </Td>
                <Td maxW="220px">
                  <Tooltip label={msg.error_message ?? ""} placement="top">
                    <Code fontSize="2xs" color="red.600" isTruncated display="block" maxW="220px">
                      {msg.error_message ?? "---"}
                    </Code>
                  </Tooltip>
                </Td>
                <Td fontSize="xs" color="gray.600" whiteSpace="nowrap">
                  {formatDate(msg.created_at)}
                </Td>
                <Td>
                  <HStack spacing={1}>
                    <Button
                      variant="dense"
                      colorScheme="blue"
                      onClick={() => handleRetry(msg.id)}
                      isLoading={retryMessage.isPending}
                    >
                      {t("queue.retry")}
                    </Button>
                    <Button
                      variant="dense"
                      colorScheme="red"
                      onClick={() => handleDelete(msg.id)}
                      isLoading={deleteMessage.isPending}
                    >
                      {t("common.delete")}
                    </Button>
                  </HStack>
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
