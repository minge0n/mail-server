import { Box, Link as ChakraLink, Heading, VStack } from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router";

interface AdminNavSection {
  titleKey: string;
  items: { labelKey: string; path: string }[];
}

const ADMIN_SECTIONS: AdminNavSection[] = [
  {
    titleKey: "admin.nav.domains",
    items: [
      { labelKey: "admin.nav.domainList", path: "/admin/domains" },
      { labelKey: "admin.nav.mailboxList", path: "/admin/mailboxes" },
    ],
  },
  {
    titleKey: "admin.nav.delivery",
    items: [
      { labelKey: "admin.nav.sentHistory", path: "/admin/delivery/sent" },
      { labelKey: "admin.nav.failureLog", path: "/admin/delivery/failures" },
    ],
  },
  {
    titleKey: "admin.nav.identity",
    items: [
      { labelKey: "admin.nav.users", path: "/admin/identity/users" },
      { labelKey: "admin.nav.roles", path: "/admin/identity/roles" },
      { labelKey: "admin.nav.policies", path: "/admin/identity/policies" },
      { labelKey: "admin.nav.samlProviders", path: "/admin/identity/saml-providers" },
    ],
  },
  {
    titleKey: "admin.nav.security",
    items: [
      { labelKey: "admin.nav.filters", path: "/admin/security/filters" },
      { labelKey: "admin.nav.apiKeys", path: "/admin/security/api-keys" },
    ],
  },
  {
    titleKey: "admin.nav.system",
    items: [{ labelKey: "admin.nav.settings", path: "/admin/system/settings" }],
  },
];

export default function AdminNav() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();

  return (
    <Box>
      {ADMIN_SECTIONS.map((section) => (
        <Box key={section.titleKey} mb={4}>
          <Heading
            size="xs"
            textTransform="uppercase"
            color="gray.500"
            letterSpacing="wide"
            mb={2}
            px={3}
          >
            {t(section.titleKey)}
          </Heading>
          <VStack spacing={0} align="stretch">
            {section.items.map((item) => {
              const isActive = location.pathname === item.path;
              return (
                <ChakraLink
                  key={item.path}
                  onClick={() => navigate(item.path)}
                  px={3}
                  py={1.5}
                  fontSize="sm"
                  borderRadius="md"
                  bg={isActive ? "brand.50" : "transparent"}
                  color={isActive ? "brand.700" : "gray.700"}
                  fontWeight={isActive ? "semibold" : "normal"}
                  _hover={{
                    bg: isActive ? "brand.50" : "gray.100",
                    textDecoration: "none",
                  }}
                  cursor="pointer"
                >
                  {t(item.labelKey)}
                </ChakraLink>
              );
            })}
          </VStack>
        </Box>
      ))}
    </Box>
  );
}
