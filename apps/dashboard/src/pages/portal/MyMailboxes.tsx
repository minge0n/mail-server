import {
  Badge,
  Box,
  Center,
  Heading,
  HStack,
  Progress,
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
import { useNavigate } from "react-router";
import { type PortalMailbox, useMyMailboxes } from "@/api/hooks/usePortal";
import { semanticTokens } from "@/styles/themes.css";

function CapBadge({ allowed, label }: { allowed: boolean; label: string }): JSX.Element {
  return (
    <Badge
      fontSize="xs"
      colorScheme={allowed ? "green" : "gray"}
      variant={allowed ? "solid" : "outline"}
      mr={1}
    >
      {label}
    </Badge>
  );
}

function QuotaBar({ used, total }: { used: number; total: number }): JSX.Element {
  if (total === 0) {
    return (
      <Text fontSize="xs" color={semanticTokens.color.text.muted}>
        —
      </Text>
    );
  }
  const pct = Math.min(100, Math.round((used / total) * 100));

  return (
    <HStack spacing={2}>
      <Progress
        value={pct}
        size="xs"
        w="60px"
        colorScheme={pct > 90 ? "red" : "blue"}
        borderRadius="sm"
      />
      <Text fontSize="xs">{pct}%</Text>
    </HStack>
  );
}

export default function MyMailboxes(): JSX.Element {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { data: mailboxes, isLoading } = useMyMailboxes();

  if (isLoading) {
    return (
      <Center py={10}>
        <Spinner />
      </Center>
    );
  }

  if (mailboxes === undefined || mailboxes.length === 0) {
    return (
      <Box>
        <Heading size="md" mb={4}>
          {t("portalNav.myMailboxes")}
        </Heading>
        <Text color={semanticTokens.color.text.muted}>{t("myMailboxes.empty")}</Text>
      </Box>
    );
  }

  return (
    <Box>
      <Heading size="md" mb={4}>
        {t("portalNav.myMailboxes")}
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
              <Th fontSize="xs">{t("portalMailbox.address")}</Th>
              <Th fontSize="xs">{t("portalMailbox.type")}</Th>
              <Th fontSize="xs">{t("portalMailbox.access")}</Th>
              <Th fontSize="xs">{t("portalMailbox.capabilities")}</Th>
              <Th fontSize="xs">{t("portalMailbox.quota")}</Th>
            </Tr>
          </Thead>
          <Tbody>
            {mailboxes.map((mb: PortalMailbox) => (
              <Tr
                key={mb.id}
                cursor="pointer"
                _hover={{ bg: semanticTokens.color.bg.surfaceHover }}
                onClick={() => navigate(`/portal/mailboxes/${mb.id}/inbox`)}
              >
                <Td fontSize="sm" fontWeight="medium">
                  {mb.address}
                </Td>
                <Td>
                  <Badge
                    fontSize="xs"
                    colorScheme={
                      mb.type === "personal" ? "blue" : mb.type === "shared" ? "purple" : "gray"
                    }
                  >
                    {mb.type}
                  </Badge>
                </Td>
                <Td>
                  <Badge
                    fontSize="xs"
                    colorScheme={mb.access_type === "owner" ? "green" : "orange"}
                  >
                    {mb.access_type}
                  </Badge>
                </Td>
                <Td>
                  <CapBadge allowed={mb.capabilities.can_send} label="Send" />
                  <CapBadge allowed={mb.capabilities.can_read} label="Read" />
                  <CapBadge allowed={mb.capabilities.can_view_history} label="History" />
                  <CapBadge allowed={mb.capabilities.can_view_delivery_log} label="Delivery" />
                </Td>
                <Td>
                  <QuotaBar used={mb.used_bytes} total={mb.quota_bytes} />
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </Box>
    </Box>
  );
}
