import { createFileRoute } from "@tanstack/react-router";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiRequest } from "@/lib/api/client";

type LoginResponse = {
  id: string;
  username: string;
  displayName: string;
  role: string;
};

export const Route = createFileRoute("/login")({
  component: LoginPage,
});

function LoginPage() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function handleLogin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (busy) return;

    setBusy(true);
    setError("");

    try {
      await apiRequest<LoginResponse>("/api/v1/auth/login", {
        method: "POST",
        body: {
          username: username.trim(),
          password,
        },
      });

      // Reload to obtain a fresh authenticated application state.
      window.location.assign("/");
    } catch {
      setError("تعذر تسجيل الدخول. تحقق من بيانات الحساب وحاول مرة أخرى.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      dir="rtl"
      className="mx-auto flex min-h-[75vh] max-w-md items-center justify-center px-4"
    >
      <Card className="w-full">
        <CardHeader className="space-y-3 text-center">
          <CardTitle className="text-2xl font-bold">
            منصة قرارك
          </CardTitle>

          <p className="text-sm text-muted-foreground">
            تسجيل الدخول إلى منصة اتخاذ القرار المدعوم بالذكاء الاصطناعي
          </p>
        </CardHeader>

        <CardContent>
          <form onSubmit={handleLogin} className="space-y-5">
            <div className="space-y-2">
              <Label htmlFor="username">اسم المستخدم أو البريد الإلكتروني</Label>

              <Input
                id="username"
                type="text"
                autoComplete="username"
                dir="ltr"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                required
                disabled={busy}
              />
            </div>

            <div className="space-y-2">
              <Label htmlFor="password">كلمة المرور</Label>

              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                dir="ltr"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
                disabled={busy}
              />
            </div>

            {error && (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            )}

            <Button
              type="submit"
              className="w-full"
              disabled={busy}
            >
              {busy ? "جارٍ تسجيل الدخول..." : "تسجيل الدخول"}
            </Button>
          </form>
      <div className="mt-3 text-center text-sm">
        <a href="/register" className="underline">
          ليس لديك حساب؟ تقديم طلب تسجيل
        </a>
      </div>

        </CardContent>
      </Card>
    </div>
  );
}
