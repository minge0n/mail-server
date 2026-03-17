import { Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import client from "@/api/client";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

type PortalProfileResponse = {
  id: string;
  username: string;
  email: string;
  preferred_language: string;
  is_active: boolean;
  roles: string[];
  created_at: string;
};

function InfoRow({ label, children }: { label: string; children: React.ReactNode }): JSX.Element {
  return (
    <div className="flex items-center gap-4 border-b border-border py-2">
      <span className="w-[140px] shrink-0 text-sm text-muted-foreground">{label}</span>
      <div className="flex-1">{children}</div>
    </div>
  );
}

export default function PortalProfile(): JSX.Element {
  const { t, i18n } = useTranslation();
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(true);
  const [user, setUser] = useState<PortalProfileResponse | null>(null);

  useEffect(() => {
    let isMounted = true;

    client
      .get<PortalProfileResponse>("/api/me/profile")
      .then(({ data }) => {
        if (!isMounted) return;
        setUser(data);
        if (data.preferred_language) {
          void i18n.changeLanguage(data.preferred_language);
        }
      })
      .finally(() => {
        if (isMounted) {
          setLoading(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, [i18n]);

  function handleLanguageChange(lang: string): void {
    setSaving(true);
    client
      .patch("/api/me/profile", { preferred_language: lang })
      .then(() => {
        setUser((prev) => (prev ? { ...prev, preferred_language: lang } : prev));
        i18n.changeLanguage(lang);
      })
      .finally(() => {
        setSaving(false);
      });
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-10">
        <Loader2 className="h-6 w-6 animate-spin" />
      </div>
    );
  }

  if (user === null) {
    return (
      <div>
        <p className="text-muted-foreground">{t("common.error")}</p>
      </div>
    );
  }

  return (
    <div>
      <h1 className="mb-4 text-xl font-bold">{t("portalProfile.title")}</h1>

      <div className="mb-6 border border-border p-4">
        <div className="flex flex-col">
          <InfoRow label={t("portalProfile.username")}>
            <span className="text-sm">{user.username}</span>
          </InfoRow>
          <InfoRow label={t("portalProfile.email")}>
            <span className="text-sm">{user.email}</span>
          </InfoRow>
          <InfoRow label={t("portalProfile.roles")}>
            <div className="flex flex-wrap items-center gap-1">
              {user.roles.map((role) => (
                <Badge key={role} variant="secondary">
                  {role}
                </Badge>
              ))}
            </div>
          </InfoRow>
          <InfoRow label={t("portalProfile.language")}>
            <div className="flex items-center gap-2">
              <Select value={i18n.language} onValueChange={(val) => { if (val) handleLanguageChange(val); }} disabled={saving} items={{ en: "English", ko: "한국어" }}>
                <SelectTrigger className="w-[120px]">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="en">English</SelectItem>
                  <SelectItem value="ko">한국어</SelectItem>
                </SelectContent>
              </Select>
              {saving && <Loader2 className="h-3 w-3 animate-spin" />}
            </div>
          </InfoRow>
        </div>
      </div>

      <h2 className="mb-3 text-base font-semibold">{t("portalProfile.connectionSettings")}</h2>
      <div className="border border-border p-4">
        <p className="mb-3 text-sm text-muted-foreground">{t("portalProfile.connectionHelp")}</p>
        <div className="flex flex-col">
          <InfoRow label={t("profile.imap")}>
            <div className="flex flex-col gap-1">
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted-foreground">
                  {t("portalProfile.server")}:
                </span>
                <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">
                  {window.location.hostname}
                </code>
              </div>
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted-foreground">
                  {t("portalProfile.port")}:
                </span>
                <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">993 (TLS)</code>
              </div>
            </div>
          </InfoRow>
          <InfoRow label={t("profile.smtp")}>
            <div className="flex flex-col gap-1">
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted-foreground">
                  {t("portalProfile.server")}:
                </span>
                <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">
                  {window.location.hostname}
                </code>
              </div>
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted-foreground">
                  {t("portalProfile.port")}:
                </span>
                <code className="rounded bg-muted px-1 py-0.5 text-xs font-mono">
                  587 (STARTTLS) / 465 (TLS)
                </code>
              </div>
            </div>
          </InfoRow>
          <InfoRow label={t("portalProfile.auth")}>
            <span className="text-xs">{t("portalProfile.authHelp")}</span>
          </InfoRow>
        </div>
      </div>
    </div>
  );
}
