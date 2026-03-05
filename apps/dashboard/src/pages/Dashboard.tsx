import {
  Box,
  Heading,
  SimpleGrid,
  Stat,
  StatLabel,
  StatNumber,
  StatHelpText,
  Badge,
  Spinner,
  Center,
  Alert,
  AlertIcon,
} from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import { useHealthDetail } from "@/api/hooks/useHealth";

export default function Dashboard() {
  const { t } = useTranslation();
  const { data, isLoading, isError } = useHealthDetail();

  if (isLoading) {
    return (
      <Center py={10}>
        <Spinner size="xl" />
      </Center>
    );
  }

  if (isError || !data) {
    return (
      <Alert status="error" borderRadius="md">
        <AlertIcon />
        {t("common.error")}
      </Alert>
    );
  }

  const services = [
    { name: "PostgreSQL", ...data.postgres },
    { name: "Redis", ...data.redis },
    { name: "Kafka", ...data.kafka },
  ];

  return (
    <Box>
      <Heading size="lg" mb={6}>
        {t("dashboard.title")}
      </Heading>

      <SimpleGrid columns={{ base: 1, md: 3 }} spacing={6}>
        {services.map((svc) => (
          <Box
            key={svc.name}
            p={5}
            bg="white"
            borderRadius="lg"
            boxShadow="sm"
            borderWidth="1px"
            borderColor="gray.200"
          >
            <Stat>
              <StatLabel fontSize="md" fontWeight="semibold">
                {svc.name}
              </StatLabel>
              <StatNumber>
                <Badge
                  colorScheme={svc.status === "up" ? "green" : "red"}
                  fontSize="md"
                  px={2}
                  py={1}
                  borderRadius="md"
                >
                  {svc.status === "up"
                    ? t("dashboard.healthy")
                    : t("dashboard.unhealthy")}
                </Badge>
              </StatNumber>
              {svc.latency_ms !== undefined && (
                <StatHelpText>
                  {t("dashboard.latency")}: {svc.latency_ms}ms
                </StatHelpText>
              )}
            </Stat>
          </Box>
        ))}
      </SimpleGrid>
    </Box>
  );
}
