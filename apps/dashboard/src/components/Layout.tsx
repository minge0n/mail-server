import { Box, Button, Link as ChakraLink, Flex, HStack, Text, VStack } from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import { Form, Outlet, useLoaderData, useLocation, useNavigate } from "react-router";
import type { CurrentUser } from "@/api/hooks/useAuth";
import { semanticTokens } from "@/styles/themes.css";

interface NavItem {
  labelKey: string;
  path: string;
}

const NAV_ITEMS: Array<NavItem> = [
  { labelKey: "nav.dashboard", path: "/" },
  { labelKey: "nav.domains", path: "/domains" },
  { labelKey: "nav.users", path: "/users" },
  { labelKey: "nav.mailboxes", path: "/mailboxes" },
  { labelKey: "nav.filters", path: "/filters" },
  { labelKey: "nav.queue", path: "/queue" },
  { labelKey: "nav.roles", path: "/roles" },
  { labelKey: "nav.policies", path: "/policies" },
  { labelKey: "nav.rbacSimulator", path: "/rbac-simulator" },
  { labelKey: "nav.settings", path: "/settings" },
  { labelKey: "nav.profile", path: "/profile" },
];

export default function Layout(): JSX.Element {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const { user } = useLoaderData() as { user: CurrentUser };

  const toggleLanguage = (): void => {
    const next = i18n.language === "ko" ? "en" : "ko";
    i18n.changeLanguage(next);
  };

  return (
    <Flex h="100vh">
      <Box
        w="240px"
        bg={semanticTokens.color.bg.surface}
        color={semanticTokens.color.text.primary}
        py={6}
        px={4}
        flexShrink={0}
      >
        <Text fontSize="xl" fontWeight="bold" mb={8} px={2}>
          Mail Server
        </Text>
        <VStack spacing={1} align="stretch">
          {NAV_ITEMS.map((item) => {
            const isActive = location.pathname === item.path;

            return (
              <ChakraLink
                key={item.path}
                onClick={() => navigate(item.path)}
                px={3}
                py={2}
                borderRadius="md"
                bg={isActive ? "brand.600" : "transparent"}
                _hover={{
                  bg: isActive ? "brand.600" : semanticTokens.color.bg.surfaceHover,
                }}
                cursor="pointer"
                textDecoration="none"
              >
                {t(item.labelKey)}
              </ChakraLink>
            );
          })}
        </VStack>
      </Box>

      <Flex direction="column" flex={1} overflow="hidden">
        <Flex
          h="56px"
          px={6}
          align="center"
          justify="space-between"
          borderBottomWidth="1px"
          borderColor={semanticTokens.color.border.subtle}
          bg={semanticTokens.color.bg.header}
          flexShrink={0}
        >
          <Box />
          <HStack spacing={4}>
            <Button size="sm" variant="ghost" onClick={toggleLanguage}>
              {i18n.language === "ko" ? "EN" : "KO"}
            </Button>
            <Text fontSize="sm" color={semanticTokens.color.text.muted}>
              {user.email}
            </Text>
            <Form method="post" action="/logout">
              <Button size="sm" variant="outline" colorScheme="red" type="submit">
                {t("nav.logout")}
              </Button>
            </Form>
          </HStack>
        </Flex>

        <Box flex={1} overflow="auto" p={6} bg={semanticTokens.color.bg.canvas}>
          <Outlet />
        </Box>
      </Flex>
    </Flex>
  );
}
