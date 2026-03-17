import { useTranslation } from "react-i18next";
import { Form, Outlet, useLoaderData, useNavigate } from "react-router";
import type { CurrentUser } from "@/api/hooks/useAuth";
import { useTheme } from "@/components/theme-provider";
import { Button } from "@/components/ui/button";
import AdminNav from "./AdminNav";

export default function AdminLayout(): JSX.Element {
  const { t, i18n } = useTranslation();
  const { user } = useLoaderData() as { user: CurrentUser };
  const { resolvedTheme, setTheme } = useTheme();
  const navigate = useNavigate();

  function toggleColorMode(): void {
    setTheme(resolvedTheme === "dark" ? "light" : "dark");
  }

  function toggleLanguage(): void {
    const next = i18n.language === "ko" ? "en" : "ko";
    i18n.changeLanguage(next);
  }

  return (
    <div className="flex h-screen">
      {/* Sidebar */}
      <div className="w-[220px] shrink-0 overflow-y-auto border-r border-border bg-card px-2 py-4 text-card-foreground">
        <p className="mb-4 px-2 text-base font-bold">{t("shell.appName")}</p>
        <AdminNav />
      </div>

      {/* Main area */}
      <div className="flex flex-1 flex-col overflow-hidden">
        {/* Top bar */}
        <div className="flex h-11 shrink-0 items-center justify-between border-b border-border px-4">
          <div />
          <div className="flex items-center gap-3">
            <Button size="sm" variant="outline" onClick={() => navigate("/portal")}>
              {t("shell.goToPortal")}
            </Button>
            <Button size="sm" variant="ghost" onClick={toggleColorMode}>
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

        {/* Workspace */}
        <div className="flex-1 overflow-auto bg-background p-4">
          <Outlet />
        </div>
      </div>
    </div>
  );
}
