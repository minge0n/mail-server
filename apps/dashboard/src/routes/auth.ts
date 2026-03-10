import { type ActionFunctionArgs, data, type LoaderFunctionArgs, redirect } from "react-router";
import {
  type CurrentUser,
  extractAuthErrorMessage,
  fetchCurrentUser,
  loginWithPassword,
  logoutRequest,
  restoreSessionUser,
} from "@/api/hooks/useAuth";

interface AuthLoaderData {
  user: CurrentUser;
}

/** Admin-level roles that grant access to /admin/*. */
const ADMIN_ROLES = new Set(["super_admin", "domain_admin", "operator", "auditor"]);

function hasAdminRole(user: CurrentUser): boolean {
  return user.roles.some((role) => ADMIN_ROLES.has(role));
}

function getDefaultRedirect(user: CurrentUser): string {
  if (hasAdminRole(user)) {
    return "/admin";
  }

  return "/portal";
}

function getRedirectTarget(request: Request, user: CurrentUser | null): string {
  const url = new URL(request.url);
  const next = url.searchParams.get("redirectTo");

  if (typeof next === "string" && next.startsWith("/") && !next.startsWith("//")) {
    return next;
  }

  if (user !== null) {
    return getDefaultRedirect(user);
  }

  return "/admin";
}

export async function protectedLoader({ request }: LoaderFunctionArgs): Promise<AuthLoaderData> {
  const user = await restoreSessionUser();
  if (user === null) {
    const url = new URL(request.url);
    const path = `${url.pathname}${url.search}`;
    throw redirect(`/login?redirectTo=${encodeURIComponent(path)}`);
  }

  return { user };
}

export async function loginLoader({
  request,
}: LoaderFunctionArgs): Promise<{ redirectTo: string } | null> {
  const user = await restoreSessionUser();
  if (user !== null) {
    throw redirect(getRedirectTarget(request, user));
  }

  const url = new URL(request.url);
  const next = url.searchParams.get("redirectTo");
  const redirectTo =
    typeof next === "string" && next.startsWith("/") && !next.startsWith("//") ? next : "/admin";

  return { redirectTo };
}

export async function loginAction({ request }: ActionFunctionArgs) {
  const formData = await request.formData();
  const usernameValue = formData.get("username");
  const passwordValue = formData.get("password");
  const redirectValue = formData.get("redirectTo");

  const username = typeof usernameValue === "string" ? usernameValue : "";
  const password = typeof passwordValue === "string" ? passwordValue : "";
  const redirectTo =
    typeof redirectValue === "string" &&
    redirectValue.startsWith("/") &&
    !redirectValue.startsWith("//")
      ? redirectValue
      : null;

  if (username.length === 0 || password.length === 0) {
    return data({ error: "Username and password are required" }, { status: 400 });
  }

  try {
    await loginWithPassword({ username, password });

    if (redirectTo !== null) {
      return redirect(redirectTo);
    }

    /* No explicit redirect target — route based on roles. */
    const user = await fetchCurrentUser();

    return redirect(getDefaultRedirect(user));
  } catch (error) {
    return data({ error: extractAuthErrorMessage(error) }, { status: 401 });
  }
}

export async function logoutAction(): Promise<Response> {
  await logoutRequest();

  return redirect("/login");
}

export async function profileLoader(): Promise<{ user: CurrentUser }> {
  const user = await fetchCurrentUser();

  return { user };
}
