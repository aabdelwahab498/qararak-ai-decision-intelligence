import { useState, type FormEvent } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Users, UserCheck, Clock3, Plus, Search,
  RefreshCw, ShieldCheck, Check, X, UserRound
} from "lucide-react";
import { apiRequest } from "@/lib/api/client";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import {
  Card, CardContent, CardHeader, CardTitle
} from "@/components/ui/card";

type Role = "administrator" | "analyst" | "reviewer";
type Tab = "pending" | "users" | "create";

type PlatformUser = {
  id: string;
  username: string;
  displayName: string;
  role: Role;
  isActive: boolean;
  registrationStatus?: "pending" | "approved" | "rejected";
  createdAt?: string | null;
};

type Me = { id: string; username: string; role: Role };

const ROLE_LABELS: Record<Role, string> = {
  administrator: "مدير النظام",
  analyst: "محلل قرارات",
  reviewer: "مراجع",
};

const roleOptions: Role[] = [
  "administrator", "analyst", "reviewer"
];

const fieldStyle =
  "w-full rounded-lg border border-input bg-background px-3 py-2 text-sm";

export const Route = createFileRoute("/admin/users")({
  component: AdminUsers,
});

function AdminUsers() {
  const qc = useQueryClient();

  const [tab, setTab] = useState<Tab>("pending");
  const [search, setSearch] = useState("");
  const [selectedRoles, setSelectedRoles] =
    useState<Record<string, Role>>({});

  const [form, setForm] = useState({
    displayName: "",
    username: "",
    password: "",
    role: "analyst" as Role,
  });

  const [notice, setNotice] = useState("");

  const me = useQuery({
    queryKey: ["admin-current-user"],
    queryFn: () => apiRequest<Me>("/api/v1/auth/me"),
    retry: false,
  });

  const isAdmin = me.data?.role === "administrator";

  const users = useQuery({
    queryKey: ["admin-users"],
    queryFn: () =>
      apiRequest<{items: PlatformUser[]; total: number}>(
        "/api/v1/admin/users"
      ),
    enabled: isAdmin,
    retry: false,
  });

  const update = useMutation({
    mutationFn: ({
      id, patch
    }: {
      id: string;
      patch: {
        role?: Role;
        isActive?: boolean;
        registrationStatus?: "approved" | "rejected";
      };
    }) => apiRequest<PlatformUser>(
      `/api/v1/admin/users/${encodeURIComponent(id)}`,
      { method: "PATCH", body: patch }
    ),
    onSuccess: () => {
      setNotice("تم حفظ التعديل بنجاح.");
      void qc.invalidateQueries({ queryKey: ["admin-users"] });
    },
  });

  const create = useMutation({
    mutationFn: () =>
      apiRequest<PlatformUser>("/api/v1/admin/users", {
        method: "POST",
        body: {
          ...form,
          username: form.username.trim().toLowerCase(),
          displayName: form.displayName.trim(),
        }
      }),
    onSuccess: () => {
      setNotice("تم إنشاء الحساب بنجاح.");
      setForm({
        displayName: "",
        username: "",
        password: "",
        role: "analyst"
      });
      setTab("users");
      void qc.invalidateQueries({ queryKey: ["admin-users"] });
    },
  });

  function save(
    user: PlatformUser,
    patch: {
      role?: Role;
      isActive?: boolean;
      registrationStatus?: "approved" | "rejected";
    },
    action: string
  ) {
    if (!window.confirm(`${action}\n${user.displayName}\n${user.username}`))
      return;

    setNotice("");
    update.mutate({ id: user.id, patch });
  }

  function addUser(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();

    if (form.role === "administrator" &&
        !window.confirm("هل تريد منح هذا الحساب صلاحيات المدير الكاملة؟"))
      return;

    setNotice("");
    create.mutate();
  }

  if (me.isPending)
    return <p className="p-6">جارٍ التحقق من صلاحياتك...</p>;

  if (me.isError)
    return (
      <div dir="rtl" className="space-y-3 p-6">
        <h1 className="text-xl font-bold">يرجى تسجيل الدخول</h1>
        <a href="/login" className="underline">تسجيل الدخول</a>
      </div>
    );

  if (!isAdmin)
    return (
      <p dir="rtl" role="alert" className="p-6 text-destructive">
        ليس لديك صلاحية للوصول إلى إدارة المستخدمين.
      </p>
    );

  const all = users.data?.items ?? [];
  const pending = all.filter(
    u => u.registrationStatus === "pending"
  );
  const approved = all.filter(
    u => u.registrationStatus !== "pending"
  );
  const active = all.filter(
    u => u.isActive && u.registrationStatus !== "rejected"
  );

  const searched = approved.filter(u =>
    `${u.displayName} ${u.username} ${u.role}`
      .toLowerCase()
      .includes(search.toLowerCase())
  );

  const buttonBusy = update.isPending || create.isPending;

  return (
    <div dir="rtl" className="mx-auto max-w-6xl space-y-6 pb-12">

      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold">
            إدارة المستخدمين
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            إدارة الحسابات وطلبات التسجيل والصلاحيات
          </p>
        </div>

        <Button
          variant="outline"
          disabled={users.isFetching}
          onClick={() => void users.refetch()}
        >
          <RefreshCw className="ml-2 h-4 w-4" />
          تحديث البيانات
        </Button>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {[
          { title: "إجمالي المستخدمين", value: all.length, icon: Users },
          { title: "طلبات تحتاج موافقة", value: pending.length, icon: Clock3 },
          { title: "حسابات نشطة", value: active.length, icon: UserCheck },
        ].map(item => (
          <Card key={item.title}>
            <CardContent className="flex items-center justify-between p-5">
              <div>
                <p className="text-xs text-muted-foreground">
                  {item.title}
                </p>
                <p className="mt-2 text-3xl font-bold">
                  {users.isPending ? "—" : item.value}
                </p>
              </div>
              <item.icon className="h-7 w-7 text-muted-foreground" />
            </CardContent>
          </Card>
        ))}
      </div>

      <Card>
        <CardContent className="flex flex-wrap gap-2 p-3">
          {([
            ["pending", `طلبات التسجيل (${pending.length})`, Clock3],
            ["users", "المستخدمون", Users],
            ["create", "إضافة مستخدم", Plus],
          ] as const).map(([id, label, Icon]) => (
            <Button
              key={id}
              variant={tab === id ? "default" : "ghost"}
              onClick={() => {
                setTab(id);
                setNotice("");
              }}
            >
              <Icon className="ml-2 h-4 w-4" />
              {label}
            </Button>
          ))}
        </CardContent>
      </Card>

      {notice && (
        <p role="status" className="rounded-lg border p-3 text-sm">
          {notice}
        </p>
      )}

      {users.error && (
        <p role="alert" className="text-sm text-destructive">
          تعذر تحميل المستخدمين. حاول تحديث البيانات.
        </p>
      )}

      {update.error && (
        <p role="alert" className="text-sm text-destructive">
          تعذر تنفيذ العملية. لم يتم تأكيد حفظ التعديل.
        </p>
      )}

      {users.isPending && tab !== "create" && (
        <p className="text-sm text-muted-foreground">
          جارٍ تحميل البيانات...
        </p>
      )}

      {tab === "pending" && (
        <Card>
          <CardHeader>
            <CardTitle>طلبات التسجيل الجديدة</CardTitle>
            <p className="text-sm text-muted-foreground">
              راجع بيانات المتقدم وحدد دوره قبل الموافقة.
            </p>
          </CardHeader>
          <CardContent className="space-y-3">

            {!users.isPending && pending.length === 0 && (
              <div className="rounded-lg border border-dashed p-10 text-center">
                <ShieldCheck className="mx-auto mb-3 h-10 w-10 text-muted-foreground" />
                <p className="font-semibold">لا توجد طلبات معلقة</p>
                <p className="text-sm text-muted-foreground">
                  ستظهر طلبات التسجيل الجديدة هنا تلقائيًا عند التحديث.
                </p>
              </div>
            )}

            {pending.map(user => (
              <div key={user.id} className="space-y-4 rounded-lg border p-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <div className="rounded-full bg-muted p-3">
                      <UserRound className="h-5 w-5" />
                    </div>
                    <div>
                      <p className="font-semibold">{user.displayName}</p>
                      <p className="break-all text-xs text-muted-foreground" dir="ltr">
                        {user.username}
                      </p>
                    </div>
                  </div>
                  <Badge variant="secondary">بانتظار الموافقة</Badge>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label={`الدور المطلوب لـ ${user.username}`}
                    className={fieldStyle + " sm:w-44"}
                    value={selectedRoles[user.id] ?? "analyst"}
                    onChange={e => setSelectedRoles(prev => ({
                      ...prev,
                      [user.id]: e.target.value as Role
                    }))}
                  >
                    <option value="analyst">محلل قرارات</option>
                    <option value="reviewer">مراجع</option>
                  </select>

                  <Button
                    disabled={buttonBusy}
                    onClick={() => save(user, {
                      role: selectedRoles[user.id] ?? "analyst",
                      isActive: true,
                      registrationStatus: "approved"
                    }, "الموافقة على الحساب")}
                  >
                    <Check className="ml-2 h-4 w-4" />
                    موافقة
                  </Button>

                  <Button
                    variant="destructive"
                    disabled={buttonBusy}
                    onClick={() => save(user, {
                      isActive: false,
                      registrationStatus: "rejected"
                    }, "رفض طلب التسجيل")}
                  >
                    <X className="ml-2 h-4 w-4" />
                    رفض
                  </Button>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {tab === "users" && (
        <Card>
          <CardHeader>
            <CardTitle>إدارة الحسابات</CardTitle>
            <div className="relative mt-3">
              <Search className="absolute right-3 top-3 h-4 w-4 text-muted-foreground" />
              <Input
                value={search}
                onChange={e => setSearch(e.target.value)}
                placeholder="ابحث بالاسم أو البريد الإلكتروني أو الدور..."
                className="pr-10"
              />
            </div>
          </CardHeader>

          <CardContent className="space-y-3">
            {!users.isPending && searched.length === 0 && (
              <p className="py-8 text-center text-sm text-muted-foreground">
                لا توجد حسابات مطابقة.
              </p>
            )}

            {searched.map(user => {
              const self = user.id === me.data?.id;
              const rejected = user.registrationStatus === "rejected";

              return (
                <div
                  key={user.id}
                  className="flex flex-wrap items-center justify-between gap-4 rounded-lg border p-4"
                >
                  <div className="min-w-0 space-y-1">
                    <p className="font-semibold">{user.displayName}</p>
                    <p className="break-all text-xs text-muted-foreground" dir="ltr">
                      {user.username}
                    </p>
                    <Badge variant={
                      rejected || !user.isActive
                        ? "secondary" : "default"
                    }>
                      {rejected ? "مرفوض" :
                       user.isActive ? "نشط" : "معطّل"}
                    </Badge>
                    {self && <span className="mr-2 text-xs">حسابك</span>}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      aria-label={`صلاحية ${user.username}`}
                      className={fieldStyle + " w-40"}
                      value={user.role}
                      disabled={self || buttonBusy || rejected}
                      onChange={e => save(user, {
                        role: e.target.value as Role
                      }, "تغيير صلاحيات المستخدم")}
                    >
                      {roleOptions.map(r => (
                        <option key={r} value={r}>
                          {ROLE_LABELS[r]}
                        </option>
                      ))}
                    </select>

                    {rejected ? (
                      <Button
                        variant="outline"
                        disabled={buttonBusy}
                        onClick={() => save(user, {
                          registrationStatus: "approved",
                          isActive: true,
                          role: "analyst"
                        }, "إعادة الموافقة على الحساب")}
                      >
                        إعادة الموافقة
                      </Button>
                    ) : (
                      <Button
                        variant={user.isActive ? "destructive" : "outline"}
                        disabled={self || buttonBusy}
                        onClick={() => save(user, {
                          isActive: !user.isActive
                        }, user.isActive ? "تعطيل الحساب" : "تفعيل الحساب")}
                      >
                        {user.isActive ? "تعطيل" : "تفعيل"}
                      </Button>
                    )}
                  </div>
                </div>
              );
            })}
          </CardContent>
        </Card>
      )}

      {tab === "create" && (
        <Card>
          <CardHeader>
            <CardTitle>إنشاء حساب جديد</CardTitle>
            <p className="text-sm text-muted-foreground">
              الحساب الذي ينشئه المدير يُفعّل مباشرة.
              أما التسجيل العام فيحتاج إلى الموافقة.
            </p>
          </CardHeader>

          <CardContent>
            <form
              onSubmit={addUser}
              className="grid max-w-3xl gap-4 md:grid-cols-2"
            >
              <label className="space-y-2 text-sm">
                <span className="block">الاسم بالكامل</span>
                <input
                  required
                  maxLength={128}
                  className={fieldStyle}
                  value={form.displayName}
                  onChange={e => setForm({
                    ...form, displayName: e.target.value
                  })}
                />
              </label>

              <label className="space-y-2 text-sm">
                <span className="block">البريد الإلكتروني</span>
                <input
                  required
                  type="email"
                  maxLength={64}
                  dir="ltr"
                  className={fieldStyle}
                  value={form.username}
                  onChange={e => setForm({
                    ...form, username: e.target.value
                  })}
                />
              </label>

              <label className="space-y-2 text-sm">
                <span className="block">كلمة المرور</span>
                <input
                  required
                  type="password"
                  minLength={12}
                  maxLength={128}
                  autoComplete="new-password"
                  placeholder="12 حرفًا على الأقل"
                  dir="ltr"
                  className={fieldStyle}
                  value={form.password}
                  onChange={e => setForm({
                    ...form, password: e.target.value
                  })}
                />
              </label>

              <label className="space-y-2 text-sm">
                <span className="block">صلاحية الحساب</span>
                <select
                  className={fieldStyle}
                  value={form.role}
                  onChange={e => setForm({
                    ...form, role: e.target.value as Role
                  })}
                >
                  {roleOptions.map(r => (
                    <option key={r} value={r}>
                      {ROLE_LABELS[r]}
                    </option>
                  ))}
                </select>
              </label>

              {create.error && (
                <p role="alert" className="text-sm text-destructive md:col-span-2">
                  تعذر إنشاء الحساب. تحقق من البيانات أو تكرار البريد.
                </p>
              )}

              <div className="md:col-span-2">
                <Button type="submit" disabled={buttonBusy}>
                  <Plus className="ml-2 h-4 w-4" />
                  {create.isPending ? "جارٍ الإنشاء..." : "إنشاء الحساب"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
