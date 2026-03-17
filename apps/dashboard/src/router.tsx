import axios from "axios";
import { createBrowserRouter, Navigate, redirect } from "react-router";
import Layout from "@/components/Layout";
import AdminLayout from "@/layouts/AdminLayout";
import PortalLayout from "@/layouts/PortalLayout";
import Login from "@/pages/Login";
import Setup from "@/pages/Setup";
import {
  loginAction,
  loginLoader,
  logoutAction,
  profileLoader,
  protectedLoader,
} from "@/routes/auth";

/** Map default export to Component for lazy routes */
function lazy(load: () => Promise<{ default: React.ComponentType }>) {
  return async () => {
    const mod = await load();
    return { Component: mod.default };
  };
}

/**
 * Root loader — checks whether initial setup has been completed.
 * Redirects to /setup if not, otherwise to /admin.
 */
async function rootLoader() {
  try {
    const { data } = await axios.get("/api/setup/status");
    if (!data.setup_completed) {
      return redirect("/setup");
    }
  } catch (e) {
    if (axios.isAxiosError(e)) {
      return redirect("/setup");
    }
    throw e;
  }
  return redirect("/admin");
}

export const router = createBrowserRouter([
  // Public — Setup wizard
  {
    path: "/setup",
    element: <Setup />,
  },

  // Public
  {
    path: "/login",
    element: <Login />,
    loader: loginLoader,
    action: loginAction,
  },
  {
    path: "/logout",
    action: logoutAction,
  },

  // Legacy flat routes (old Layout shell)
  {
    element: <Layout />,
    loader: protectedLoader,
    children: [
      { path: "/domains", lazy: lazy(() => import("@/pages/Domains")) },
      { path: "/users", lazy: lazy(() => import("@/pages/Users")) },
      { path: "/mailboxes", lazy: lazy(() => import("@/pages/Mailboxes")) },
      { path: "/filters", lazy: lazy(() => import("@/pages/Filters")) },
      { path: "/queue", lazy: lazy(() => import("@/pages/Queue")) },
      { path: "/roles", lazy: lazy(() => import("@/pages/Roles")) },
      { path: "/policies", lazy: lazy(() => import("@/pages/Policies")) },
      { path: "/rbac-simulator", lazy: lazy(() => import("@/pages/RbacSimulator")) },
      { path: "/settings", lazy: lazy(() => import("@/pages/Settings")) },
      { path: "/profile", lazy: lazy(() => import("@/pages/Profile")), loader: profileLoader },
    ],
  },

  // Admin ERP
  {
    path: "/admin",
    element: <AdminLayout />,
    loader: protectedLoader,
    children: [
      { index: true, lazy: lazy(() => import("@/pages/admin/Overview")) },

      // Sending
      { path: "sending/templates", lazy: lazy(() => import("@/pages/admin/sending/Templates")) },
      { path: "sending/suppressions", lazy: lazy(() => import("@/pages/admin/sending/Suppressions")) },
      { path: "sending/logs", lazy: lazy(() => import("@/pages/admin/sending/Logs")) },

      // Receive
      { path: "domains", lazy: lazy(() => import("@/pages/admin/domains/DomainList")) },
      { path: "domains/:id", lazy: lazy(() => import("@/pages/admin/domains/DomainDetail")) },
      { path: "mailboxes", lazy: lazy(() => import("@/pages/admin/mailboxes/MailboxList")) },
      { path: "mailboxes/:id", lazy: lazy(() => import("@/pages/admin/mailboxes/MailboxDetail")) },
      { path: "delivery/queue", lazy: lazy(() => import("@/pages/Queue")) },
      { path: "delivery/sent", lazy: lazy(() => import("@/pages/admin/delivery/SentHistory")) },
      { path: "delivery/failures", lazy: lazy(() => import("@/pages/admin/delivery/FailureLog")) },

      // Engage
      { path: "engage/lists", lazy: lazy(() => import("@/pages/admin/engage/MailingLists")) },
      { path: "engage/webhooks", lazy: lazy(() => import("@/pages/admin/engage/WebhookList")) },

      // Identity
      { path: "identity/users", lazy: lazy(() => import("@/pages/admin/identity/Users")) },
      { path: "identity/roles", lazy: lazy(() => import("@/pages/admin/identity/Roles")) },
      { path: "identity/policies", lazy: lazy(() => import("@/pages/admin/identity/Policies")) },
      { path: "identity/saml-providers", lazy: lazy(() => import("@/pages/admin/identity/SamlProviders")) },
      { path: "identity/oidc-providers", lazy: lazy(() => import("@/pages/admin/identity/OidcProviders")) },

      // System (moved from security/*)
      { path: "system/settings", lazy: lazy(() => import("@/pages/admin/system/Settings")) },
      { path: "system/filters", lazy: lazy(() => import("@/pages/admin/security/Filters")) },
      { path: "system/api-keys", lazy: lazy(() => import("@/pages/admin/security/ApiKeys")) },
      { path: "system/health", lazy: lazy(() => import("@/pages/admin/system/Health")) },
    ],
  },

  // Portal
  {
    path: "/portal",
    element: <PortalLayout />,
    loader: protectedLoader,
    children: [
      { index: true, lazy: lazy(() => import("@/pages/portal/MyMailboxes")) },
      { path: "mailboxes/:id/inbox", lazy: lazy(() => import("@/pages/portal/MailboxInbox")) },
      { path: "mailboxes/:id/sent", lazy: lazy(() => import("@/pages/portal/MailboxSent")) },
      { path: "delivery", lazy: lazy(() => import("@/pages/portal/DeliveryStatus")) },
      { path: "api-keys", lazy: lazy(() => import("@/pages/portal/ApiKeys")) },
      { path: "access", lazy: lazy(() => import("@/pages/portal/Access")) },
      { path: "profile", lazy: lazy(() => import("@/pages/portal/Profile")) },
    ],
  },

  // Catch-all
  { path: "/", loader: rootLoader },
  { path: "*", element: <Navigate to="/" replace /> },
]);
