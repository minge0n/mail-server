import { cn } from "@/lib/utils";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router";

interface AdminNavSection {
  titleKey: string;
  items: { labelKey: string; path: string }[];
}

const ADMIN_SECTIONS: AdminNavSection[] = [
  {
    titleKey: "admin.nav.sending",
    items: [
      { labelKey: "admin.nav.overview", path: "/admin" },
      { labelKey: "admin.nav.templates", path: "/admin/sending/templates" },
      { labelKey: "admin.nav.suppressions", path: "/admin/sending/suppressions" },
      { labelKey: "admin.nav.logs", path: "/admin/sending/logs" },
    ],
  },
  {
    titleKey: "admin.nav.receive",
    items: [
      { labelKey: "admin.nav.domainList", path: "/admin/domains" },
      { labelKey: "admin.nav.mailboxList", path: "/admin/mailboxes" },
      { labelKey: "admin.nav.queue", path: "/admin/delivery/queue" },
    ],
  },
  {
    titleKey: "admin.nav.engage",
    items: [
      { labelKey: "admin.nav.mailingLists", path: "/admin/engage/lists" },
      { labelKey: "admin.nav.webhooks", path: "/admin/engage/webhooks" },
    ],
  },
  {
    titleKey: "admin.nav.identity",
    items: [
      { labelKey: "admin.nav.users", path: "/admin/identity/users" },
      { labelKey: "admin.nav.roles", path: "/admin/identity/roles" },
      { labelKey: "admin.nav.policies", path: "/admin/identity/policies" },
      { labelKey: "admin.nav.samlProviders", path: "/admin/identity/saml-providers" },
      { labelKey: "admin.nav.oidcProviders", path: "/admin/identity/oidc-providers" },
    ],
  },
  {
    titleKey: "admin.nav.system",
    items: [
      { labelKey: "admin.nav.settings", path: "/admin/system/settings" },
      { labelKey: "admin.nav.filters", path: "/admin/system/filters" },
      { labelKey: "admin.nav.apiKeys", path: "/admin/system/api-keys" },
      { labelKey: "admin.nav.health", path: "/admin/system/health" },
    ],
  },
];

export default function AdminNav() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();

  return (
    <div>
      {ADMIN_SECTIONS.map((section) => (
        <div key={section.titleKey} className="mb-4">
          <h4 className="mb-2 px-3 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {t(section.titleKey)}
          </h4>
          <div className="flex flex-col">
            {section.items.map((item) => {
              const isActive =
                item.path === "/admin"
                  ? location.pathname === "/admin"
                  : location.pathname.startsWith(item.path);
              return (
                <button
                  type="button"
                  key={item.path}
                  onClick={() => navigate(item.path)}
                  className={cn(
                    "cursor-pointer rounded-md px-3 py-1.5 text-left text-sm transition-colors",
                    isActive
                      ? "bg-accent text-accent-foreground font-medium"
                      : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
                  )}
                >
                  {t(item.labelKey)}
                </button>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
