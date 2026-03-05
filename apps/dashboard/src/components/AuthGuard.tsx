import { type ReactNode } from "react";
import { Navigate } from "react-router-dom";
import { Center, Spinner, VStack, Heading, Text } from "@chakra-ui/react";
import { useTranslation } from "react-i18next";
import { useCurrentUser } from "@/api/hooks/useAuth";

const ADMIN_ROLES = ["super_admin", "domain_admin", "operator", "auditor"];

interface AuthGuardProps {
  children: ReactNode;
}

export default function AuthGuard({ children }: AuthGuardProps) {
  const { t } = useTranslation();
  const { data: user, isLoading, isError } = useCurrentUser();

  if (isLoading) {
    return (
      <Center h="100vh">
        <Spinner size="xl" color="brand.500" />
      </Center>
    );
  }

  if (isError || !user) {
    return <Navigate to="/login" replace />;
  }

  const hasAdminRole = user.roles.some((role) => ADMIN_ROLES.includes(role));
  if (!hasAdminRole) {
    return (
      <Center h="100vh">
        <VStack spacing={4}>
          <Heading size="lg">{t("common.accessDenied")}</Heading>
          <Text color="gray.600">{t("common.accessDeniedMsg")}</Text>
        </VStack>
      </Center>
    );
  }

  return <>{children}</>;
}
