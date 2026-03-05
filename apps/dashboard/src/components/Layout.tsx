import { type ReactNode } from "react";
import { useNavigate, useLocation } from "react-router-dom";
import {
  Box,
  Flex,
  VStack,
  HStack,
  Text,
  Button,
  Link as ChakraLink,
} from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import { useCurrentUser, useLogout } from "@/api/hooks/useAuth";

interface NavItem {
  labelKey: string;
  path: string;
}

const NAV_ITEMS: NavItem[] = [
  { labelKey: "nav.dashboard", path: "/" },
  { labelKey: "nav.domains", path: "/domains" },
  { labelKey: "nav.users", path: "/users" },
  { labelKey: "nav.mailboxes", path: "/mailboxes" },
  { labelKey: "nav.aliases", path: "/aliases" },
  { labelKey: "nav.filters", path: "/filters" },
  { labelKey: "nav.queue", path: "/queue" },
  { labelKey: "nav.roles", path: "/roles" },
  { labelKey: "nav.policies", path: "/policies" },
  { labelKey: "nav.rbacSimulator", path: "/rbac-simulator" },
  { labelKey: "nav.settings", path: "/settings" },
  { labelKey: "nav.profile", path: "/profile" },
];

interface LayoutProps {
  children: ReactNode;
}

export default function Layout({ children }: LayoutProps) {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const { data: user } = useCurrentUser();
  const logout = useLogout();

  const toggleLanguage = () => {
    const next = i18n.language === "ko" ? "en" : "ko";
    i18n.changeLanguage(next);
  };

  return (
    <Flex h="100vh">
      {/* Sidebar */}
      <Box
        w="240px"
        bg="gray.800"
        color="white"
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
                _hover={{ bg: isActive ? "brand.600" : "gray.700" }}
                cursor="pointer"
                textDecoration="none"
              >
                {t(item.labelKey)}
              </ChakraLink>
            );
          })}
        </VStack>
      </Box>

      {/* Main content */}
      <Flex direction="column" flex={1} overflow="hidden">
        {/* Top bar */}
        <Flex
          h="56px"
          px={6}
          align="center"
          justify="space-between"
          borderBottomWidth="1px"
          borderColor="gray.200"
          bg="white"
          flexShrink={0}
        >
          <Box />
          <HStack spacing={4}>
            <Button size="sm" variant="ghost" onClick={toggleLanguage}>
              {i18n.language === "ko" ? "EN" : "KO"}
            </Button>
            {user && (
              <Text fontSize="sm" color="gray.600">
                {user.email}
              </Text>
            )}
            <Button
              size="sm"
              variant="outline"
              colorScheme="red"
              onClick={() => logout.mutate()}
              isLoading={logout.isPending}
            >
              {t("nav.logout")}
            </Button>
          </HStack>
        </Flex>

        {/* Page content */}
        <Box flex={1} overflow="auto" p={6} bg="gray.50">
          {children}
        </Box>
      </Flex>
    </Flex>
  );
}
