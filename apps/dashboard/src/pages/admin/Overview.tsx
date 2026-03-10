import {
  Badge,
  Box,
  Center,
  Heading,
  SimpleGrid,
  Spinner,
  Stat,
  StatLabel,
  StatNumber,
  Table,
  Tbody,
  Td,
  Text,
  Th,
  Thead,
  Tr,
} from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import { useDomains } from "@/api/hooks/useDomains";
import { useHealthDetail } from "@/api/hooks/useHealth";
import { useMailboxes } from "@/api/hooks/useMailboxes";
import { useQueueStats } from "@/api/hooks/useQueue";
import { semanticTokens } from "@/styles/themes.css";

function MetricCard({
  label,
  value,
  color,
}: {
  label: string;
  value: string | number;
  color?: string;
}): JSX.Element {
  return (
    <Box
      p={3}
      bg={semanticTokens.color.bg.surface}
      borderRadius="md"
      borderWidth="1px"
      borderColor={semanticTokens.color.border.subtle}
    >
      <Stat>
        <StatLabel fontSize="xs" color={semanticTokens.color.text.muted}>
          {label}
        </StatLabel>
        <StatNumber fontSize="lg" color={color}>
          {value}
        </StatNumber>
      </Stat>
    </Box>
  );
}

export default function Overview(): JSX.Element {
  const { t } = useTranslation();
  const { data: health, isLoading: healthLoading } = useHealthDetail();
  const { data: queueStats, isLoading: queueLoading } = useQueueStats();
  const { data: domains } = useDomains();
  const { data: _mailboxes } = useMailboxes({ page: 1, page_size: 1 });

  if (healthLoading || queueLoading) {
    return (
      <Center py={10}>
        <Spinner />
      </Center>
    );
  }

  const allUp =
    health !== undefined &&
    health.postgres.status === "up" &&
    health.redis.status === "up" &&
    health.kafka.status === "up";

  const verifiedDomains = domains !== undefined ? domains.filter((d) => d.mx_verified).length : 0;
  const totalDomains = domains !== undefined ? domains.length : 0;

  return (
    <Box>
      <Heading size="md" mb={4}>
        {t("adminNav.overview")}
      </Heading>

      <SimpleGrid columns={{ base: 2, md: 3, lg: 6 }} spacing={3} mb={6}>
        <MetricCard
          label={t("queue.pending")}
          value={queueStats !== undefined ? queueStats.pending : 0}
        />
        <MetricCard
          label={t("queue.sending")}
          value={queueStats !== undefined ? queueStats.sending : 0}
        />
        <MetricCard
          label={t("queue.deferred")}
          value={queueStats !== undefined ? queueStats.deferred : 0}
          color="orange"
        />
        <MetricCard
          label={t("queue.failed")}
          value={queueStats !== undefined ? queueStats.failed : 0}
          color="red"
        />
        <MetricCard label={t("adminNav.domains")} value={`${verifiedDomains}/${totalDomains}`} />
        <MetricCard
          label={t("adminNav.health")}
          value={allUp ? t("dashboard.healthy") : t("dashboard.unhealthy")}
          color={allUp ? "green" : "red"}
        />
      </SimpleGrid>

      <Box
        bg={semanticTokens.color.bg.surface}
        borderRadius="md"
        borderWidth="1px"
        borderColor={semanticTokens.color.border.subtle}
        p={3}
      >
        <Text fontSize="sm" fontWeight="semibold" mb={2}>
          {t("adminNav.health")}
        </Text>
        <Table size="sm">
          <Thead>
            <Tr>
              <Th fontSize="xs">Service</Th>
              <Th fontSize="xs">{t("dashboard.status")}</Th>
              <Th fontSize="xs">{t("dashboard.latency")}</Th>
            </Tr>
          </Thead>
          <Tbody>
            {health !== undefined &&
              ["postgres", "redis", "kafka"].map((svc) => {
                const info = health[svc as keyof typeof health] as {
                  status: string;
                  latency_ms?: number;
                };

                return (
                  <Tr key={svc}>
                    <Td fontSize="sm">{svc}</Td>
                    <Td>
                      <Badge fontSize="xs" colorScheme={info.status === "up" ? "green" : "red"}>
                        {info.status}
                      </Badge>
                    </Td>
                    <Td fontSize="sm">
                      {info.latency_ms !== undefined ? `${info.latency_ms}ms` : "—"}
                    </Td>
                  </Tr>
                );
              })}
          </Tbody>
        </Table>
      </Box>
    </Box>
  );
}
