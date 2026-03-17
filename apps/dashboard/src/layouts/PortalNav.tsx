import { cn } from "@/lib/utils";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router";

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
      <div className="flex flex-col">
        {PORTAL_NAV.map((item) => {
          const active = location.pathname === item.path;
          return (
            <button
              type="button"
              key={item.path}
              className={cn(
                "cursor-pointer rounded-sm px-3 py-1.5 text-left text-sm transition-colors",
                active
                  ? "bg-accent text-accent-foreground font-medium"
                  : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
              )}
              onClick={() => navigate(item.path)}
            >
              {t(item.labelKey)}
            </button>
          );
        })}
      </div>
    </nav>
  );
}
