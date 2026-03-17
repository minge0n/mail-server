import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Form, useActionData, useLoaderData, useNavigation } from "react-router";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Loader2, AlertCircle } from "lucide-react";

interface LoginActionData {
  error?: string;
}

interface LoginLoaderData {
  redirectTo?: string;
}

export default function Login(): JSX.Element {
  const { t } = useTranslation();
  const navigation = useNavigation();
  const actionData = useActionData() as LoginActionData | undefined;
  const loaderData = useLoaderData() as LoginLoaderData | null;
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const isSubmitting = navigation.state === "submitting";

  useEffect(() => {
    if (actionData !== undefined && typeof actionData.error === "string") {
      setError(actionData.error);
    }
  }, [actionData]);

  return (
    <div className="flex h-screen items-center justify-center bg-background px-4">
      <div className="w-full max-w-[400px] border border-border bg-card p-6 md:p-8">
        <Form method="post">
          <div className="flex flex-col gap-4">
            <h1 className="text-xl font-bold">{t("login.title")}</h1>

            {error && (
              <Alert variant="destructive">
                <AlertCircle className="h-4 w-4" />
                <AlertDescription>{error}</AlertDescription>
              </Alert>
            )}

            <div className="space-y-2">
              <Label htmlFor="username">{t("login.username")} *</Label>
              <Input
                id="username"
                name="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="username"
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="password">{t("login.password")} *</Label>
              <Input
                id="password"
                name="password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
              />
            </div>

            <input type="hidden" name="redirectTo" value={loaderData?.redirectTo ?? "/"} />

            <Button type="submit" className="w-full" disabled={isSubmitting}>
              {isSubmitting && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
              {t("login.submit")}
            </Button>
          </div>
        </Form>
      </div>
    </div>
  );
}
