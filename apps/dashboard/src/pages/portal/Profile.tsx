import { Badge, Box, Code, Heading, HStack, Select, Spinner, Text, VStack } from "@chakra-ui/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useLoaderData } from "react-router";
import client from "@/api/client";
import type { CurrentUser } from "@/api/hooks/useAuth";
import { semanticTokens } from "@/styles/themes.css";

function InfoRow({ label, children }: { label: string; children: React.ReactNode }): JSX.Element {
  return (
    <HStack
      spacing={4}
      py={2}
      borderBottomWidth="1px"
      borderColor={semanticTokens.color.border.subtle}
    >
      <Text fontSize="sm" color={semanticTokens.color.text.muted} w="140px" flexShrink={0}>
        {label}
      </Text>
      <Box flex={1}>{children}</Box>
    </HStack>
  );
}

export default function PortalProfile(): JSX.Element {
  const { t, i18n } = useTranslation();
  const { user } = useLoaderData() as { user: CurrentUser };
  const [saving, setSaving] = useState(false);

  function handleLanguageChange(lang: string): void {
    setSaving(true);
    client
      .patch("/api/me/profile", { preferred_language: lang })
      .then(() => {
        i18n.changeLanguage(lang);
      })
      .finally(() => {
        setSaving(false);
      });
  }

  return (
    <Box>
      <Heading size="md" mb={4}>
        {t("portalProfile.title")}
      </Heading>

      <Box
        bg={semanticTokens.color.bg.surface}
        borderRadius="md"
        borderWidth="1px"
        borderColor={semanticTokens.color.border.subtle}
        p={4}
        mb={6}
      >
        <VStack spacing={0} align="stretch">
          <InfoRow label={t("portalProfile.username")}>
            <Text fontSize="sm">{user.username}</Text>
          </InfoRow>
          <InfoRow label={t("portalProfile.email")}>
            <Text fontSize="sm">{user.email}</Text>
          </InfoRow>
          <InfoRow label={t("portalProfile.roles")}>
            <HStack spacing={1} flexWrap="wrap">
              {user.roles.map((role) => (
                <Badge key={role} fontSize="xs" colorScheme="blue">
                  {role}
                </Badge>
              ))}
            </HStack>
          </InfoRow>
          <InfoRow label={t("portalProfile.language")}>
            <HStack spacing={2}>
              <Select
                size="sm"
                w="120px"
                value={i18n.language}
                onChange={(e) => handleLanguageChange(e.target.value)}
                isDisabled={saving}
              >
                <option value="en">English</option>
                <option value="ko">한국어</option>
              </Select>
              {saving && <Spinner size="xs" />}
            </HStack>
          </InfoRow>
        </VStack>
      </Box>

      <Heading size="sm" mb={3}>
        {t("portalProfile.connectionSettings")}
      </Heading>
      <Box
        bg={semanticTokens.color.bg.surface}
        borderRadius="md"
        borderWidth="1px"
        borderColor={semanticTokens.color.border.subtle}
        p={4}
      >
        <Text fontSize="sm" color={semanticTokens.color.text.muted} mb={3}>
          {t("portalProfile.connectionHelp")}
        </Text>
        <VStack spacing={0} align="stretch">
          <InfoRow label="IMAP">
            <VStack spacing={1} align="start">
              <HStack spacing={2}>
                <Text fontSize="xs" color={semanticTokens.color.text.muted}>
                  {t("portalProfile.server")}:
                </Text>
                <Code fontSize="xs">{window.location.hostname}</Code>
              </HStack>
              <HStack spacing={2}>
                <Text fontSize="xs" color={semanticTokens.color.text.muted}>
                  {t("portalProfile.port")}:
                </Text>
                <Code fontSize="xs">993 (TLS)</Code>
              </HStack>
            </VStack>
          </InfoRow>
          <InfoRow label="SMTP">
            <VStack spacing={1} align="start">
              <HStack spacing={2}>
                <Text fontSize="xs" color={semanticTokens.color.text.muted}>
                  {t("portalProfile.server")}:
                </Text>
                <Code fontSize="xs">{window.location.hostname}</Code>
              </HStack>
              <HStack spacing={2}>
                <Text fontSize="xs" color={semanticTokens.color.text.muted}>
                  {t("portalProfile.port")}:
                </Text>
                <Code fontSize="xs">587 (STARTTLS) / 465 (TLS)</Code>
              </HStack>
            </VStack>
          </InfoRow>
          <InfoRow label={t("portalProfile.auth")}>
            <Text fontSize="xs">{t("portalProfile.authHelp")}</Text>
          </InfoRow>
        </VStack>
      </Box>
    </Box>
  );
}
