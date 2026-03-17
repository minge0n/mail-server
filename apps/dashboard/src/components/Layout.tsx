import { cn } from "@/lib/utils";
import { useTranslation } from "react-i18next";
import { Form, Outlet, useLoaderData, useLocation, useNavigate } from "react-router";
import type { CurrentUser } from "@/api/hooks/useAuth";
import { useTheme } from "@/components/theme-provider";
import { Button } from "@/components/ui/button";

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
  const { resolvedTheme, setTheme } = useTheme();

  const toggleLanguage = (): void => {
    const next = i18n.language === "ko" ? "en" : "ko";
    i18n.changeLanguage(next);
  };

  return (
    <div className="flex h-screen">
      <div className="w-56 shrink-0 border-r border-border bg-card px-3 py-5 text-card-foreground">
        <p className="mb-6 px-2 text-base font-semibold tracking-tight">{t("shell.appName")}</p>
        <div className="flex flex-col gap-0.5">
          {NAV_ITEMS.map((item) => {
            const isActive = location.pathname === item.path;
            return (
              <button
                type="button"
                key={item.path}
                onClick={() => navigate(item.path)}
                className={cn(
                  "cursor-pointer px-3 py-1.5 text-left text-sm transition-colors",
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

      <div className="flex flex-1 flex-col overflow-hidden">
        <div className="flex h-12 shrink-0 items-center justify-between border-b border-border px-6">
          <div />
          <div className="flex items-center gap-3">
            <Button size="sm" variant="ghost" onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}>
              {resolvedTheme === "dark" ? "Light" : "Dark"}
            </Button>
            <Button size="sm" variant="ghost" onClick={toggleLanguage}>
              {i18n.language === "ko" ? "EN" : "KO"}
            </Button>
            <span className="text-xs text-muted-foreground">{user.email}</span>
            <Form method="post" action="/logout">
              <Button size="sm" variant="ghost" type="submit">
                {t("nav.logout")}
              </Button>
            </Form>
          </div>
        </div>

        <div className="flex-1 overflow-auto bg-background p-6">
          <Outlet />
        </div>
      </div>
    </div>
  );
}
