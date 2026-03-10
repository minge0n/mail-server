import { Box, Button, Flex, HStack, Text } from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import { Form, Outlet, useLoaderData } from "react-router";
import type { CurrentUser } from "@/api/hooks/useAuth";
import { semanticTokens } from "@/styles/themes.css";
import AdminNav from "./AdminNav";

export default function AdminLayout(): JSX.Element {
  const { t, i18n } = useTranslation();
  const { user } = useLoaderData() as { user: CurrentUser };

  function toggleLanguage(): void {
    const next = i18n.language === "ko" ? "en" : "ko";
    i18n.changeLanguage(next);
  }

  return (
    <Flex h="100vh">
      {/* Sidebar */}
      <Box
        w="220px"
        bg={semanticTokens.color.bg.surface}
        color={semanticTokens.color.text.primary}
        py={4}
        px={2}
        flexShrink={0}
        overflowY="auto"
        borderRightWidth="1px"
        borderColor={semanticTokens.color.border.subtle}
      >
        <Text fontSize="md" fontWeight="bold" mb={4} px={2}>
          Mail Server
        </Text>
        <AdminNav />
      </Box>

      {/* Main area */}
      <Flex direction="column" flex={1} overflow="hidden">
        {/* Top bar */}
        <Flex
          h="44px"
          px={4}
          align="center"
          justify="space-between"
          borderBottomWidth="1px"
          borderColor={semanticTokens.color.border.subtle}
          bg={semanticTokens.color.bg.surface}
          flexShrink={0}
        >
          <Box />
          <HStack spacing={3}>
            <Button size="xs" variant="ghost" onClick={toggleLanguage}>
              {i18n.language === "ko" ? "EN" : "KO"}
            </Button>
            <Text fontSize="xs" color={semanticTokens.color.text.muted}>
              {user.email}
            </Text>
            <Form method="post" action="/logout">
              <Button size="xs" variant="outline" colorScheme="red" type="submit">
                {t("nav.logout")}
              </Button>
            </Form>
          </HStack>
        </Flex>

        {/* Workspace */}
        <Box flex={1} overflow="auto" p={4} bg={semanticTokens.color.bg.canvas}>
          <Outlet />
        </Box>
      </Flex>
    </Flex>
  );
}
