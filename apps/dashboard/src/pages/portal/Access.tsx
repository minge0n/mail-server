import {
  Badge,
  Box,
  Center,
  Heading,
  HStack,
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
import { type PortalMailbox, useMyMailboxes } from "@/api/hooks/usePortal";
import { semanticTokens } from "@/styles/themes.css";

function PermissionBadge({
  allowed,
  label,
}: {
  allowed: boolean;
  label: string;
}): JSX.Element | null {
  if (!allowed) {
    return null;
  }

  return (
    <Badge fontSize="xs" colorScheme="green" mr={1}>
      {label}
    </Badge>
  );
}

function AccessTypeBadge({ mailbox }: { mailbox: PortalMailbox }): JSX.Element {
  const { t } = useTranslation();

  if (mailbox.access_type === "owner") {
    return (
      <Badge fontSize="xs" colorScheme="green">
        {t("portalAccess.owner")}
      </Badge>
    );
  }

  return (
    <Badge fontSize="xs" colorScheme="orange">
      {t("portalAccess.delegated")}
    </Badge>
  );
}

export default function PortalAccess(): JSX.Element {
  const { t } = useTranslation();
  const { data: mailboxes, isLoading } = useMyMailboxes();

  if (isLoading) {
    return (
      <Center py={10}>
        <Spinner />
      </Center>
    );
  }

  const items = mailboxes ?? [];

  return (
    <Box>
      <Heading size="md" mb={2}>
        {t("portalAccess.title")}
      </Heading>
      <Text fontSize="sm" color={semanticTokens.color.text.muted} mb={4}>
        {t("portalAccess.description")}
      </Text>

      {items.length === 0 ? (
        <Text color={semanticTokens.color.text.muted}>{t("myMailboxes.empty")}</Text>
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
                <Th fontSize="xs">{t("portalMailbox.address")}</Th>
                <Th fontSize="xs">{t("portalAccess.accessType")}</Th>
                <Th fontSize="xs">{t("portalAccess.reason")}</Th>
                <Th fontSize="xs">{t("portalAccess.permissions")}</Th>
              </Tr>
            </Thead>
            <Tbody>
              {items.map((mb) => (
                <Tr key={mb.id}>
                  <Td fontSize="sm" fontWeight="medium">
                    {mb.address}
                  </Td>
                  <Td>
                    <AccessTypeBadge mailbox={mb} />
                  </Td>
                  <Td fontSize="xs" color={semanticTokens.color.text.muted}>
                    {mb.access_type === "owner"
                      ? t("portalAccess.ownerReason")
                      : t("portalAccess.delegatedReason")}
                  </Td>
                  <Td>
                    <HStack spacing={0} flexWrap="wrap">
                      <PermissionBadge allowed={mb.capabilities.can_send} label="Send" />
                      <PermissionBadge allowed={mb.capabilities.can_read} label="Read" />
                      <PermissionBadge allowed={mb.capabilities.can_manage} label="Manage" />
                      <PermissionBadge allowed={mb.capabilities.can_view_history} label="History" />
                      <PermissionBadge
                        allowed={mb.capabilities.can_view_delivery_log}
                        label="Delivery"
                      />
                      <PermissionBadge allowed={mb.capabilities.can_view_audit} label="Audit" />
                    </HStack>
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
