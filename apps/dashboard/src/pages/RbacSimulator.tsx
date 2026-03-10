import {
  Alert,
  AlertIcon,
  Badge,
  Box,
  Button,
  Code,
  FormControl,
  FormLabel,
  Heading,
  HStack,
  Input,
  Select,
  Text,
  VStack,
} from "@chakra-ui/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { type SimulateRbacResult, useSimulateRbac } from "@/api/hooks/useRbac";
import { useUsers } from "@/api/hooks/useUsers";
import { semanticTokens } from "@/styles/themes.css";

const ALL_ACTIONS = [
  "users:create",
  "users:read",
  "users:update",
  "users:delete",
  "users:list",
  "domains:create",
  "domains:read",
  "domains:update",
  "domains:delete",
  "domains:list",
  "config:read",
  "config:update",
  "mailbox:create",
  "mailbox:delete",
  "mailbox:update",
  "mailbox:list",
  "apikey:create",
  "apikey:revoke",
  "apikey:list",
  "apikey:admin",
  "mail:read",
  "mail:send",
  "mail:manage",
  "mail:delegate",
];

export default function RbacSimulator() {
  const { t } = useTranslation();
  const simulate = useSimulateRbac();
  const { data: usersData } = useUsers({ page_size: 100 });

  const [userId, setUserId] = useState("");
  const [action, setAction] = useState("");
  const [resource, setResource] = useState("*");
  const [result, setResult] = useState<SimulateRbacResult | null>(null);

  const handleSimulate = () => {
    if (!userId || !action) return;
    simulate.mutate(
      { user_id: userId, action, resource },
      {
        onSuccess: (data) => {
          setResult(data);
        },
      },
    );
  };

  return (
    <Box>
      <Heading size="lg" mb={6}>
        {t("rbacSimulator.title")}
      </Heading>

      <Box
        bg={semanticTokens.color.bg.surface}
        p={6}
        borderRadius="lg"
        boxShadow="sm"
        mb={6}
        borderWidth="1px"
        borderColor={semanticTokens.color.border.subtle}
      >
        <VStack spacing={4} align="stretch" maxW="500px">
          <FormControl isRequired>
            <FormLabel>{t("rbacSimulator.user")}</FormLabel>
            <Select
              placeholder={t("rbacSimulator.selectUser")}
              value={userId}
              onChange={(e) => setUserId(e.target.value)}
            >
              {usersData?.items.map((user) => (
                <option key={user.id} value={user.id}>
                  {user.username} ({user.email})
                </option>
              ))}
            </Select>
          </FormControl>

          <FormControl isRequired>
            <FormLabel>{t("rbacSimulator.action")}</FormLabel>
            <Select
              placeholder={t("rbacSimulator.selectAction")}
              value={action}
              onChange={(e) => setAction(e.target.value)}
            >
              {ALL_ACTIONS.map((a) => (
                <option key={a} value={a}>
                  {a}
                </option>
              ))}
            </Select>
          </FormControl>

          <FormControl isRequired>
            <FormLabel>{t("rbacSimulator.resource")}</FormLabel>
            <Input
              value={resource}
              onChange={(e) => setResource(e.target.value)}
              placeholder="*, mailbox:info@example.com, domain:example.com"
            />
          </FormControl>

          <Button
            colorScheme="brand"
            onClick={handleSimulate}
            isLoading={simulate.isPending}
            isDisabled={!userId || !action}
            alignSelf="flex-start"
          >
            {t("rbacSimulator.simulate")}
          </Button>
        </VStack>
      </Box>

      {/* Result Display */}
      {result && (
        <Box
          bg={
            result.allowed
              ? semanticTokens.color.bg.successSubtle
              : semanticTokens.color.bg.dangerSubtle
          }
          p={6}
          borderRadius="lg"
          borderWidth="2px"
          borderColor={
            result.allowed
              ? semanticTokens.color.border.success
              : semanticTokens.color.border.danger
          }
        >
          <HStack mb={4}>
            <Badge colorScheme={result.allowed ? "green" : "red"} fontSize="lg" px={3} py={1}>
              {result.allowed ? t("rbacSimulator.allowed") : t("rbacSimulator.denied")}
            </Badge>
          </HStack>

          <VStack align="stretch" spacing={3}>
            <HStack>
              <Text fontWeight="semibold" minW="120px">
                {t("rbacSimulator.reason")}:
              </Text>
              <Text>{result.reason}</Text>
            </HStack>

            {result.matched_role && (
              <HStack>
                <Text fontWeight="semibold" minW="120px">
                  {t("rbacSimulator.matchedRole")}:
                </Text>
                <Badge colorScheme="blue">{result.matched_role}</Badge>
              </HStack>
            )}

            {result.matched_policy && (
              <HStack>
                <Text fontWeight="semibold" minW="120px">
                  {t("rbacSimulator.matchedPolicy")}:
                </Text>
                <Badge colorScheme="purple">{result.matched_policy}</Badge>
              </HStack>
            )}

            {result.matched_statement && (
              <Box>
                <Text fontWeight="semibold" mb={2}>
                  {t("rbacSimulator.matchedStatement")}:
                </Text>
                <Box
                  p={3}
                  bg={semanticTokens.color.bg.surface}
                  borderRadius="md"
                  borderWidth="1px"
                  borderColor={semanticTokens.color.border.subtle}
                >
                  <Code display="block" whiteSpace="pre" p={2} fontSize="sm">
                    {JSON.stringify(result.matched_statement, null, 2)}
                  </Code>
                </Box>
              </Box>
            )}
          </VStack>
        </Box>
      )}

      {simulate.isError && (
        <Alert status="error" borderRadius="md" mt={4}>
          <AlertIcon />
          {t("common.error")}
        </Alert>
      )}
    </Box>
  );
}
