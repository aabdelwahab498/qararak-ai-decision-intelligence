import { useState, type FormEvent } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen, Upload, Search, Users, FolderOpen,
  Download, Share2, Lock, RefreshCw, FileText
} from "lucide-react";

import { apiRequest } from "@/lib/api/client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
  Card, CardContent, CardHeader, CardTitle
} from "@/components/ui/card";

type Scope = "mine" | "colleagues" | "similar";
type Visibility = "private" | "shared";

interface Reference {
  id: string;
  title: string;
  author: string;
  category: string;
  tags: string;
  original_name: string;
  visibility: Visibility;
  isOwner: boolean;
  size_bytes: number;
  similarityScore?: number;
  similarityMethod?: string;
}

interface LibraryResponse {
  items: Reference[];
  total: number;
  searchMode: string;
}

export const Route = createFileRoute("/defense/library")({
  component: ResearchLibrary,
});

const inputStyle =
  "w-full rounded-lg border bg-background px-3 py-2 text-sm";

function ResearchLibrary() {
  const qc = useQueryClient();

  const [scope, setScope] = useState<Scope>("mine");
  const [searchText, setSearchText] = useState("");
  const [queryText, setQueryText] = useState("");

  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [author, setAuthor] = useState("");
  const [category, setCategory] = useState("");
  const [tags, setTags] = useState("");
  const [visibility, setVisibility] =
    useState<Visibility>("private");

  const [notice, setNotice] = useState("");

  const library = useQuery({
    queryKey: ["research-library", scope, queryText],
    queryFn: () =>
      apiRequest<LibraryResponse>(
        `/api/v1/library?${new URLSearchParams({
          scope,
          q: queryText
        })}`
      ),
    retry: false,
  });

  const upload = useMutation({
    mutationFn: async () => {
      if (!file) throw new Error("اختر ملفًا أولًا.");

      if (file.size > 20 * 1024 * 1024) {
        throw new Error("الحد الأقصى للملف 20 ميجابايت.");
      }

      const headers = {
        "Content-Type": "application/octet-stream",
        "X-File-Name": encodeURIComponent(file.name),
        "X-Title": encodeURIComponent(title.trim()),
        "X-Author": encodeURIComponent(author.trim()),
        "X-Category": encodeURIComponent(category.trim()),
        "X-Tags": encodeURIComponent(tags.trim()),
        "X-Visibility": visibility,
      };

      const response = await fetch("/api/v1/library/upload", {
        method: "POST",
        headers,
        body: file,
        credentials: "include",
      });

      if (!response.ok) {
        throw new Error(
          `تعذر رفع الملف — HTTP ${response.status}`
        );
      }

      return response.json();
    },

    onSuccess: () => {
      setNotice("تم حفظ المرجع بنجاح.");
      setFile(null);
      setTitle("");
      setAuthor("");
      setCategory("");
      setTags("");
      setVisibility("private");
      void qc.invalidateQueries({
        queryKey: ["research-library"]
      });
    },
  });

  const changeVisibility = useMutation({
    mutationFn: ({
      id, value
    }: {
      id: string;
      value: Visibility;
    }) =>
      apiRequest(
        `/api/v1/library/${encodeURIComponent(id)}/visibility`,
        {
          method: "PATCH",
          body: { visibility: value }
        }
      ),

    onSuccess: () => {
      setNotice("تم تحديث إعدادات مشاركة المرجع.");
      void qc.invalidateQueries({
        queryKey: ["research-library"]
      });
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setNotice("");
    upload.mutate();
  }

  const tabs: {
    id: Scope;
    title: string;
    icon: typeof BookOpen;
  }[] = [
    { id: "mine", title: "مكتبتي", icon: FolderOpen },
    { id: "colleagues", title: "بحوث الزملاء", icon: Users },
    { id: "similar", title: "بحوث مشابهة", icon: Search },
  ];

  return (
    <div dir="rtl" className="space-y-6 pb-10">
      <div>
        <h1 className="text-2xl font-bold">
          مكتبة البحوث الدفاعية
        </h1>
        <p className="mt-2 text-sm text-muted-foreground">
          حفظ المصادر والكتب والمراجع، ومشاركة الدراسات
          المصرح بها مع الزملاء، واسترجاعها لاحقًا.
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-3">
        {tabs.map(tab => (
          <Button
            key={tab.id}
            variant={scope === tab.id ? "default" : "outline"}
            className="h-12"
            onClick={() => {
              setScope(tab.id);
              setNotice("");
            }}
          >
            <tab.icon className="ml-2 h-4 w-4" />
            {tab.title}
          </Button>
        ))}
      </div>

      {scope === "mine" && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Upload className="h-5 w-5" />
              إضافة مرجع إلى مكتبتي
            </CardTitle>
          </CardHeader>

          <CardContent>
            <form
              onSubmit={submit}
              className="grid gap-4 md:grid-cols-2"
            >
              <label className="space-y-2 text-sm">
                <span className="block">عنوان المرجع</span>
                <Input
                  required
                  maxLength={200}
                  value={title}
                  onChange={e => setTitle(e.target.value)}
                />
              </label>

              <label className="space-y-2 text-sm">
                <span className="block">المؤلف / جهة النشر</span>
                <Input
                  required
                  maxLength={120}
                  value={author}
                  onChange={e => setAuthor(e.target.value)}
                />
              </label>

              <label className="space-y-2 text-sm">
                <span className="block">التصنيف</span>
                <Input
                  required
                  maxLength={80}
                  value={category}
                  onChange={e => setCategory(e.target.value)}
                />
              </label>

              <label className="space-y-2 text-sm">
                <span className="block">الكلمات المفتاحية</span>
                <Input
                  value={tags}
                  maxLength={500}
                  placeholder="أدخل الكلمات مفصولة بفواصل"
                  onChange={e => setTags(e.target.value)}
                />
              </label>

              <label className="space-y-2 text-sm">
                <span className="block">الملف</span>
                <input
                  className={inputStyle}
                  type="file"
                  accept=".pdf,.docx,.txt"
                  required
                  onChange={e =>
                    setFile(e.target.files?.[0] ?? null)
                  }
                />
                <span className="block text-xs text-muted-foreground">
                  PDF أو DOCX أو TXT — بحد أقصى 20 ميجابايت.
                </span>
              </label>

              <label className="space-y-2 text-sm">
                <span className="block">صلاحية المشاركة</span>
                <select
                  className={inputStyle}
                  value={visibility}
                  onChange={e =>
                    setVisibility(e.target.value as Visibility)
                  }
                >
                  <option value="private">
                    خاص بي فقط
                  </option>
                  <option value="shared">
                    مشترك مع مستخدمي المنصة المعتمدين
                  </option>
                </select>
              </label>

              <div className="md:col-span-2">
                <Button type="submit" disabled={upload.isPending}>
                  <Upload className="ml-2 h-4 w-4" />
                  {upload.isPending
                    ? "جارٍ رفع المرجع..."
                    : "حفظ المرجع"}
                </Button>
              </div>
            </form>

            {upload.error && (
              <p role="alert" className="mt-3 text-sm text-destructive">
                {String(upload.error)}
              </p>
            )}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>
            {scope === "mine"
              ? "المراجع المحفوظة"
              : scope === "colleagues"
                ? "المراجع المشتركة من الزملاء"
                : "البحوث المشابهة"}
          </CardTitle>

          <div className="flex flex-wrap gap-2 pt-3">
            <Input
              className="min-w-48 flex-1"
              placeholder={
                scope === "similar"
                  ? "اكتب موضوع البحث لاكتشاف المراجع المشابهة..."
                  : "ابحث بعنوان المرجع أو المؤلف أو التصنيف..."
              }
              value={searchText}
              onChange={e => setSearchText(e.target.value)}
              onKeyDown={e => {
                if (e.key === "Enter") {
                  setQueryText(searchText.trim());
                }
              }}
            />

            <Button
              onClick={() => setQueryText(searchText.trim())}
            >
              <Search className="ml-2 h-4 w-4" />
              بحث
            </Button>

            <Button
              variant="outline"
              onClick={() => void library.refetch()}
              disabled={library.isFetching}
            >
              <RefreshCw className="h-4 w-4" />
            </Button>
          </div>

          {scope === "similar" && (
            <p className="text-xs text-muted-foreground">
              التشابه حاليًا يعتمد على البيانات الوصفية،
              وليس قراءة محتوى الكتب أو تقييم جودة البحث.
            </p>
          )}
        </CardHeader>

        <CardContent className="space-y-3">
          {notice && (
            <p role="status" className="rounded border p-3 text-sm">
              {notice}
            </p>
          )}

          {library.isPending && (
            <p>جارٍ تحميل المكتبة...</p>
          )}

          {library.error && (
            <p role="alert" className="text-destructive">
              تعذر تحميل المكتبة. تحقق من تسجيل الدخول والاتصال.
            </p>
          )}

          {changeVisibility.error && (
            <p role="alert" className="text-destructive">
              تعذر تغيير إعدادات المشاركة.
            </p>
          )}

          {library.data?.items.length === 0 && (
            <div className="py-10 text-center text-muted-foreground">
              <BookOpen className="mx-auto mb-3 h-8 w-8" />
              لا توجد مراجع مطابقة حاليًا.
            </div>
          )}

          {library.data?.items.map(ref => (
            <div
              key={ref.id}
              className="space-y-3 rounded-lg border p-4"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex min-w-0 items-start gap-3">
                  <FileText className="mt-1 h-5 w-5 shrink-0" />

                  <div>
                    <p className="font-semibold">{ref.title}</p>
                    <p className="text-xs text-muted-foreground">
                      {ref.author} · {ref.category}
                    </p>
                    <p className="break-words text-xs text-muted-foreground">
                      {ref.tags}
                    </p>
                  </div>
                </div>

                <Badge variant="secondary">
                  {ref.visibility === "shared"
                    ? "مشترك"
                    : "خاص"}
                </Badge>
              </div>

              {ref.similarityScore !== undefined && (
                <p className="text-xs text-muted-foreground">
                  مؤشر التشابه الوصفي:{" "}
                  {Math.round(ref.similarityScore * 100)}%
                  — ليس تقييمًا لموثوقية المصدر.
                </p>
              )}

              <div className="flex flex-wrap gap-2">
                <a
                  href={`/api/v1/library/${encodeURIComponent(ref.id)}/download`}
                  className="inline-flex items-center gap-2 rounded-md border px-3 py-2 text-sm"
                >
                  <Download className="h-4 w-4" />
                  تنزيل المرجع
                </a>

                {ref.isOwner && (
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={changeVisibility.isPending}
                    onClick={() => {
                      const next = ref.visibility === "private"
                        ? "shared"
                        : "private";

                      if (next === "shared" && !window.confirm(
                        "هل تريد إتاحة هذا المرجع لجميع المستخدمين المعتمدين في المنصة؟"
                      )) return;

                      changeVisibility.mutate({
                        id: ref.id,
                        value: next
                      });
                    }}
                  >
                    {ref.visibility === "private"
                      ? <Share2 className="ml-2 h-4 w-4" />
                      : <Lock className="ml-2 h-4 w-4" />}
                    {ref.visibility === "private"
                      ? "مشاركة مع الزملاء"
                      : "جعله خاصًا"}
                  </Button>
                )}
              </div>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
