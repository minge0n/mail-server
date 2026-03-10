import { Box, VStack } from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router";
import { semanticTokens } from "@/styles/themes.css";

interface NavItem {
  labelKey: string;
  path: string;
}

const PORTAL_NAV: Array<NavItem> = [
  { labelKey: "portalNav.myMailboxes", path: "/portal" },
  { labelKey: "portalNav.deliveryStatus", path: "/portal/delivery" },
  { labelKey: "portalNav.apiKeys", path: "/portal/api-keys" },
  { labelKey: "portalNav.access", path: "/portal/access" },
  { labelKey: "portalNav.profile", path: "/portal/profile" },
];

export default function PortalNav(): JSX.Element {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();

  return (
    <nav aria-label="Portal navigation">
      <VStack spacing={0} align="stretch">
        {PORTAL_NAV.map((item) => {
          const active = location.pathname === item.path;

          return (
            <Box
              key={item.path}
              px={3}
              py={1.5}
              cursor="pointer"
              borderRadius="sm"
              fontSize="sm"
              bg={active ? "brand.600" : "transparent"}
              _hover={{ bg: active ? "brand.600" : semanticTokens.color.bg.surfaceHover }}
              onClick={() => navigate(item.path)}
            >
              {t(item.labelKey)}
            </Box>
          );
        })}
      </VStack>
    </nav>
  );
}
