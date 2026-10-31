import { useState } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { useMutation } from "@tanstack/react-query";
import { apiRequest } from "@/lib/api/client";
import { Button } from "@/components/ui/button";

export const Route = createFileRoute("/register")({
  component: RegisterPage,
});

function RegisterPage() {
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");

  const register = useMutation({
    mutationFn: () =>
      apiRequest<{ message: string; status: string }>(
        "/api/v1/auth/register",
        {
          method: "POST",
          body: {
            username: username.trim().toLowerCase(),
            displayName: displayName.trim(),
            password,
          },
        }
      ),
    onSuccess: () => {
      setPassword("");
      setConfirm("");
    },
  });

  function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");

    if (password !== confirm) {
      setError("كلمتا المرور غير متطابقتين.");
      return;
    }

    register.mutate();
  }

  return (
    <main
      dir="rtl"
      className="mx-auto flex min-h-[80vh] max-w-lg items-center p-5"
    >
      <div className="w-full space-y-5 rounded-xl border bg-card p-7">
        <div>
          <h1 className="text-2xl font-bold">
            طلب إنشاء حساب — Qararak
          </h1>
          <p className="mt-2 text-sm text-muted-foreground">
            يمكنك التسجيل بنفسك، لكن لن يتم تفعيل الحساب
            إلا بعد مراجعة الطلب وموافقة مدير المنصة.
          </p>
        </div>

        {register.isSuccess ? (
          <div className="space-y-4">
            <p role="status" className="rounded border p-4">
              تم استلام طلب التسجيل. حسابك في انتظار
              موافقة مدير النظام، ولن تتمكن من الدخول
              قبل تفعيله.
            </p>
            <a className="underline" href="/login">
              العودة لتسجيل الدخول
            </a>
          </div>
        ) : (
          <form onSubmit={submit} className="space-y-4">
            <label className="block space-y-1">
              <span>الاسم بالكامل</span>
              <input
                required
                maxLength={128}
                className="w-full rounded border bg-background p-2"
                value={displayName}
                onChange={e => setDisplayName(e.target.value)}
              />
            </label>

            <label className="block space-y-1">
              <span>البريد الإلكتروني</span>
              <input
                required
                type="email"
                maxLength={64}
                dir="ltr"
                autoComplete="email"
                className="w-full rounded border bg-background p-2"
                value={username}
                onChange={e => setUsername(e.target.value)}
              />
            </label>

            <label className="block space-y-1">
              <span>كلمة المرور — 12 حرفًا على الأقل</span>
              <input
                required
                type="password"
                minLength={12}
                maxLength={128}
                autoComplete="new-password"
                className="w-full rounded border bg-background p-2"
                value={password}
                onChange={e => setPassword(e.target.value)}
              />
            </label>

            <label className="block space-y-1">
              <span>تأكيد كلمة المرور</span>
              <input
                required
                type="password"
                minLength={12}
                maxLength={128}
                autoComplete="new-password"
                className="w-full rounded border bg-background p-2"
                value={confirm}
                onChange={e => setConfirm(e.target.value)}
              />
            </label>

            {error && <p role="alert" className="text-destructive">{error}</p>}
            {register.error && (
              <p role="alert" className="text-destructive">
                تعذر إرسال الطلب. يرجى مراجعة البيانات والمحاولة مرة أخرى.
              </p>
            )}

            <Button
              type="submit"
              className="w-full"
              disabled={register.isPending}
            >
              {register.isPending ? "جارٍ الإرسال..." : "إرسال طلب التسجيل"}
            </Button>

            <p className="text-center text-sm">
              لديك حساب بالفعل؟{" "}
              <a href="/login" className="underline">
                تسجيل الدخول
              </a>
            </p>
          </form>
        )}
      </div>
    </main>
  );
}
