import type { CurrentUser } from "@/api/hooks/useAuth";

const ADMIN_ROLES = ["super_admin", "domain_admin", "operator", "auditor"];

interface AuthGuardProps {
  children: JSX.Element;
}

function isAdminUser(user: CurrentUser): boolean {
  return user.roles.some((role) => ADMIN_ROLES.includes(role));
}

export default function AuthGuard({ children }: AuthGuardProps): JSX.Element {
  return children;
}

export { isAdminUser };
