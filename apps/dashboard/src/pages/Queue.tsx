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
  Select,
  useToast,
  useDisclosure,
  Modal,
  ModalOverlay,
  ModalContent,
  ModalHeader,
  ModalBody,
  ModalFooter,
  SimpleGrid,
  Stat,
  StatLabel,
  StatNumber,
} from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import {
  useQueueStats,
  useQueueMessages,
  useRetryMessage,
  useDeleteMessage,
  useFlushQueue,
} from "@/api/hooks/useQueue";

const statusColorMap: Record<string, string> = {
  pending: "yellow",
  sending: "blue",
  deferred: "orange",
  failed: "red",
  sent: "green",
};

export default function Queue() {
  const { t } = useTranslation();
  const toast = useToast();

  const { data: stats, isLoading: statsLoading } = useQueueStats();
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState("");
  const { data: messages, isLoading: messagesLoading } = useQueueMessages({
    page,
    page_size: 20,
    status: statusFilter || undefined,
  });

  const retryMessage = useRetryMessage();
  const deleteMessage = useDeleteMessage();
  const flushQueue = useFlushQueue();

  const {
    isOpen: isFlushOpen,
    onOpen: onFlushOpen,
    onClose: onFlushClose,
  } = useDisclosure();

  const handleRetry = (id: string) => {
    retryMessage.mutate(id, {
      onSuccess: () => {
        toast({
          title: t("queue.retrySuccess"),
          status: "success",
          duration: 3000,
        });
      },
      onError: () => {
        toast({ title: t("common.error"), status: "error", duration: 3000 });
      },
    });
  };

  const handleDelete = (id: string) => {
    deleteMessage.mutate(id, {
      onSuccess: () => {
        toast({
          title: t("queue.deleteSuccess"),
          status: "success",
          duration: 3000,
        });
      },
    });
  };

  const handleFlush = () => {
    flushQueue.mutate(undefined, {
      onSuccess: () => {
        toast({
          title: t("queue.flushSuccess"),
          status: "success",
          duration: 3000,
        });
        onFlushClose();
      },
      onError: () => {
        toast({ title: t("common.error"), status: "error", duration: 3000 });
      },
    });
  };

  return (
    <Box>
      <HStack justify="space-between" mb={6}>
        <Heading size="lg">{t("queue.title")}</Heading>
        <Button colorScheme="orange" variant="outline" onClick={onFlushOpen}>
          {t("queue.flushDeferred")}
        </Button>
      </HStack>

      {/* Stats Cards */}
      {statsLoading ? (
        <Center py={6}>
          <Spinner />
        </Center>
      ) : stats ? (
        <SimpleGrid columns={{ base: 2, md: 5 }} spacing={4} mb={6}>
          {(
            Object.entries(stats) as Array<[string, number]>
          ).map(([key, value]) => (
            <Box
              key={key}
              bg="white"
              p={4}
              borderRadius="lg"
              boxShadow="sm"
              borderWidth="1px"
            >
              <Stat>
                <StatLabel textTransform="capitalize">
                  {t(`queue.${key}`)}
                </StatLabel>
                <StatNumber>
                  <Badge
                    colorScheme={statusColorMap[key] ?? "gray"}
                    fontSize="xl"
                    px={3}
                    py={1}
                  >
                    {value}
                  </Badge>
                </StatNumber>
              </Stat>
            </Box>
          ))}
        </SimpleGrid>
      ) : null}

      {/* Filters */}
      <HStack mb={4}>
        <Select
          placeholder={t("queue.allStatuses")}
          value={statusFilter}
          onChange={(e) => {
            setStatusFilter(e.target.value);
            setPage(1);
          }}
          maxW="200px"
          bg="white"
        >
          <option value="pending">{t("queue.pending")}</option>
          <option value="sending">{t("queue.sending")}</option>
          <option value="deferred">{t("queue.deferred")}</option>
          <option value="failed">{t("queue.failed")}</option>
          <option value="sent">{t("queue.sent")}</option>
        </Select>
      </HStack>

      {/* Messages Table */}
      {messagesLoading ? (
        <Center py={10}>
          <Spinner size="xl" />
        </Center>
      ) : (
        <Box bg="white" borderRadius="lg" boxShadow="sm" overflowX="auto">
          <Table>
            <Thead>
              <Tr>
                <Th>{t("queue.sender")}</Th>
                <Th>{t("queue.recipient")}</Th>
                <Th>{t("queue.subject")}</Th>
                <Th>{t("queue.status")}</Th>
                <Th>{t("queue.retries")}</Th>
                <Th>{t("queue.createdAt")}</Th>
                <Th>{t("queue.actions")}</Th>
              </Tr>
            </Thead>
            <Tbody>
              {messages?.items.length === 0 && (
                <Tr>
                  <Td colSpan={7} textAlign="center" color="gray.500">
                    {t("queue.noMessages")}
                  </Td>
                </Tr>
              )}
              {messages?.items.map((msg) => (
                <Tr key={msg.id}>
                  <Td fontSize="sm">{msg.sender}</Td>
                  <Td fontSize="sm">{msg.recipient}</Td>
                  <Td fontSize="sm" maxW="200px" isTruncated>
                    {msg.subject}
                  </Td>
                  <Td>
                    <Badge colorScheme={statusColorMap[msg.status] ?? "gray"}>
                      {t(`queue.${msg.status}`)}
                    </Badge>
                  </Td>
                  <Td>{msg.retry_count}</Td>
                  <Td fontSize="sm">
                    {new Date(msg.created_at).toLocaleString()}
                  </Td>
                  <Td>
                    <HStack spacing={1}>
                      {(msg.status === "deferred" ||
                        msg.status === "failed") && (
                        <Button
                          size="xs"
                          colorScheme="blue"
                          variant="outline"
                          onClick={() => handleRetry(msg.id)}
                          isLoading={retryMessage.isPending}
                        >
                          {t("queue.retry")}
                        </Button>
                      )}
                      {msg.status !== "sent" && (
                        <Button
                          size="xs"
                          colorScheme="red"
                          variant="outline"
                          onClick={() => handleDelete(msg.id)}
                          isLoading={deleteMessage.isPending}
                        >
                          {t("common.delete")}
                        </Button>
                      )}
                    </HStack>
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        </Box>
      )}

      {/* Pagination */}
      {messages && messages.total_pages > 1 && (
        <HStack justify="center" mt={4} spacing={2}>
          <Button
            size="sm"
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            isDisabled={page <= 1}
          >
            {t("common.prev")}
          </Button>
          <Text fontSize="sm">
            {page} / {messages.total_pages}
          </Text>
          <Button
            size="sm"
            onClick={() =>
              setPage((p) => Math.min(messages.total_pages, p + 1))
            }
            isDisabled={page >= messages.total_pages}
          >
            {t("common.next")}
          </Button>
        </HStack>
      )}

      {/* Flush Confirmation */}
      <Modal isOpen={isFlushOpen} onClose={onFlushClose} isCentered>
        <ModalOverlay />
        <ModalContent>
          <ModalHeader>{t("queue.flushDeferred")}</ModalHeader>
          <ModalBody>
            <Text>{t("queue.flushConfirm")}</Text>
          </ModalBody>
          <ModalFooter>
            <Button mr={3} onClick={onFlushClose}>
              {t("common.cancel")}
            </Button>
            <Button
              colorScheme="orange"
              onClick={handleFlush}
              isLoading={flushQueue.isPending}
            >
              {t("queue.flushDeferred")}
            </Button>
          </ModalFooter>
        </ModalContent>
      </Modal>
    </Box>
  );
}
