import { useCallback, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";
import { useSetupComplete, useSetupStatus } from "@/api/hooks/useSetup";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { cn } from "@/lib/utils";
import { AlertCircle, Loader2 } from "lucide-react";

const TOTAL_STEPS = 4;

type ServerMode = "inbound" | "outbound" | "both";

interface WizardData {
  language: string;
  adminUsername: string;
  adminEmail: string;
  adminPassword: string;
  confirmPassword: string;
  hostname: string;
  serverMode: ServerMode;
  domain: string;
}

function StepIndicator({ current, total }: { current: number; total: number }) {
  const { t } = useTranslation();
  return (
    <div className="flex w-full flex-col items-center gap-2">
      <span className="text-sm text-muted-foreground">
        {t("setup.step", { current, total })}
      </span>
      <Progress value={(current / total) * 100} className="h-1 w-full" />
    </div>
  );
}

function WelcomeStep({
  data,
  onChange,
}: {
  data: WizardData;
  onChange: (patch: Partial<WizardData>) => void;
}) {
  const { t, i18n } = useTranslation();

  const selectLanguage = useCallback(
    (lang: string) => {
      i18n.changeLanguage(lang);
      onChange({ language: lang });
    },
    [i18n, onChange],
  );

  return (
    <div className="flex flex-col items-center gap-6 text-center">
      <h1 className="text-xl font-bold">{t("setup.welcome")}</h1>
      <p className="text-muted-foreground">{t("setup.welcomeDesc")}</p>
      <div className="flex flex-col items-center gap-3">
        <span className="text-sm font-semibold">{t("setup.selectLanguage")}</span>
        <div className="flex items-center gap-3">
          <Button
            size="sm"
            variant={data.language === "en" ? "default" : "outline"}
            onClick={() => selectLanguage("en")}
          >
            English
          </Button>
          <Button
            size="sm"
            variant={data.language === "ko" ? "default" : "outline"}
            onClick={() => selectLanguage("ko")}
          >
            한국어
          </Button>
        </div>
      </div>
    </div>
  );
}

function AdminAccountStep({
  data,
  onChange,
  errors,
}: {
  data: WizardData;
  onChange: (patch: Partial<WizardData>) => void;
  errors: Record<string, string>;
}) {
  const { t } = useTranslation();
  const [showPassword, setShowPassword] = useState(false);

  return (
    <div className="flex w-full flex-col gap-5">
      <div className="flex flex-col items-center gap-1 text-center">
        <h2 className="text-lg font-semibold">{t("setup.adminAccount")}</h2>
        <p className="text-sm text-muted-foreground">{t("setup.adminAccountDesc")}</p>
      </div>

      <div className="space-y-1.5">
        <Label className="text-sm">{t("setup.username")} *</Label>
        <Input
          value={data.adminUsername}
          onChange={(e) => onChange({ adminUsername: e.target.value })}
          autoComplete="username"
        />
        {errors.adminUsername && <p className="text-xs text-destructive">{errors.adminUsername}</p>}
      </div>

      <div className="space-y-1.5">
        <Label className="text-sm">{t("setup.email")} *</Label>
        <Input
          type="email"
          value={data.adminEmail}
          onChange={(e) => onChange({ adminEmail: e.target.value })}
          placeholder="admin@example.com"
          autoComplete="email"
        />
        {errors.adminEmail && <p className="text-xs text-destructive">{errors.adminEmail}</p>}
      </div>

      <div className="space-y-1.5">
        <Label className="text-sm">{t("setup.password")} *</Label>
        <div className="relative">
          <Input
            type={showPassword ? "text" : "password"}
            value={data.adminPassword}
            onChange={(e) => onChange({ adminPassword: e.target.value })}
            autoComplete="new-password"
          />
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="absolute right-1 top-1/2 h-7 -translate-y-1/2"
            onClick={() => setShowPassword(!showPassword)}
          >
            {showPassword ? "Hide" : "Show"}
          </Button>
        </div>
        {errors.adminPassword && <p className="text-xs text-destructive">{errors.adminPassword}</p>}
        {!errors.adminPassword && data.adminPassword.length > 0 && (
          <PasswordStrength password={data.adminPassword} />
        )}
      </div>

      <div className="space-y-1.5">
        <Label className="text-sm">{t("setup.confirmPassword")} *</Label>
        <Input
          type="password"
          value={data.confirmPassword}
          onChange={(e) => onChange({ confirmPassword: e.target.value })}
          autoComplete="new-password"
        />
        {errors.confirmPassword && <p className="text-xs text-destructive">{errors.confirmPassword}</p>}
      </div>
    </div>
  );
}

function PasswordStrength({ password }: { password: string }) {
  const score = useMemo(() => {
    let s = 0;
    if (password.length >= 8) s += 1;
    if (password.length >= 12) s += 1;
    if (/[A-Z]/.test(password)) s += 1;
    if (/\d/.test(password)) s += 1;
    if (/[^A-Za-z0-9]/.test(password)) s += 1;
    return s;
  }, [password]);

  const color = score <= 1 ? "bg-destructive" : score <= 3 ? "bg-amber-500" : "bg-emerald-500";

  return (
    <div className="mt-1 h-1 w-full overflow-hidden rounded-full bg-muted">
      <div
        className={cn("h-full rounded-full transition-all", color)}
        style={{ width: `${(score / 5) * 100}%` }}
      />
    </div>
  );
}

function ServerConfigStep({
  data,
  onChange,
  errors,
}: {
  data: WizardData;
  onChange: (patch: Partial<WizardData>) => void;
  errors: Record<string, string>;
}) {
  const { t } = useTranslation();

  return (
    <div className="flex w-full flex-col gap-5">
      <div className="flex flex-col items-center gap-1 text-center">
        <h2 className="text-lg font-semibold">{t("setup.serverConfig")}</h2>
        <p className="text-sm text-muted-foreground">{t("setup.serverConfigDesc")}</p>
      </div>

      <div className="space-y-1.5">
        <Label className="text-sm">{t("setup.hostname")} *</Label>
        <Input
          value={data.hostname}
          onChange={(e) => onChange({ hostname: e.target.value })}
          placeholder="mail.example.com"
        />
        <p className="text-xs text-muted-foreground">{t("setup.hostnameHelp")}</p>
        {errors.hostname && <p className="text-xs text-destructive">{errors.hostname}</p>}
      </div>

      <div className="space-y-2">
        <Label className="text-sm">{t("setup.serverMode")}</Label>
        <RadioGroup
          value={data.serverMode}
          onValueChange={(val) => onChange({ serverMode: val as ServerMode })}
        >
          {(["both", "inbound", "outbound"] as const).map((mode) => (
            <label
              key={mode}
              htmlFor={`mode-${mode}`}
              className={cn(
                "cursor-pointer rounded-md border p-3",
                data.serverMode === mode ? "border-primary" : "border-border",
              )}
            >
              <div className="flex items-center gap-2">
                <RadioGroupItem value={mode} id={`mode-${mode}`} />
                <Label htmlFor={`mode-${mode}`} className="cursor-pointer text-sm font-medium">
                  {t(`setup.mode${mode.charAt(0).toUpperCase() + mode.slice(1)}`)}
                </Label>
              </div>
              <p className="ml-6 text-xs text-muted-foreground">
                {t(`setup.mode${mode.charAt(0).toUpperCase() + mode.slice(1)}Desc`)}
              </p>
            </label>
          ))}
        </RadioGroup>
      </div>
    </div>
  );
}

function DomainSetupStep({
  data,
  onChange,
  errors,
}: {
  data: WizardData;
  onChange: (patch: Partial<WizardData>) => void;
  errors: Record<string, string>;
}) {
  const { t } = useTranslation();

  return (
    <div className="flex w-full flex-col gap-5">
      <div className="flex flex-col items-center gap-1 text-center">
        <h2 className="text-lg font-semibold">{t("setup.domainSetup")}</h2>
        <p className="text-sm text-muted-foreground">{t("setup.domainSetupDesc")}</p>
      </div>

      <div className="space-y-1.5">
        <Label className="text-sm">{t("setup.domain")} *</Label>
        <Input
          value={data.domain}
          onChange={(e) => onChange({ domain: e.target.value })}
          placeholder="example.com"
        />
        <p className="text-xs text-muted-foreground">{t("setup.domainHelp")}</p>
        {errors.domain && <p className="text-xs text-destructive">{errors.domain}</p>}
      </div>
    </div>
  );
}

function ReviewStep({
  data,
  isSubmitting,
  submitError,
}: {
  data: WizardData;
  isSubmitting: boolean;
  submitError: string | null;
}) {
  const { t } = useTranslation();

  const modeLabel =
    data.serverMode === "inbound"
      ? t("setup.modeInbound")
      : data.serverMode === "outbound"
        ? t("setup.modeOutbound")
        : t("setup.modeBoth");

  return (
    <div className="flex w-full flex-col gap-5">
      <div className="flex flex-col items-center gap-1 text-center">
        <h2 className="text-lg font-semibold">{t("setup.review")}</h2>
        <p className="text-sm text-muted-foreground">{t("setup.reviewDesc")}</p>
      </div>

      {submitError && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>{submitError}</AlertDescription>
        </Alert>
      )}

      <div className="w-full rounded-md border border-border p-4">
        <div className="flex flex-col gap-3 text-sm">
          <ReviewRow label={t("setup.reviewLanguage")} value={data.language === "ko" ? "한국어" : "English"} />
          <ReviewRow label={t("setup.reviewAdmin")} value={`${data.adminUsername} (${data.adminEmail})`} />
          <ReviewRow label={t("setup.reviewHostname")} value={data.hostname} />
          <ReviewRow label={t("setup.reviewMode")} value={modeLabel} />
          <ReviewRow label={t("setup.reviewDomain")} value={data.domain} />
        </div>
      </div>

      {isSubmitting && (
        <div className="flex items-center gap-2 text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" />
          <span className="text-sm">{t("setup.settingUp")}</span>
        </div>
      )}
    </div>
  );
}

function ReviewRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-muted-foreground">{label}</span>
      <span className="font-medium">{value}</span>
    </div>
  );
}

function SetupCompleteScreen() {
  const { t } = useTranslation();
  const navigate = useNavigate();

  return (
    <div className="flex flex-col items-center gap-6 text-center">
      <div className="text-4xl">&#10003;</div>
      <h1 className="text-xl font-bold">{t("setup.setupComplete")}</h1>
      <p className="text-muted-foreground">{t("setup.setupCompleteDesc")}</p>
      <Button size="sm" onClick={() => navigate("/login")}>
        {t("setup.goToLogin")}
      </Button>
    </div>
  );
}

export default function Setup(): JSX.Element {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const { data: status, isLoading: statusLoading } = useSetupStatus();
  const setupComplete = useSetupComplete();

  const alreadyDone = status?.setup_completed === true;

  const [step, setStep] = useState(0);
  const [finished, setFinished] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});

  const [wizardData, setWizardData] = useState<WizardData>({
    language: i18n.language.startsWith("ko") ? "ko" : "en",
    adminUsername: "admin",
    adminEmail: "",
    adminPassword: "",
    confirmPassword: "",
    hostname: "",
    serverMode: "both",
    domain: "",
  });

  const onChange = useCallback(
    (patch: Partial<WizardData>) => {
      setWizardData((prev) => {
        const next = { ...prev, ...patch };
        if (patch.adminEmail !== undefined) {
          const at = patch.adminEmail.indexOf("@");
          if (at !== -1) {
            next.domain = patch.adminEmail.slice(at + 1);
          }
        }
        return next;
      });
      if (Object.keys(errors).length > 0) {
        const cleared = { ...errors };
        for (const key of Object.keys(patch)) {
          delete cleared[key];
        }
        setErrors(cleared);
      }
    },
    [errors],
  );

  const validate = useCallback((): boolean => {
    const e: Record<string, string> = {};
    if (step === 1) {
      if (wizardData.adminUsername.trim().length === 0) e.adminUsername = t("setup.username");
      if (wizardData.adminEmail.trim().length === 0 || !wizardData.adminEmail.includes("@"))
        e.adminEmail = t("setup.email");
      if (wizardData.adminPassword.length < 8) e.adminPassword = t("setup.passwordTooShort");
      if (wizardData.adminPassword !== wizardData.confirmPassword)
        e.confirmPassword = t("setup.passwordMismatch");
    }
    if (step === 2 && wizardData.hostname.trim().length === 0) e.hostname = t("setup.hostname");
    if (step === 3 && wizardData.domain.trim().length === 0) e.domain = t("setup.domain");
    setErrors(e);
    return Object.keys(e).length === 0;
  }, [step, wizardData, t]);

  const handleNext = useCallback(() => {
    if (step === 0) { setStep(1); return; }
    if (!validate()) return;
    if (step < TOTAL_STEPS) setStep(step + 1);
  }, [step, validate]);

  const handlePrev = useCallback(() => {
    if (step > 0) { setStep(step - 1); setErrors({}); }
  }, [step]);

  const handleComplete = useCallback(() => {
    setSubmitError(null);
    setupComplete.mutate(
      {
        language: wizardData.language,
        admin_username: wizardData.adminUsername,
        admin_email: wizardData.adminEmail,
        admin_password: wizardData.adminPassword,
        hostname: wizardData.hostname,
        server_mode: wizardData.serverMode,
        domain: wizardData.domain,
      },
      {
        onSuccess: () => setFinished(true),
        onError: (err) => setSubmitError(err.message),
      },
    );
  }, [setupComplete, wizardData]);

  if (statusLoading) {
    return (
      <div className="flex h-screen items-center justify-center bg-background">
        <Loader2 className="h-8 w-8 animate-spin text-primary" />
      </div>
    );
  }

  if (alreadyDone && !finished) {
    navigate("/login", { replace: true });
    return (
      <div className="flex h-screen items-center justify-center bg-background">
        <Loader2 className="h-8 w-8 animate-spin text-primary" />
      </div>
    );
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-8">
      <div className="w-full max-w-[560px] border border-border bg-card p-6 md:p-8">
        <div className="flex w-full flex-col gap-6">
          {!finished && step > 0 && <StepIndicator current={step} total={TOTAL_STEPS} />}

          {finished ? (
            <SetupCompleteScreen />
          ) : step === 0 ? (
            <WelcomeStep data={wizardData} onChange={onChange} />
          ) : step === 1 ? (
            <AdminAccountStep data={wizardData} onChange={onChange} errors={errors} />
          ) : step === 2 ? (
            <ServerConfigStep data={wizardData} onChange={onChange} errors={errors} />
          ) : step === 3 ? (
            <DomainSetupStep data={wizardData} onChange={onChange} errors={errors} />
          ) : step === 4 ? (
            <ReviewStep data={wizardData} isSubmitting={setupComplete.isPending} submitError={submitError} />
          ) : null}

          {!finished && (
            <div className="flex w-full items-center justify-between pt-2">
              {step > 0 ? (
                <Button variant="ghost" size="sm" onClick={handlePrev} disabled={setupComplete.isPending}>
                  {t("setup.prev")}
                </Button>
              ) : (
                <div />
              )}

              {step < TOTAL_STEPS ? (
                <Button size="sm" onClick={handleNext}>
                  {step === 0 ? t("setup.getStarted") : t("setup.next")}
                </Button>
              ) : (
                <Button size="sm" onClick={handleComplete} disabled={setupComplete.isPending}>
                  {setupComplete.isPending && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                  {t("setup.completeSetup")}
                </Button>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
