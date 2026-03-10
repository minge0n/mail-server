import {
  Badge,
  Box,
  Center,
  Heading,
  Spinner,
  Table,
  Tbody,
  Td,
  Th,
  Thead,
  Tr,
} from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import { useHealthDetail } from "@/api/hooks/useHealth";
import { semanticTokens } from "@/styles/themes.css";

export default function Health(): JSX.Element {
  const { t } = useTranslation();
  const { data, isLoading } = useHealthDetail();

  if (isLoading) {
    return (
      <Center py={10}>
        <Spinner />
      </Center>
    );
  }

  const services =
    data !== undefined
      ? [
          { name: "PostgreSQL", ...data.postgres },
          { name: "Redis", ...data.redis },
          { name: "Kafka", ...data.kafka },
        ]
      : [];

  return (
    <Box>
      <Heading size="md" mb={4}>
        {t("adminNav.health")}
      </Heading>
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
              <Th>Service</Th>
              <Th>{t("dashboard.status")}</Th>
              <Th>{t("dashboard.latency")}</Th>
            </Tr>
          </Thead>
          <Tbody>
            {services.map((svc) => (
              <Tr key={svc.name}>
                <Td fontSize="sm" fontWeight="medium">
                  {svc.name}
                </Td>
                <Td>
                  <Badge fontSize="xs" colorScheme={svc.status === "up" ? "green" : "red"}>
                    {svc.status === "up" ? t("dashboard.healthy") : t("dashboard.unhealthy")}
                  </Badge>
                </Td>
                <Td fontSize="sm">{svc.latency_ms !== undefined ? `${svc.latency_ms}ms` : "—"}</Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </Box>
    </Box>
  );
}
